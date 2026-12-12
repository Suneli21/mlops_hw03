import json
from collections.abc import Awaitable, Callable
from typing import Any
from pydantic import ValidationError
from nimbusdesk.agent.tool_schemas import (
    GetAccountInput,
    GetServiceStatusInput,
    GetTicketInput,
    ProposeTicketInput,
    SearchKnowledgeInput,
)
from nimbusdesk.rag.schemas import AccessContext
from nimbusdesk.rag.vector_store import KnowledgeVectorStore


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
]


class ToolExecutionError(RuntimeError):
    pass


class ToolRegistry:
    def __init__(self, vector_store: KnowledgeVectorStore, service_state: Any, proposal_service: Any) -> None:
        self.vector_store = vector_store
        self.service_state = service_state
        self.proposal_service = proposal_service

        self.schemas = {
            "search_knowledge": SearchKnowledgeInput,
            "get_account": GetAccountInput,
            "get_service_status": GetServiceStatusInput,
            "get_ticket": GetTicketInput,
            "propose_ticket": ProposeTicketInput,
        }

    async def execute(self, name: str, raw_arguments: str, access: AccessContext) -> dict[str, Any]:
        schema = self.schemas.get(name)

        if schema is None:
            raise ToolExecutionError("Tool is not allowed")

        try:
            arguments = schema.model_validate_json(raw_arguments)
        except (ValidationError, ValueError) as exc:
            raise ToolExecutionError("Invalid tool arguments") from exc

        if name == "search_knowledge":
            results = await self.vector_store.search(query=arguments.query, access=access)

            return {"results": [item.model_dump() for item in results]}

        if name == "get_account":
            return await self.service_state.get_account(access)

        if name == "get_service_status":
            return await self.service_state.get_service_status(service_id=arguments.service_id, access=access)

        if name == "get_ticket":
            return await self.service_state.get_ticket(ticket_id=arguments.ticket_id, access=access)

        if name == "propose_ticket":
            return await self.proposal_service.create_proposal(
                subject=arguments.subject,
                description=arguments.description,
                service_id=arguments.service_id,
                priority=arguments.priority,
                access=access,
            )

        raise ToolExecutionError("Tool is not allowed")
