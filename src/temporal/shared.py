"""Payload types shared by the workflow, the activities, and the API client.

Kept free of SQLAlchemy/ADK imports: this module is imported inside the
workflow sandbox.
"""

from typing import Literal

from pydantic import BaseModel

SIGNAL_HUMAN_DECISION = "human_decision"


class CaseInput(BaseModel):
    case_id: str
    approval_timeout_hours: int = 24


class HumanDecision(BaseModel):
    action: Literal["approve", "edit", "reject"]
    edited_response: str | None = None
    decided_by_user_id: str | None = None
    """The operator's row id — resolved server-side, never client-supplied."""
    decided_by: str = "operator"
    """Their email, captured here and stored as an immutable audit snapshot."""


def workflow_id_for(case_id: str) -> str:
    return f"guest-case-{case_id}"
