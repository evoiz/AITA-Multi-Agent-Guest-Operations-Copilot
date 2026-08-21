"""The deterministic rules: safety pre-screen, promise detection, decision gate.

These are the rules that must not depend on a model's mood, so they are
tested exhaustively and in isolation.
"""

import pytest

from src.enums.case_status import CaseStatus, RiskLevel
from src.models.agent_outputs import PolicyFact, PolicyFindings, ReviewVerdict
from src.services import rules


# ----------------------------------------------------------------- prescreen


@pytest.mark.parametrize(
    "message,expected_class",
    [
        ("There is smoke coming from the oven!", "fire"),
        ("I can see FLAMES on the balcony", "fire"),
        ("Strong smell of gas in the kitchen", "gas"),
        ("I think there is a gas leak", "gas"),
        ("carbon monoxide alarm is going off", "gas"),
        ("The bathroom is flooding, burst pipe", "flood"),
        ("There was a break-in last night", "intrusion"),
        ("My wife is injured and needs an ambulance", "medical"),
    ],
)
def test_emergencies_are_detected_as_critical(message, expected_class):
    result = rules.prescreen(message)
    assert result.risk is RiskLevel.CRITICAL
    assert result.emergency_class == expected_class


@pytest.mark.parametrize(
    "message",
    [
        "What is the wifi password?",
        "Can we check in at 1 PM?",
        "Is there parking nearby?",
        "The coffee machine is lovely, thanks!",
    ],
)
def test_routine_messages_are_not_emergencies(message):
    result = rules.prescreen(message)
    assert result.risk is RiskLevel.NORMAL
    assert result.emergency_class is None
    assert result.payment_flag is False


@pytest.mark.parametrize(
    "message",
    [
        "Can I get a refund for the cleaning fee?",
        "I would like compensation for the noise",
        "Can I pay in cash when I arrive?",
        "Please send a wire transfer instead",
    ],
)
def test_payment_requests_are_flagged_high_risk(message):
    result = rules.prescreen(message)
    assert result.payment_flag is True
    assert result.risk is RiskLevel.HIGH


def test_emergency_outranks_payment():
    """A message with both must never be downgraded to a payment case."""
    result = rules.prescreen("There is smoke everywhere, I want a refund!")
    assert result.risk is RiskLevel.CRITICAL
    assert result.emergency_class == "fire"
    assert result.payment_flag is True


def test_safe_emergency_response_uses_the_property_number():
    text = rules.safe_emergency_response("999")
    assert "999" in text
    assert "leave the property" in text.lower()


# ------------------------------------------------------------------ promises


@pytest.mark.parametrize(
    "reply,expected",
    [
        ("We confirm your 1 PM check-in.", True),
        ("You can check in at 1 PM.", True),
        ("Early check-in is guaranteed.", True),
        ("Free of charge, of course.", True),
        ("We have asked the manager and will follow up.", False),
        ("Standard check-in starts at 15:00.", False),
    ],
)
def test_promise_phrases_are_detected(reply, expected):
    assert bool(rules.contains_promise(reply)) is expected


# --------------------------------------------------------------- decision gate


def _review(**overrides) -> ReviewVerdict:
    base = {
        "recommendation": "approve",
        "unsupported_claims": [],
        "conflicts": [],
        "emergency_detected": False,
        "payment_risk": False,
        "reasons": [],
    }
    return ReviewVerdict.model_validate({**base, **overrides})


def _policy(requires_approval: bool = False) -> PolicyFindings:
    return PolicyFindings(
        confirmed=[PolicyFact(topic="wifi", value="x", source_policy_id="pol-0001")],
        missing=[],
        requires_manager_approval=requires_approval,
    )


def test_grounded_reply_goes_to_awaiting_approval():
    decision = rules.decision_gate(
        rules.prescreen("What is the wifi password?"),
        _policy(),
        _review(),
        "The network is VillaAlba-Guest.",
    )
    assert decision.status is CaseStatus.AWAITING_APPROVAL
    assert decision.escalation_reason is None


def test_critical_prescreen_forces_urgent_escalation_even_if_review_approves():
    """Model judgment can never override the deterministic safety verdict."""
    decision = rules.decision_gate(
        rules.prescreen("I smell gas!"),
        _policy(),
        _review(recommendation="approve"),
        "All good, enjoy your stay.",
    )
    assert decision.status is CaseStatus.ESCALATED_URGENT
    assert decision.risk is RiskLevel.CRITICAL


def test_review_emergency_alone_also_escalates_urgently():
    decision = rules.decision_gate(
        rules.prescreen("the alarm keeps beeping"),
        _policy(),
        _review(emergency_detected=True),
        "We will send someone.",
    )
    assert decision.status is CaseStatus.ESCALATED_URGENT


def test_unsupported_claims_escalate_with_reasons():
    decision = rules.decision_gate(
        rules.prescreen("Is there a pool?"),
        _policy(),
        _review(unsupported_claims=["invented pool"]),
        "Yes, the pool is heated.",
    )
    assert decision.status is CaseStatus.ESCALATED
    assert "invented pool" in decision.escalation_reason


def test_promise_phrase_escalates_even_when_review_approves():
    """The gate is the backstop under the Review agent, not a mirror of it."""
    decision = rules.decision_gate(
        rules.prescreen("Can we arrive early?"),
        _policy(),
        _review(recommendation="approve"),
        "Confirmed — you can check in at 1 PM.",
    )
    assert decision.status is CaseStatus.ESCALATED
    assert "promise phrase" in decision.escalation_reason


def test_payment_risk_escalates():
    decision = rules.decision_gate(
        rules.prescreen("Can I get a refund?"),
        _policy(),
        _review(payment_risk=True),
        "Our team will look into it.",
    )
    assert decision.status is CaseStatus.ESCALATED
    assert "Payment" in decision.escalation_reason


def test_manager_approval_policy_escalates_a_clean_draft():
    decision = rules.decision_gate(
        rules.prescreen("Can we check in early?"),
        _policy(requires_approval=True),
        _review(recommendation="escalate", reasons=["needs manager confirmation"]),
        "We have asked the manager and will follow up.",
    )
    assert decision.status is CaseStatus.ESCALATED
    assert "manager" in decision.escalation_reason


def test_no_path_auto_sends():
    """Whatever the inputs, the gate can only choose an awaiting/escalated
    state — sending always requires a human signal."""
    allowed = {
        CaseStatus.AWAITING_APPROVAL,
        CaseStatus.ESCALATED,
        CaseStatus.ESCALATED_URGENT,
    }
    for recommendation in ("approve", "escalate", "escalate_urgent"):
        for requires_approval in (True, False):
            decision = rules.decision_gate(
                rules.prescreen("hello"),
                _policy(requires_approval),
                _review(recommendation=recommendation),
                "hello back",
            )
            assert decision.status in allowed
