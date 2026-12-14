from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import AliasChoices, Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False)

    app_name: str = "NimbusDesk AI Support"
    environment: str = "development"

    database_url: str = "postgresql+asyncpg://nimbusdesk:nimbusdesk@localhost:5432/nimbusdesk"
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None

    service_state_url: str = "http://localhost:8001"
    service_state_timeout: float = 5.0

    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: str | None = None
    llm_model: str = "openai/gpt-oss-20b"
    llm_timeout: float = 60.0
    llm_max_retries: int = 2
    llm_temperature: float = 0.0
    llm_max_output_tokens: int = 1200

    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dimension: int = 384

    rag_collection: str = "nimbusdesk_knowledge"
    rag_top_k: int = 8
    rag_score_threshold: float = 0.15
    rag_max_context_chars: int = 12000
    rag_query_rewrite: bool = False
    rag_rewrite_prompt: str = "Ты помогаешь искать в базе знаний NimbusDesk. Перепиши вопрос пользователя в короткий поисковый запрос на русском, сохранив ключевые термины и сущности. Верни ТОЛЬКО переписанный запрос, без объяснений и кавычек."

    memory_collection: str = "nimbusdesk_memory"
    memory_top_k: int = 5

    agent_max_steps: int = 8
    agent_max_tool_calls: int = 8
    agent_max_llm_calls: int = 8
    agent_max_conversation_messages: int = 30
    agent_timeout_seconds: float = 90.0

    request_timeout: float = 90.0
    max_request_body_bytes: int = 50000

    auth_tokens_raw: str = Field(default="", validation_alias=AliasChoices("AUTH_TOKENS", "AUTH_TOKENS_RAW"))

    otel_enabled: bool = False
    otel_endpoint: str = "http://phoenix:6006/v1/traces"

    @property
    def auth_tokens(self) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for chunk in self.auth_tokens_raw.split(","):
            chunk = chunk.strip()
            if not chunk:
                continue
            parts = chunk.split(":")
            if len(parts) != 4:
                continue
            token, tenant_id, user_id, role = parts
            result[token] = {"tenant_id": tenant_id, "user_id": user_id, "role": role}
        return result


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()