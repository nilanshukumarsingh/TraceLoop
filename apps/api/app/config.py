from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


def normalize_async_database_url(url: str) -> str:
    """Convert standard postgresql:// URLs (e.g. Neon) into asyncpg-compatible URLs."""
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        # asyncpg does not accept libpq's channel_binding or sslmode query params directly
        query.pop("channel_binding", None)
        sslmode = query.pop("sslmode", None)
        if sslmode and "ssl" not in query:
            query["ssl"] = sslmode
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = f"sqlite+aiosqlite:///{(ROOT_DIR / 'traceloop.db').as_posix()}"
    redis_url: str = "redis://localhost:6379/0"
    mlflow_tracking_uri: str = f"sqlite:///{(ROOT_DIR / 'ml_artifacts' / 'mlflow.db').as_posix()}"
    github_webhook_secret: str = "traceloop_dev_secret"

    # LLM providers (Gemini / OpenAI-compatible primary; Anthropic optional)
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = ""
    anthropic_api_key: str = ""
    llm_provider: str = "gemini"
    llm_model: str = "gemini-2.5-flash"

    demo_service_url: str = "http://localhost:8080"
    ml_artifacts_dir: str = str(ROOT_DIR / "ml_artifacts")
    scenarios_path: str = str(ROOT_DIR / "data" / "manifests" / "scenarios.json")

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, v: str) -> str:
        return normalize_async_database_url(v) if isinstance(v, str) else v


settings = Settings()
