"""Settings, read from exactly one `.env` at the repository root.

The path is resolved from this file rather than from the working directory,
so `uvicorn` from the repo root, the Temporal worker, `pytest`, and the
Docker image all load the same file. There is no second `.env` anywhere in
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

    # ---------------------------------------------------------------- agents
    model_mode: Literal["fake", "live"] = "fake"
    """`fake` runs the deterministic FakeLlm so the whole pipeline (tools,
    validation, Temporal, persistence) works with no API key. `live` uses
    `agent_model` below."""

    agent_model: str = "gemini-2.5-flash"
    """Model for live mode. A name starting with `gemini` is passed to ADK
    natively; anything else is wrapped in ADK's LiteLlm connector, so e.g.
    `cohere/command-a-03-2025` works with a COHERE_API_KEY in the .env."""

    google_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    cohere_api_key: SecretStr | None = None

    agent_max_output_tokens: int = Field(default=2048, gt=0)
    agent_temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    """Low by default: every agent classifies, retrieves or grounds — none of
    them benefits from invention."""

    agent_timeout_seconds: float = Field(default=75.0, gt=0)
    """Per model call. Kept below the workflow's activity timeout so a slow
    provider yields a clean Temporal retry rather than a killed activity."""

    # --------------------------------------------------------------- identity
    jwt_secret: SecretStr | None = None
    """HS256 signing key. When unset, a random key is generated per process
    rather than falling back to a shared default — safe by default, at the cost
    of tokens not surviving a restart or spanning replicas."""

    jwt_expiry_minutes: int = Field(default=480, gt=0, le=10080)
    """Session length. Eight hours: one shift."""

    admin_email: str = "admin@aurorastays.example"
    admin_password: SecretStr | None = None
    """The bootstrap administrator, applied by `python -m scripts.seed`. With
    no password the account exists but cannot sign in, and the seed says so."""

    demo_user_password: SecretStr | None = None
    """Optional shared password for the seeded operator and viewer accounts, so
    role enforcement can be demonstrated. Seed data only — never a real
    account."""

    admin_api_key: SecretStr | None = None
    """Optional second factor on the /api/admin routes, on top of the admin
    role: when set, those requests must also carry a matching X-Admin-Key.
    Empty by default so the local demo needs no setup."""

    # --------------------------------------------------------------- temporal
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "guest-ops"
    approval_timeout_hours: int = Field(default=24, gt=0)
    """How long a workflow waits for a human decision before recording the
    case as timed out."""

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
