"""Settings, read from exactly one `.env` at the repository root.

The path is resolved from this file rather than from the working directory,
so `uvicorn` from the repo root, `celery` from a subdirectory, `pytest`, and
the Docker image all load the same file. There is no second `.env` anywhere in
the tree — Compose reads this one too, for both interpolation and the
containers' environment.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[2]
"""Repository root: the single place a `.env` file is read from."""


class Settings(BaseSettings):
    # ------------------------------------------------------------ application
    app_name: str = "AITA Guest Ops Copilot"
    app_version: str = "0.1.0"
    log_level: Literal[
        "CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"
    ] = "INFO"

    # ------------------------------------------------------------ generation
    llm_provider: str = "anthropic"
    """Selects the provider the factory builds. Any registered name works."""

    llm_model_id: str | None = None
    """Overrides the provider's default. Required by providers that declare
    no default (see `BaseLLMProvider.default_model_id`)."""

    llm_api_key: SecretStr | None = None
    """Generic fallback, used when no provider-specific key is set. Enough on
    its own for a single-vendor deployment."""

    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None

    llm_max_tokens: int = Field(default=4096, gt=0)
    llm_timeout_seconds: float = Field(default=120.0, gt=0)
    llm_max_retries: int = Field(default=3, ge=0, le=10)
    llm_retry_base_delay: float = Field(default=2.0, gt=0, le=300)
    """Exponential backoff base in seconds: delay = base * 2 ** retry."""

    # -------------------------------------------------------------- database
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@localhost:5432/aita_guest_ops_copilot"
    )
    """Also read by Alembic, through this same object — there is no second
    place to configure a connection."""

    database_pool_size: int = Field(default=5, gt=0)
    database_max_overflow: int = Field(default=10, ge=0)
    database_echo: bool = False

    # -------------------------------------------------------------- frontend
    cors_origins: list[str] = ["http://localhost:5173"]
    """Only needed when the UI is served from a different origin than the API.
    The dev server and the nginx image both proxy the API paths, so the
    default setup is same-origin and never hits CORS."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
