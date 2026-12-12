from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_dimension: int = 384

   
    rag_collection: str = "nimbusdesk_knowledge"
    rag_top_k: int = 5
    rag_score_threshold: float = 0.35
    rag_max_context_chars: int = 12000

    
    agent_max_steps: int = 6
    agent_max_tool_calls: int = 8
    agent_max_conversation_messages: int = 30

    
    request_timeout: float = 90.0
    max_request_body_bytes: int = 50000


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
