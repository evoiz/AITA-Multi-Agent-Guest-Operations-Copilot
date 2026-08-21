from enum import Enum


class CaseStatus(str, Enum):
    """Lifecycle of a guest-message case. The workflow owns transitions;
    the API only reads these and validates human decisions against them."""

    RECEIVED = "received"
    PROCESSING = "processing"
    AWAITING_APPROVAL = "awaiting_approval"
    ESCALATED = "escalated"
    ESCALATED_URGENT = "escalated_urgent"
    APPROVED = "approved"
    REJECTED = "rejected"
    SENT_SIMULATED = "sent_simulated"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


APPROVABLE_STATUSES = {
    CaseStatus.AWAITING_APPROVAL,
    CaseStatus.ESCALATED,
    CaseStatus.ESCALATED_URGENT,
}
"""Statuses from which a human decision (approve/edit/reject) is legal."""


class RiskLevel(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"
