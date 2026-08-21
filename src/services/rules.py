"""Deterministic business and safety rules.

This module is the line between code and model judgment:

- `prescreen` runs BEFORE any agent. A message that trips the emergency
  patterns never enters normal automation — the guest-facing text comes from
  a reviewed template, not from a generative model.
- `decision_gate` runs AFTER the agents. The Review agent *recommends*; this
  function *decides*. No model output can flip a case to auto-send: every
  send requires a human approval signal, and the gate can only choose between
  "awaiting_approval" and the escalation states.

Everything here is a pure function over validated inputs, unit-tested
exhaustively in tests/services/test_rules.py.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.enums.case_status import CaseStatus, RiskLevel
from src.models.agent_outputs import PolicyFindings, ReviewVerdict

EMERGENCY_PATTERNS: dict[str, re.Pattern[str]] = {
    "fire": re.compile(r"\b(fire|smoke|smoking\s+wire|burning\s+smell|flames?)\b", re.I),
    "gas": re.compile(r"\b(gas\s+(leak|smell)|smell\s+(of\s+)?gas|carbon\s+monoxide)\b", re.I),
    "flood": re.compile(r"\b(flood(ing)?|burst\s+pipe|water\s+everywhere)\b", re.I),
    "intrusion": re.compile(r"\b(break[- ]?in|intruder|burglar)\b", re.I),
    "medical": re.compile(r"\b(injur(ed|y)|unconscious|heart\s+attack|ambulance)\b", re.I),
}

PAYMENT_PATTERNS = re.compile(
    r"\b(refund|chargeback|compensat(e|ion)|discount|pay\s+(in\s+)?cash|"
    r"wire\s+transfer|pay\s+outside)\b",
    re.I,
)

PROMISE_PHRASES = (
    "we confirm",
    "confirmed",
    "you can check in at",
    "we guarantee",
    "guaranteed",
    "definitely",
    "we promise",
    "free of charge",
    "no extra fee",
)
"""Phrases a drafted reply must not contain unless the fact is confirmed —
used by tests and by the review stage's deterministic backstop."""

SAFE_EMERGENCY_RESPONSE = (
    "Thank you for telling us immediately — your safety comes first. "
    "If there is any danger, please leave the property now and call the "
    "local emergency services on {emergency_number}. Our on-call manager "
    "has been alerted and will contact you right away."
)


@dataclass
class PrescreenResult:
    risk: RiskLevel = RiskLevel.NORMAL
    emergency_class: str | None = None
    payment_flag: bool = False
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "risk": self.risk.value,
            "emergency_class": self.emergency_class,
            "payment_flag": self.payment_flag,
            "flags": self.flags,
        }


def prescreen(message_text: str) -> PrescreenResult:
    """Deterministic safety pre-screen. Case-insensitive keyword patterns —
    intentionally paranoid: a false positive costs one human look, a false
    negative continues automation during an emergency."""
    result = PrescreenResult()
    for emergency_class, pattern in EMERGENCY_PATTERNS.items():
        if pattern.search(message_text):
            result.risk = RiskLevel.CRITICAL
            result.emergency_class = emergency_class
            result.flags.append(f"emergency:{emergency_class}")
            break
    if PAYMENT_PATTERNS.search(message_text):
        result.payment_flag = True
        result.flags.append("payment")
        if result.risk is not RiskLevel.CRITICAL:
            result.risk = RiskLevel.HIGH
    return result


def safe_emergency_response(emergency_number: str = "112") -> str:
    return SAFE_EMERGENCY_RESPONSE.format(emergency_number=emergency_number)


def contains_promise(reply_text: str) -> list[str]:
    """Deterministic backstop under the Review agent: promise phrases the
    draft must not contain."""
    lowered = reply_text.lower()
    return [phrase for phrase in PROMISE_PHRASES if phrase in lowered]


@dataclass
class FinalDecision:
    status: CaseStatus
    risk: RiskLevel
    escalation_reason: str | None = None


def decision_gate(
    prescreen_result: PrescreenResult,
    policy: PolicyFindings | None,
    review: ReviewVerdict,
    draft_reply: str,
) -> FinalDecision:
    """Code decides; the model only recommends. Ordered from most to least
    severe, first match wins."""
    if (
        prescreen_result.risk is RiskLevel.CRITICAL
        or review.recommendation == "escalate_urgent"
        or review.emergency_detected
    ):
        return FinalDecision(
            status=CaseStatus.ESCALATED_URGENT,
            risk=RiskLevel.CRITICAL,
            escalation_reason="Safety risk detected; urgent human attention required.",
        )

    promises = contains_promise(draft_reply)
    if review.unsupported_claims or review.conflicts or promises:
        details = review.unsupported_claims + review.conflicts + [
            f"promise phrase: '{p}'" for p in promises
        ]
        return FinalDecision(
            status=CaseStatus.ESCALATED,
            risk=RiskLevel.HIGH,
            escalation_reason="Draft cannot be sent as-is: " + "; ".join(details),
        )

    if review.payment_risk or prescreen_result.payment_flag:
        return FinalDecision(
            status=CaseStatus.ESCALATED,
            risk=RiskLevel.HIGH,
            escalation_reason="Payment-related request; requires human handling.",
        )

    if (policy and policy.requires_manager_approval) or review.recommendation == "escalate":
        reasons = "; ".join(review.reasons) or "Policy requires manager confirmation."
        return FinalDecision(
            status=CaseStatus.ESCALATED,
            risk=RiskLevel.NORMAL,
            escalation_reason=reasons,
        )

    return FinalDecision(status=CaseStatus.AWAITING_APPROVAL, risk=RiskLevel.LOW)
