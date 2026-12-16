import json
from collections.abc import Awaitable, Callable
from typing import Any
from pydantic import ValidationError
from nimbusdesk.agent.tool_schemas import (
    GetAccountInput,
    GetServiceStatusInput,
    GetTicketInput,
    ProposeTicketInput,
    RecallMemoryInput,
    RememberFactInput,
    SearchKnowledgeInput,
)
from nimbusdesk.infrastructure.tracing import get_tracer
from nimbusdesk.rag.schemas import AccessContext
from nimbusdesk.rag.vector_store import KnowledgeVectorStore
from nimbusdesk.core.config import settings

ToolHandler = Callable[[Any, AccessContext], Awaitable[dict[str, Any]]]


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "Search current NimbusDesk documentation. Use for product rules, limits, procedures and policies.",
            "parameters": SearchKnowledgeInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_account",
            "description": "Get the authenticated user's organization account and current usage information.",
            "parameters": GetAccountInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_service_status",
            "description": "Get the current status of a NimbusDesk service in the authenticated user's organization region.",
            "parameters": GetServiceStatusInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_ticket",
            "description": "Get a support ticket if the authenticated user has permission to access it.",
            "parameters": GetTicketInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_ticket",
            "description": "Prepare a support ticket proposal. This does not create a ticket. The user must confirm separately.",
            "parameters": ProposeTicketInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember_fact",
            "description": "Save a long-term fact about the user (e.g. preferred OS, environment). Use only when the user explicitly asks to remember something.",
            "parameters": RememberFactInput.model_json_schema(),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall_memory",
            "description": "Retrieve facts previously remembered about the user relevant to the query.",
            "parameters": RecallMemoryInput.model_json_schema(),
        },
    },
]


class ToolExecutionError(RuntimeError):
    pass


class ToolRegistry:
    def __init__(self, vector_store: KnowledgeVectorStore, service_state: Any, proposal_service: Any, memory_service: Any, llm: Any = None) -> None:
        self.vector_store = vector_store
        self.service_state = service_state
        self.proposal_service = proposal_service
        self.memory_service = memory_service
        self.llm = llm
        self.schemas = {
            "search_knowledge": SearchKnowledgeInput,
            "get_account": GetAccountInput,
            "get_service_status": GetServiceStatusInput,
            "get_ticket": GetTicketInput,
            "propose_ticket": ProposeTicketInput,
            "remember_fact": RememberFactInput,
            "recall_memory": RecallMemoryInput,
        }

    async def _rewrite_query(self, query: str) -> str:
        if not settings.rag_query_rewrite or self.llm is None:
            return query
        try:
            message, _ = await self.llm.complete(messages=[
                {"role": "system", "content": settings.rag_rewrite_prompt},
                {"role": "user", "content": query},
            ])
            rewritten = (message.get("content") or "").strip()
            if 3 <= len(rewritten) <= 500:
                return rewritten
        except Exception:
            pass
        return query


    async def execute(self, name: str, raw_arguments: str, access: AccessContext) -> dict[str, Any]:
        schema = self.schemas.get(name)
        if schema is None:
            raise ToolExecutionError("Tool is not allowed")
        try:
            arguments = schema.model_validate_json(raw_arguments)
        except (ValidationError, ValueError) as exc:
            raise ToolExecutionError("Invalid tool arguments") from exc

        tracer = get_tracer()
        with tracer.start_as_current_span(f"tool.{name}") as span:
            span.set_attribute("tool.name", name)
            span.set_attribute("tool.user_id", access.user_id)
            span.set_attribute("tool.tenant_id", access.tenant_id)

            if name == "search_knowledge":
                query_used = await self._rewrite_query(arguments.query)
                results = await self.vector_store.search(query=query_used, access=access)
                payload = {
                    "results": [item.model_dump() for item in results],
                    "query_used": query_used,
                }
                span.set_attribute("tool.results_count", len(results))
                span.set_attribute("tool.query_rewritten", query_used != arguments.query)
                return payload

            if name == "get_account":
                return await self.service_state.get_account(access)

            if name == "get_service_status":
                return await self.service_state.get_service_status(service_id=arguments.service_id, access=access)

            if name == "get_ticket":
                return await self.service_state.get_ticket(ticket_id=arguments.ticket_id, access=access)

            if name == "propose_ticket":
                try:
                    await self.service_state.get_service_status(service_id=arguments.service_id, access=access)
                except Exception:
                    valid: list[str] = []
                    try:
                        snapshot = await self.service_state._request("GET", "/admin/snapshot")
                        valid = sorted({t.get("service_id") for t in snapshot.get("tickets", []) if t.get("service_id")})
                    except Exception:
                        pass
                    return {
                        "error": f"service_id '{arguments.service_id}' not found for your region. Call get_service_status with one of the valid ids (typically 'auth', 'upload', 'files').",
                        "valid_service_ids_hint": valid,
                    }
                return await self.proposal_service.create_proposal(
                    subject=arguments.subject,
                    description=arguments.description,
                    service_id=arguments.service_id,
                    priority=arguments.priority,
                    access=access,
                )

            if name == "remember_fact":
                return await self.memory_service.save(arguments.content, access)

            if name == "recall_memory":
                return {"results": await self.memory_service.search(arguments.query, access)}

            raise ToolExecutionError("Tool is not allowed")