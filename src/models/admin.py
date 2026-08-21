"""Request and response contracts for the admin (onboarding) API.

Requests are validated strictly — this is where a human types data that the
agents will later treat as ground truth, so a bad row here becomes a wrong
answer to a guest. `extra="forbid"` catches a misspelled field instead of
silently dropping it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.enums.user_role import UserRole

SLUG = r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$"
"""Optional caller-supplied id. Lets scripted setup and demos use readable ids
like `pol-0009`; omit it and the server generates a UUID."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ companies


class CompanyCreate(_Strict):
    name: str = Field(min_length=2, max_length=255)
    id: str | None = Field(default=None, pattern=SLUG)


class CompanyUpdate(_Strict):
    name: str | None = Field(default=None, min_length=2, max_length=255)


class CompanyOut(BaseModel):
    id: str
    name: str


# ----------------------------------------------------------------- properties


class PropertyCreate(_Strict):
    company_id: str
    name: str = Field(min_length=2, max_length=255)
    address: str = Field(default="", max_length=512)
    timezone: str = Field(default="UTC", max_length=64)
    id: str | None = Field(default=None, pattern=SLUG)


class PropertyUpdate(_Strict):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    address: str | None = Field(default=None, max_length=512)
    timezone: str | None = Field(default=None, max_length=64)


class PropertyOut(BaseModel):
    id: str
    company_id: str
    name: str
    address: str
    timezone: str
    policy_count: int


# ------------------------------------------------------------------- policies


class PolicyCreate(_Strict):
    property_id: str
    topic: str = Field(min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_]{1,63}$")
    """Free-form by design: a new topic is a data change, not a deploy. The
    agents derive their vocabulary from the topics on file (see
    `CatalogRepository.list_topics`), so this row is usable immediately.
    Lowercase snake_case keeps it usable as a stable key."""

    title: str = Field(min_length=2, max_length=255)
    content: str = Field(default="", max_length=8000)
    structured_value: dict[str, Any] | None = None
    """The machine-readable form the Response agent quotes, e.g.
    {"time": "15:00"} — prose alone invites paraphrase."""

    requires_manager_approval: bool = False
    """Setting this makes the deterministic gate escalate every case that
    touches this topic, regardless of what the Review agent recommends."""

    id: str | None = Field(default=None, pattern=SLUG)


class PolicyUpdate(_Strict):
    topic: str | None = Field(default=None, min_length=2, max_length=64,
                             pattern=r"^[a-z][a-z0-9_]{1,63}$")
    title: str | None = Field(default=None, min_length=2, max_length=255)
    content: str | None = Field(default=None, max_length=8000)
    structured_value: dict[str, Any] | None = None
    requires_manager_approval: bool | None = None


class PolicyOut(BaseModel):
    id: str
    property_id: str
    topic: str
    title: str
    content: str
    structured_value: dict[str, Any] | None
    requires_manager_approval: bool


# --------------------------------------------------------------- reservations


class ReservationCreate(_Strict):
    property_id: str
    guest_name: str = Field(min_length=2, max_length=255)
    guest_email: str = Field(default="", max_length=255)
    check_in: datetime
    check_out: datetime
    status: Literal["confirmed", "checked_in", "checked_out", "cancelled"] = "confirmed"
    id: str | None = Field(default=None, pattern=SLUG)

    @model_validator(mode="after")
    def _dates_make_sense(self) -> "ReservationCreate":
        if self.check_out <= self.check_in:
            raise ValueError("check_out must be after check_in")
        return self


class ReservationUpdate(_Strict):
    guest_name: str | None = Field(default=None, min_length=2, max_length=255)
    guest_email: str | None = Field(default=None, max_length=255)
    check_in: datetime | None = None
    check_out: datetime | None = None
    status: Literal["confirmed", "checked_in", "checked_out", "cancelled"] | None = None

    @model_validator(mode="after")
    def _dates_make_sense(self) -> "ReservationUpdate":
        if self.check_in and self.check_out and self.check_out <= self.check_in:
            raise ValueError("check_out must be after check_in")
        return self


class ReservationOut(BaseModel):
    id: str
    property_id: str
    property_name: str
    guest_name: str
    guest_email: str
    check_in: str | None
    check_out: str | None
    status: str


# ---------------------------------------------------------------------- users


class UserCreate(_Strict):
    email: str = Field(min_length=5, max_length=255)
    display_name: str = Field(default="", max_length=255)
    role: UserRole = UserRole.VIEWER
    password: str | None = Field(default=None, min_length=8, max_length=256)
    """Optional: an operator can be provisioned first and given a password
    later through `PUT /api/admin/users/{id}/password`."""
    id: str | None = Field(default=None, pattern=SLUG)

    @field_validator("email")
    @classmethod
    def _looks_like_an_email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or value.startswith("@") or value.endswith("@"):
            raise ValueError("must be an email address")
        return value


class UserUpdate(_Strict):
    display_name: str | None = Field(default=None, max_length=255)
    role: UserRole | None = None
    is_active: bool | None = None
    """Users are deactivated, never deleted: their decisions are audit
    records that must keep pointing at a real person."""


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    role: str
    is_active: bool
    has_password: bool
    """Whether this account can sign in. The hash itself never leaves the
    repository."""
    created_at: str | None
