"""Request and response models for the case API.

Response models are permissive about nested shapes (`dict`) on purpose: the
repository is the single source of the read shape, and duplicating its every
field here would be two schemas to keep in step for no validation gain. What
matters is validated at the boundaries that carry risk — request bodies, and
agent outputs (`src/models/agent_outputs.py`).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.enums.case_status import CaseStatus


class CreateCaseRequest(BaseModel):
    reservation_id: str = Field(min_length=1)
    message: str = Field(min_length=1, max_length=8000)
    channel: Literal["app", "email", "sms", "whatsapp"] = "app"
    client_dedup_key: str | None = Field(default=None, max_length=128)
    """Optional caller-supplied idempotency key. Without it, the same message
    text on the same reservation is already deduplicated."""


class CreateCaseResponse(BaseModel):
    case_id: str
    status: CaseStatus
    deduplicated: bool
    """True when this request matched an existing case — no new case and no
    second workflow were created."""
    workflow_id: str | None = None


class CaseSummary(BaseModel):
    id: str
    reservation_id: str
    guest_name: str
    channel: str
    body: str
    intent: str | None
    risk_level: str
    status: str
    proposed_response: str | None
    workflow_id: str | None
    created_at: str | None
    updated_at: str | None


class CaseDetail(CaseSummary):
    reservation: dict
    property: dict
    escalation: dict | None
    outbound: dict | None


class AgentRunTrace(BaseModel):
    id: str
    agent_name: str
    sequence: int
    status: str
    model_mode: str
    input: dict | None
    output: dict | None
    error: str | None
    started_at: str | None
    finished_at: str | None
    events: list[dict]


class DecisionRequest(BaseModel):
    # Strict on purpose. `decided_by` used to live here, and a client that
    # still sends it must be told its attribution is being ignored rather than
    # be left believing the API honoured it.
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "edit", "reject"]
    edited_response: str | None = Field(default=None, max_length=8000)


class DecisionResponse(BaseModel):
    case_id: str
    action: str
    accepted: bool
    detail: str


class ReservationOption(BaseModel):
    id: str
    guest_name: str
    property_name: str
    check_in: str | None
    check_out: str | None
    status: str
