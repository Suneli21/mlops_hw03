import asyncio
import json
from typing import Any
import httpx
from nimbusdesk.core.config import settings
from nimbusdesk.infrastructure.tracing import get_tracer


class LLMError(RuntimeError):
    pass


class OpenAICompatibleClient:
    def __init__(self) -> None:
        if not settings.llm_api_key:
            raise LLMError("LLM_API_KEY is not configured")
        self.base_url = settings.llm_base_url.rstrip("/")
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.timeout = settings.llm_timeout

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": settings.llm_temperature,
            "max_tokens": settings.llm_max_output_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://nimbusdesk.local",
            "X-Title": "NimbusDesk AI Support",
        }

        tracer = get_tracer()
        with tracer.start_as_current_span("llm.complete") as span:
            span.set_attribute("llm.model", self.model)
            span.set_attribute("llm.temperature", settings.llm_temperature)
            span.set_attribute("llm.max_output_tokens", settings.llm_max_output_tokens)

            last_exc: Exception | None = None
            for attempt in range(settings.llm_max_retries + 1):
                try:
                    async with httpx.AsyncClient(timeout=self.timeout) as client:
                        response = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                    if response.status_code == 429 or 500 <= response.status_code < 600:
                        raise httpx.HTTPStatusError(f"transient {response.status_code}", request=response.request, response=response)
                    response.raise_for_status()
                    data = response.json()
                    usage = data.get("usage") or {}
                    span.set_attribute("llm.prompt_tokens", usage.get("prompt_tokens", 0))
                    span.set_attribute("llm.completion_tokens", usage.get("completion_tokens", 0))
                    break
                except httpx.TimeoutException as exc:
                    last_exc = LLMError("LLM request timed out")
                except httpx.HTTPStatusError as exc:
                    if exc.response.status_code in (429,) or 500 <= exc.response.status_code < 600:
                        last_exc = LLMError(f"LLM provider returned {exc.response.status_code}")
                        await asyncio.sleep(min(2 ** attempt, 4))
                        continue
                    raise LLMError(f"LLM provider returned HTTP {exc.response.status_code}") from exc
                except (httpx.HTTPError, json.JSONDecodeError) as exc:
                    last_exc = LLMError("LLM provider request failed")
                    await asyncio.sleep(min(2 ** attempt, 4))
                    continue
            else:
                raise last_exc or LLMError("LLM call failed")

            try:
                return data["choices"][0]["message"]
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMError("Unexpected LLM response format") from exc