"""Request and response contracts for signing in."""

from pydantic import BaseModel, ConfigDict, Field

from src.models.admin import UserOut


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)
    """Length is bounded but not otherwise validated here: a wrong password is
    a 401, and telling a caller their input failed a *format* rule would leak
    what the real rule is."""


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    """Seconds until the token expires, so the client can sign the operator
    out before a request fails rather than after."""

    user: UserOut


class MeResponse(BaseModel):
    user: UserOut
    expires_at: str
    """When this session ends, as ISO-8601 — the dashboard shows it and stops
    trusting the token afterwards."""


class PasswordUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=8, max_length=256)
    """Set or replace an operator's password. Minimum length is enforced here
    and again in `hash_password`, because this is the one place a weak
    credential can enter the system."""
