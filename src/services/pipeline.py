"""The case pipeline: one stage function per step.

These functions are the single implementation of the multi-agent process.
Temporal activities are thin wrappers around them (per-stage retries,
timeouts, durability), and the agent evals call them directly in-process —
same code, two entry points.

Every stage takes JSON-serializable inputs and returns JSON-serializable
outputs, because stage boundaries are also Temporal activity boundaries.
"""

from __future__ import annotations

from typing import Any

from src.core.logger import bind_case_id, get_logger
from src.enums.case_status import CaseStatus, RiskLevel
from src.models.agent_outputs import PolicyFindings, ReviewVerdict
from src.services import rules
from src.agents.runner import run_agent
from src.agents.tools import available_topics
from src.stores.database.repositories import (
    CaseRepository,
    CatalogRepository,
    TraceRepository,
)
from src.stores.database.session import session_scope

logger = get_logger(__name__)


def _case_body(case_id: str) -> tuple[str, str, str]:
    """(body, channel, reservation_id) — or raise if the case is gone."""
    with session_scope() as session:
        case = CaseRepository(session).get(case_id)
        if case is None:
            raise ValueError(f"case {case_id} not found")
        return case.body, case.channel, case.reservation_id


# ---------------------------------------------------------------- stage 0


async def prescreen_stage(case_id: str) -> dict[str, Any]:
    """Deterministic safety pre-screen. On a critical hit the case is fully
    resolved here — safe template response, urgent escalation — and normal
    automation never runs."""
    bind_case_id(case_id)
    body, _, reservation_id = _case_body(case_id)
    result = rules.prescreen(body)

    with session_scope() as session:
        cases = CaseRepository(session)
        trace = TraceRepository(session)
        run = trace.start_run(case_id, "prescreen", "deterministic", {"body": body})
        trace.finish_run(run.id, "succeeded", output=result.to_dict())

        if result.risk is RiskLevel.CRITICAL:
            emergency_number = "112"
            bundle = CatalogRepository(session).get_reservation_bundle(reservation_id)
            if bundle:
                for policy in CatalogRepository(session).get_policies(
                    bundle["property"]["id"], ["emergency"]
                ):
                    value = policy.get("structured_value") or {}
                    emergency_number = value.get("emergency_number", emergency_number)
            safe_reply = rules.safe_emergency_response(emergency_number)
            cases.update(
                case_id,
                status=CaseStatus.ESCALATED_URGENT.value,
                risk_level=RiskLevel.CRITICAL.value,
                intent="emergency",
                proposed_response=safe_reply,
            )
            cases.add_escalation(
                case_id,
                reason=f"Immediate safety risk reported ({result.emergency_class}). "
                "Automation halted; on-call manager must act now.",
                risk_level=RiskLevel.CRITICAL.value,
            )
            logger.warning("case escalated urgently at prescreen: %s", result.flags)
        else:
            cases.update(
                case_id,
                status=CaseStatus.PROCESSING.value,
                risk_level=result.risk.value,
            )
    return result.to_dict()


# ------------------------------------------------------------ agent stages


async def orchestrator_stage(case_id: str) -> dict[str, Any]:
    body, channel, reservation_id = _case_body(case_id)
    plan = await run_agent(
        "orchestrator",
        case_id,
        {
            "guest_message": body,
            "channel": channel,
            # The vocabulary travels as data, not as a mutated prompt: these
            # are the topics this property actually has on file, so a policy
            # added through the admin API is available to the agents at once.
            "available_policy_topics": available_topics(reservation_id),
        },
    )
    with session_scope() as session:
        CaseRepository(session).update(case_id, intent=plan["intent"])
    return plan


async def context_stage(case_id: str) -> dict[str, Any]:
    body, _, _ = _case_body(case_id)
    return await run_agent("reservation_context", case_id, {"guest_message": body})


async def policy_stage(case_id: str, plan: dict[str, Any]) -> dict[str, Any]:
    body, _, reservation_id = _case_body(case_id)
    return await run_agent(
        "policy",
        case_id,
        {
            "guest_message": body,
            "intent": plan.get("intent"),
            "policy_topics": plan.get("policy_topics", []),
            "available_policy_topics": available_topics(reservation_id),
        },
    )


async def response_stage(
    case_id: str, context: dict[str, Any], policy: dict[str, Any]
) -> dict[str, Any]:
    body, _, _ = _case_body(case_id)
    draft = await run_agent(
        "response",
        case_id,
        {"guest_message": body, "context": context, "policy_findings": policy},
    )
    with session_scope() as session:
        CaseRepository(session).update(case_id, proposed_response=draft["reply_text"])
    return draft


async def review_stage(
    case_id: str, draft: dict[str, Any], policy: dict[str, Any]
) -> dict[str, Any]:
    body, _, _ = _case_body(case_id)
    return await run_agent(
        "review",
        case_id,
        {"guest_message": body, "draft": draft, "policy_findings": policy},
    )


# ---------------------------------------------------------------- finalize


async def finalize_stage(
    case_id: str,
    prescreen_result: dict[str, Any],
    policy: dict[str, Any],
    review: dict[str, Any],
    draft: dict[str, Any],
) -> str:
    """The deterministic decision gate. Model outputs are inputs here, never
    the decision itself."""
    bind_case_id(case_id)
    pre = rules.PrescreenResult(
        risk=RiskLevel(prescreen_result["risk"]),
        emergency_class=prescreen_result.get("emergency_class"),
        payment_flag=prescreen_result.get("payment_flag", False),
        flags=prescreen_result.get("flags", []),
    )
    decision = rules.decision_gate(
        pre,
        PolicyFindings.model_validate(policy),
        ReviewVerdict.model_validate(review),
        draft.get("reply_text", ""),
    )
    with session_scope() as session:
        cases = CaseRepository(session)
        cases.update(
            case_id, status=decision.status.value, risk_level=decision.risk.value
        )
        if decision.escalation_reason:
            cases.add_escalation(
                case_id, decision.escalation_reason, decision.risk.value
            )
    logger.info("case finalized as %s", decision.status.value)
    return decision.status.value


async def fail_stage(case_id: str, reason: str, status: str = "failed") -> None:
    bind_case_id(case_id)
    with session_scope() as session:
        CaseRepository(session).update(case_id, status=status)
    logger.error("case marked %s: %s", status, reason)


# ------------------------------------------------------------ human loop


async def apply_decision_stage(case_id: str, decision: dict[str, Any]) -> str:
    """Record the human decision.

    `decision`: {action, edited_response, decided_by_user_id, decided_by} —
    the last two are the operator's identity and the email snapshot taken at
    decision time.
    """
    bind_case_id(case_id)
    action = decision["action"]
    with session_scope() as session:
        cases = CaseRepository(session)
        escalation = cases.latest_escalation(case_id)
        if escalation is None:
            # awaiting_approval cases have no escalation row yet; the human
            # decision itself is the review event, so anchor it to one.
            escalation = cases.add_escalation(
                case_id, "Routine review of proposed response.", "low"
            )
        cases.add_decision(
            escalation,
            action=action,
            edited_response=decision.get("edited_response"),
            decided_by=decision.get("decided_by", "operator"),
            decided_by_user_id=decision.get("decided_by_user_id"),
        )
        if action in ("approve", "edit"):
            fields: dict[str, Any] = {"status": CaseStatus.APPROVED.value}
            if action == "edit" and decision.get("edited_response"):
                fields["proposed_response"] = decision["edited_response"]
            cases.update(case_id, **fields)
            return CaseStatus.APPROVED.value
        cases.update(case_id, status=CaseStatus.REJECTED.value)
        return CaseStatus.REJECTED.value


async def send_stage(case_id: str) -> bool:
    """Simulated send: writes simulated_outbound_messages. Never sends
    anything real. Idempotent via the UNIQUE constraint."""
    bind_case_id(case_id)
    with session_scope() as session:
        cases = CaseRepository(session)
        case = cases.get(case_id)
        if case is None or not case.proposed_response:
            return False
        inserted = cases.record_outbound(case_id, case.proposed_response)
        cases.update(case_id, status=CaseStatus.SENT_SIMULATED.value)
    logger.info("simulated send recorded (new=%s)", inserted)
    return inserted


# ------------------------------------------------------- in-process driver


async def run_case(case_id: str) -> str:
    """Drive a case through the full pipeline in-process — used by the agent
    evals and by any environment without Temporal. The Temporal workflow
    composes the exact same stages as activities."""
    try:
        pre = await prescreen_stage(case_id)
        if pre["risk"] == RiskLevel.CRITICAL.value:
            return CaseStatus.ESCALATED_URGENT.value
        plan = await orchestrator_stage(case_id)
        context = await context_stage(case_id)
        policy = await policy_stage(case_id, plan)
        draft = await response_stage(case_id, context, policy)
        review = await review_stage(case_id, draft, policy)
        return await finalize_stage(case_id, pre, policy, review, draft)
    except Exception as error:
        await fail_stage(case_id, str(error))
        return CaseStatus.FAILED.value
