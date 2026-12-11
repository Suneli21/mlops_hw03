from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from nimbusdesk.api.dependencies import get_current_identity
from nimbusdesk.infrastructure.database import get_db
from nimbusdesk.infrastructure.models import Conversation, Message

router = APIRouter(prefix="/conversations", tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", max_length=300)


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


@router.post("")
async def create_conversation(payload: ConversationCreate, identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    conversation = Conversation(organization_id=identity["tenant_id"], user_id=identity["user_id"], title=payload.title)

    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)

    return {
        "id": str(conversation.id),
        "title": conversation.title,
        "created_at": conversation.created_at,
    }


@router.get("")
async def list_conversations(identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    result = await db.scalars(
        select(Conversation)
        .where(
            Conversation.organization_id == identity["tenant_id"],
            Conversation.user_id == identity["user_id"],
        )
        .order_by(Conversation.updated_at.desc())
    )

    return [
        {
            "id": str(item.id),
            "title": item.title,
            "created_at": item.created_at,
        }
        for item in result.all()
    ]


@router.post("/{conversation_id}/messages")
async def add_message(conversation_id: str, payload: MessageCreate, identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == identity["tenant_id"],
            Conversation.user_id == identity["user_id"],
        )
    )
    conversation = result.scalar_one_or_none()

    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    message = Message(conversation_id=conversation.id, organization_id=identity["tenant_id"], role="user", content=payload.content)

    db.add(message)
    await db.commit()
    await db.refresh(message)

    return {
        "id": str(message.id),
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
    }


@router.get("/{conversation_id}/messages")
async def list_messages(conversation_id: str, identity: dict = Depends(get_current_identity), db: AsyncSession = Depends(get_db)):
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == identity["tenant_id"],
            Conversation.user_id == identity["user_id"],
        )
    )

    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    result = await db.scalars(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.organization_id == identity["tenant_id"],
        )
        .order_by(Message.created_at)
    )

    return [
        {
            "id": str(item.id),
            "role": item.role,
            "content": item.content,
            "created_at": item.created_at,
        }
        for item in result.all()
    ]