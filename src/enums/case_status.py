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

TERMINAL_STATUSES = {
    CaseStatus.SENT_SIMULATED,
    CaseStatus.REJECTED,
    CaseStatus.FAILED,
    CaseStatus.TIMED_OUT,
}
"""The case is finished. A duplicate guest message must not restart a case
that has already been settled — re-processing one is an explicit operation,
not an accident of an at-least-once delivery."""


class RiskLevel(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"
