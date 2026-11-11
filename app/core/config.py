from functools import lru_cache
from pathlib import Path
import os
import yaml
from pydantic import BaseModel, Field


class ProviderConfig(BaseModel):
    type: str = "openai_compatible"
    base_url: str
    api_key_env: str = "OPENAI_API_KEY"
    timeout_seconds: int = 90


class AgentConfig(BaseModel):
    provider: str
    model: str
    temperature: float = 0.0
    max_tokens: int = 3000
    skills: list[str] = Field(default_factory=list)


class AppConfig(BaseModel):
    name: str = "Semantic Protection Pipeline"
    environment: str = "development"
    debug: bool = False
    max_rewrite_attempts: int = 3
    leakage_threshold: float = 20
    request_timeout_seconds: int = 90


class DatabaseConfig(BaseModel):
    url: str = "sqlite:///./data/semantic_protection.db"


class Settings(BaseModel):
    app: AppConfig
    database: DatabaseConfig
    providers: dict[str, ProviderConfig]
    agents: dict[str, AgentConfig]


def load_settings(path: str | Path | None = None) -> Settings:
    config_path = Path(path or os.getenv("APP_CONFIG", "config.yaml"))
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if os.getenv("DATABASE_URL"):
        raw.setdefault("database", {})["url"] = os.environ["DATABASE_URL"]
    return Settings.model_validate(raw)


@lru_cache
def get_settings() -> Settings:
    return load_settings()
