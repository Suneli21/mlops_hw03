from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class ServiceSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SERVICE_", extra="ignore")
    data_file: Path = Path("data/service_state.json")


service_settings = ServiceSettings()