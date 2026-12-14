import json
import logging
from dataclasses import dataclass, field
from typing import Any
from nimbusdesk.agent.llm import LLMError, OpenAICompatibleClient
from nimbusdesk.agent.prompts import SYSTEM_PROMPT
from nimbusdesk.agent.tools import TOOL_DEFINITIONS, ToolExecutionError, ToolRegistry
from nimbusdesk.core.config import settings
from nimbusdesk.infrastructure.tracing import get_tracer
from nimbusdesk.rag.schemas import AccessContext


logger = logging.getLogger(__name__)


@dataclass
class AgentResult:
    answer: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    steps: int = 0
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


class AgentError(RuntimeError):
    pass


class AgentOrchestrator:
    def __init__(self, llm: OpenAICompatibleClient, tools: ToolRegistry) -> None:
        self.llm = llm
        self.tools = tools

    async def run(self, user_message: str, access: AccessContext, history: list[dict[str, str]] | None = None, memory_context: str | None = None) -> AgentResult:
        if not user_message.strip():
            raise ValueError("Message must not be empty")
        if len(user_message) > settings.max_request_body_bytes:
            raise ValueError("Message is too long")

        tracer = get_tracer()
        with tracer.start_as_current_span("agent.run") as root_span:
            root_span.set_attribute("agent.user_id", access.user_id)
            root_span.set_attribute("agent.tenant_id", access.tenant_id)

            messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
            if memory_context:
                messages.append({
                    "role": "system",
                    "content": f"Известные факты о пользователе (используй их, если они релевантны):\n{memory_context}",
                })
            if history:
                for item in history[-settings.agent_max_conversation_messages:]:
                    role = item.get("role")
                    if role not in {"user", "assistant"}:
                        continue
                    content = item.get("content")
                    if not isinstance(content, str):
                        continue
                    messages.append({"role": role, "content": content[:10000]})

            messages.append({"role": "user", "content": user_message})

            calls_used = 0
            llm_calls = 0
            prompt_tokens = 0
            completion_tokens = 0
            all_tool_calls: list[dict[str, Any]] = []
            sources: dict[tuple[str, int], dict[str, Any]] = {}

            for step in range(1, settings.agent_max_steps + 1):
                llm_calls += 1
                if llm_calls > settings.agent_max_llm_calls:
                    raise AgentError("LLM call limit exceeded")

                try:
                    response, usage = await self.llm.complete(messages=messages, tools=TOOL_DEFINITIONS)
                except LLMError as exc:
                    logger.warning("LLM request failed: %s", exc)
                    raise AgentError("The assistant is temporarily unavailable") from exc

                prompt_tokens += usage.get("prompt_tokens", 0)
                completion_tokens += usage.get("completion_tokens", 0)

                content = response.get("content")
                tool_calls = response.get("tool_calls") or []

                if not tool_calls:
                    answer = content if isinstance(content, str) else ""
                    if not answer.strip():
                        raise AgentError("The model returned an empty answer")
                    root_span.set_attribute("agent.steps", step)
                    root_span.set_attribute("agent.llm_calls", llm_calls)
                    root_span.set_attribute("agent.prompt_tokens", prompt_tokens)
                    root_span.set_attribute("agent.completion_tokens", completion_tokens)
                    return AgentResult(
                        answer=answer,
                        sources=list(sources.values()),
                        tool_calls=all_tool_calls,
                        steps=step,
                        llm_calls=llm_calls,
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                    )

                messages.append({"role": "assistant", "content": content, "tool_calls": tool_calls})

                for call in tool_calls:
                    calls_used += 1
                    if calls_used > settings.agent_max_tool_calls:
                        raise AgentError("Tool call limit exceeded")

                    function = call.get("function") or {}
                    name = function.get("name")
                    arguments = function.get("arguments", "{}")
                    call_id = call.get("id")

                    if not isinstance(call_id, str) or not call_id:
                        raise AgentError("Invalid tool call ID")
                    if not isinstance(name, str) or not isinstance(arguments, str):
                        raise AgentError("Invalid tool call")
                    if len(arguments) > 10000:
                        raise AgentError("Tool arguments are too large")

                    try:
                        result = await self.tools.execute(name=name, raw_arguments=arguments, access=access)
                        status = "success"
                        if name == "search_knowledge":
                            for item in result.get("results", []):
                                key = (item["document_id"], item["version"])
                                sources[key] = {"document_id": item["document_id"], "version": item["version"]}
                    
                    except ToolExecutionError:
                        status = "error"
                        result = {"error": "Tool arguments were invalid or access was denied"}
                    
                    except Exception:
                        logger.exception("Tool execution failed: %s", name)
                        status = "error"
                        result = {"error": "Tool temporarily unavailable"}

                    all_tool_calls.append({"name": name, "status": status, "result": result})
                    messages.append({
                        "role": "tool",
                        "tool_call_id": call_id,
                        "content": json.dumps(result, ensure_ascii=False, default=str),
                    })

            raise AgentError("Agent step limit exceeded")