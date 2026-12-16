import json
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from nimbusdesk.agent.orchestrator import AgentError
from nimbusdesk.agent.proposal_service import ProposalError
from nimbusdesk.api.dependencies import get_current_identity, to_access
from nimbusdesk.infrastructure.database import SessionFactory, get_db
from nimbusdesk.infrastructure.models import Conversation, Message
from nimbusdesk.infrastructure.service_state_client import ServiceStateError


router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


async def _load_conversation(db: AsyncSession, conversation_id: str, identity: dict) -> Conversation:
    conversation = await db.scalar(select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.organization_id == identity["tenant_id"],
        Conversation.user_id == identity["user_id"],
    ))
    if conversation is None:
        raise HTTPException(404, "Conversation not found")
    return conversation


async def _load_history(db: AsyncSession, conversation_id, tenant_id: str) -> list[dict]:
    rows = await db.scalars(select(Message).where(Message.conversation_id == conversation_id, Message.organization_id == tenant_id).order_by(Message.created_at))
    return [{"role": m.role, "content": m.content} for m in rows.all()]


def _format_memory_context(memories: list[dict]) -> str:
    return "\n".join(f"- {m['content']}" for m in memories) if memories else ""


@router.post("/conversations/{conversation_id}/chat")
async def chat_stream(conversation_id: str, payload: ChatRequest, request: Request, identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    access = to_access(identity)
    conversation = await _load_conversation(db, conversation_id, identity)
    history = await _load_history(db, conversation.id, identity["tenant_id"])
    user_msg = Message(conversation_id=conversation.id, organization_id=identity["tenant_id"], role="user", content=payload.content)
    
    db.add(user_msg)
    await db.commit()

    orchestrator = request.app.state.orchestrator
    memory_service = request.app.state.memory_service

    async def event_stream():
        try:
            yield 'event: status\ndata: {"state":"started"}\n\n'
            try:
                memories = await memory_service.search(payload.content, access)
            except Exception:
                memories = []
            if memories:
                yield f'event: status\ndata: {json.dumps({"state": "memory_recalled", "count": len(memories)})}\n\n'
            memory_context = _format_memory_context(memories)

            result = await orchestrator.run(payload.content, access, history=history, memory_context=memory_context)

            async with SessionFactory() as session:
                session.add(Message(conversation_id=conversation.id, organization_id=identity["tenant_id"], role="assistant", content=result.answer))
                await session.commit()

            yield 'event: status\ndata: {"state":"answering"}\n\n'
            yield f'event: delta\ndata: {json.dumps({"content": result.answer}, ensure_ascii=False)}\n\n'
            yield f'event: sources\ndata: {json.dumps(result.sources, ensure_ascii=False)}\n\n'
            yield f'event: tools\ndata: {json.dumps(result.tool_calls, ensure_ascii=False, default=str)}\n\n'
            yield 'event: done\ndata: {"state":"completed"}\n\n'
        
        except AgentError as exc:
            yield f'event: error\ndata: {json.dumps({"error": str(exc)}, ensure_ascii=False)}\n\n'
        
        except Exception:
            yield 'event: error\ndata: {"error":"internal"}\n\n'

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/conversations/{conversation_id}/chat/sync")
async def chat_sync(conversation_id: str, payload: ChatRequest, request: Request, identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    access = to_access(identity)
    conversation = await _load_conversation(db, conversation_id, identity)
    history = await _load_history(db, conversation.id, identity["tenant_id"])
    user_msg = Message(conversation_id=conversation.id, organization_id=identity["tenant_id"], role="user", content=payload.content)
    
    db.add(user_msg)
    await db.commit()

    orchestrator = request.app.state.orchestrator
    memory_service = request.app.state.memory_service
    try:
        memories = await memory_service.search(payload.content, access)
    except Exception:
        memories = []

    try:
        result = await orchestrator.run(payload.content, access, history=history, memory_context=_format_memory_context(memories))
    except AgentError as exc:
        raise HTTPException(502, str(exc))

    db.add(Message(conversation_id=conversation.id, organization_id=identity["tenant_id"], role="assistant", content=result.answer))
    await db.commit()

    return {
        "answer": result.answer,
        "sources": result.sources,
        "tool_calls": result.tool_calls,
        "steps": result.steps,
    }


@router.post("/proposals/{proposal_id}/confirm")
async def confirm_proposal(proposal_id: str, request: Request, identity: dict = Depends(get_current_identity)):
    access = to_access(identity)
    try:
        return await request.app.state.proposal_service.confirm_proposal(proposal_id=proposal_id, access=access)
    except ProposalError as exc:
        raise HTTPException(404, str(exc))
    except ServiceStateError as exc:
        msg = str(exc)
        if "Invalid Service State request" in msg:
            raise HTTPException(422, "Proposal cannot be confirmed: invalid service_id or priority. Ask the agent to prepare a new proposal.")
        if "Idempotency conflict" in msg:
            raise HTTPException(409, "Idempotency conflict — proposal was changed after confirmation started.")
        raise HTTPException(502, f"Service State unavailable: {msg}")