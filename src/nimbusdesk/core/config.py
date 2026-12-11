from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "NimbusDesk AI Support"
    environment: str = "development"

    database_url: str = "postgresql+asyncpg://nimbusdesk:nimbusdesk@localhost:5432/nimbusdesk"

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None

    service_state_url: str = "http://localhost:8001"
    service_state_timeout: float = 5.0



@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()