"""The durable guest-message workflow.

Design notes:
- One activity per pipeline stage: per-stage timeouts and retries, a readable
  history in the Temporal UI, and intermediate results persisted by the stage
  itself before the next one starts.
- `AgentOutputInvalidError` is non-retryable: a model that failed the output
  contract already got Temporal's attempts; re-running the whole workflow
  won't fix a broken contract, a human should look instead.
- Idempotency: the workflow id is derived from the case id and the API starts
  it with USE_EXISTING, so duplicate ingests attach to the running workflow.
- A human decision arrives as a signal; without one, the workflow times out
  the approval wait and records the case as timed_out.

This module stays importable inside the workflow sandbox: no SQLAlchemy, no
ADK — those live behind the activities.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from temporalio import workflow
from temporalio.common import RetryPolicy
from temporalio.exceptions import ActivityError

with workflow.unsafe.imports_passed_through():
    from src.enums.case_status import CaseStatus
    from src.temporal import activities
    from src.temporal.shared import CaseInput, HumanDecision

AGENT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(seconds=30),
    maximum_attempts=3,
    non_retryable_error_types=["AgentOutputInvalidError"],
)

DB_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    maximum_attempts=5,
)

AGENT_TIMEOUT = timedelta(seconds=120)
"""Comfortably above the per-call model timeout (`agent_timeout_seconds`), so
a slow provider trips its own timeout and retries cleanly instead of having
the activity killed mid-call. A tool-using agent makes two model calls."""

DB_TIMEOUT = timedelta(seconds=15)


@workflow.defn
class GuestMessageWorkflow:
    def __init__(self) -> None:
        self._decision: HumanDecision | None = None

    @workflow.signal
    def human_decision(self, decision: HumanDecision) -> None:
        # Last signal wins if several arrive; the first one observed by
        # wait_condition resolves the wait.
        self._decision = decision

    @workflow.query
    def status(self) -> str:
        return "waiting_for_human" if self._decision is None else "decided"

    @workflow.run
    async def run(self, case: CaseInput) -> str:
        case_id = case.case_id

        def agent_act(fn: Any, *args: Any) -> Any:
            return workflow.execute_activity(
                fn,
                args=[case_id, *args],
                start_to_close_timeout=AGENT_TIMEOUT,
                retry_policy=AGENT_RETRY,
            )

        def db_act(fn: Any, *args: Any) -> Any:
            return workflow.execute_activity(
                fn,
                args=[case_id, *args],
                start_to_close_timeout=DB_TIMEOUT,
                retry_policy=DB_RETRY,
            )

        try:
            prescreen = await agent_act(activities.prescreen_case)
            if prescreen["risk"] == "critical":
                # Safety path: prescreen already wrote the safe response and
                # the urgent escalation. Normal automation must not continue —
                # the workflow goes straight to waiting for a human.
                pass
            else:
                plan = await agent_act(activities.run_orchestrator)
                context = await agent_act(activities.run_reservation_context)
                policy = await agent_act(activities.run_policy, plan)
                draft = await agent_act(activities.run_response, context, policy)
                review = await agent_act(activities.run_review, draft, policy)
                await db_act(
                    activities.finalize_decision, prescreen, policy, review, draft
                )
        except ActivityError as error:
            cause = error.cause
            reason = getattr(cause, "message", None) or str(cause or error)
            await db_act(activities.mark_failed, reason)
            return "failed"

        # ------------------------------------------------------ human loop
        approval_timeout = timedelta(hours=case.approval_timeout_hours)
        try:
            await workflow.wait_condition(
                lambda: self._decision is not None, timeout=approval_timeout
            )
        except asyncio.TimeoutError:
            await db_act(
                activities.mark_failed,
                "no human decision in time",
                CaseStatus.TIMED_OUT.value,
            )
            return CaseStatus.TIMED_OUT.value

        decision = self._decision
        assert decision is not None
        outcome = await db_act(
            activities.apply_human_decision, decision.model_dump()
        )
        if outcome == "approved":
            await db_act(activities.send_simulated)
            return "sent_simulated"
        return "rejected"
