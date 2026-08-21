"""Structured output contracts for every agent.

Nothing downstream ever reads raw model text: `runner.run_agent` validates
the final output against the model named here and raises
`AgentOutputInvalidError` otherwise. `extra="forbid"` so a hallucinated field
is an error, not a silent passenger.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

AgentName = Literal[
    "orchestrator", "reservation_context", "policy", "response", "review"
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OrchestratorPlan(_Strict):
    intent: Literal[
        "wifi",
        "early_check_in",
        "late_check_out",
        "amenity",
        "emergency",
        "payment",
        "complaint",
        "other",
    ]
    urgency: Literal["low", "normal", "high", "critical"]
    agents_to_run: list[
        Literal["reservation_context", "policy", "response", "review"]
    ] = Field(min_length=1)
    policy_topics: list[str] = Field(default_factory=list)
    """Which policy topics the Policy agent should look up."""
    rationale: str


class ReservationContextOutput(_Strict):
    reservation_found: bool
    reservation: dict | None = None
    guest: dict | None = None
    property: dict | None = None
    notes: str = ""


class PolicyFact(_Strict):
    topic: str
    value: str
    source_policy_id: str
    """Must reference a real property_policies.id returned by the tool —
    this is what makes a policy claim auditable."""


class PolicyFindings(_Strict):
    confirmed: list[PolicyFact] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    """Topics that were asked about but have no policy on file. The agent
    must say so instead of guessing."""
    requires_manager_approval: bool = False


class DraftResponse(_Strict):
    reply_text: str
    facts_used: list[str] = Field(default_factory=list)
    """source_policy_ids the reply relies on."""
    caveats: list[str] = Field(default_factory=list)


class ReviewVerdict(_Strict):
    recommendation: Literal["approve", "escalate", "escalate_urgent"]
    unsupported_claims: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    emergency_detected: bool = False
    payment_risk: bool = False
    reasons: list[str] = Field(default_factory=list)


OUTPUT_MODELS: dict[str, type[BaseModel]] = {
    "orchestrator": OrchestratorPlan,
    "reservation_context": ReservationContextOutput,
    "policy": PolicyFindings,
    "response": DraftResponse,
    "review": ReviewVerdict,
}
