from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")
    app_name: str = "NimbusDesk"
    app_version: str = "0.1.0"
    app_env: str = "development"

    host: str = "0.0.0.0"
    port: int = 8000

    log_level: str = "INFO"
    database_url: str = "postgresql+asyncpg://nimbusdesk:nimbusdesk_dev@localhost:5432/nimbusdesk"

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()