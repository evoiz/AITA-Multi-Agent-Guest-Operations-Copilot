"""Temporal activities: thin wrappers over the pipeline stage functions.

The pipeline owns all logic and persistence; activities only add the Temporal
contract (names, heartbeat-ability, serializable ins and outs). Everything
here is idempotent per stage — a retried activity re-runs its stage against
the case row, and appends a new agent_run rather than corrupting the old one,
so the trace shows every attempt.
"""

from __future__ import annotations

from typing import Any

from temporalio import activity

from src.services import pipeline


@activity.defn
async def prescreen_case(case_id: str) -> dict[str, Any]:
    return await pipeline.prescreen_stage(case_id)


@activity.defn
async def run_orchestrator(case_id: str) -> dict[str, Any]:
    return await pipeline.orchestrator_stage(case_id)


@activity.defn
async def run_reservation_context(case_id: str) -> dict[str, Any]:
    return await pipeline.context_stage(case_id)


@activity.defn
async def run_policy(case_id: str, plan: dict[str, Any]) -> dict[str, Any]:
    return await pipeline.policy_stage(case_id, plan)


@activity.defn
async def run_response(
    case_id: str, context: dict[str, Any], policy: dict[str, Any]
) -> dict[str, Any]:
    return await pipeline.response_stage(case_id, context, policy)


@activity.defn
async def run_review(
    case_id: str, draft: dict[str, Any], policy: dict[str, Any]
) -> dict[str, Any]:
    return await pipeline.review_stage(case_id, draft, policy)


@activity.defn
async def finalize_decision(
    case_id: str,
    prescreen_result: dict[str, Any],
    policy: dict[str, Any],
    review: dict[str, Any],
    draft: dict[str, Any],
) -> str:
    return await pipeline.finalize_stage(case_id, prescreen_result, policy, review, draft)


@activity.defn
async def apply_human_decision(case_id: str, decision: dict[str, Any]) -> str:
    return await pipeline.apply_decision_stage(case_id, decision)


@activity.defn
async def send_simulated(case_id: str) -> bool:
    return await pipeline.send_stage(case_id)


@activity.defn
async def mark_failed(case_id: str, reason: str, status: str = "failed") -> None:
    await pipeline.fail_stage(case_id, reason, status)


ALL_ACTIVITIES = [
    prescreen_case,
    run_orchestrator,
    run_reservation_context,
    run_policy,
    run_response,
    run_review,
    finalize_decision,
    apply_human_decision,
    send_simulated,
    mark_failed,
]
