"""Workflow-level tests with mocked activities.

The activities are replaced with stubs so these tests exercise the workflow's
own logic — the safety short-circuit, the signal wait, the approval timeout,
and failure handling — deterministically and without a database. Time
skipping lets the 24-hour approval timeout be tested in milliseconds.

Marked `temporal` because the time-skipping test server downloads a binary on
first use; excluded from the default `make check`, run with `make check-all`.
"""

from datetime import timedelta

import pytest
from temporalio import activity
from temporalio.client import Client, WorkflowFailureError
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from src.temporal import activities as real
from src.temporal.shared import CaseInput, HumanDecision
from src.temporal.workflows import GuestMessageWorkflow

pytestmark = pytest.mark.temporal

TASK_QUEUE = "test-guest-ops"

CALLS: list[str] = []


def _stub(name: str, result):
    @activity.defn(name=name)
    async def _run(*args, **kwargs):
        CALLS.append(name)
        return result

    return _run


def build_activities(
    *, risk: str = "normal", fail: str | None = None, decision: str = "approved"
):
    """Stubs mirroring the real activity signatures, one per stage."""
    CALLS.clear()

    def maybe_fail(name: str, result):
        if fail == name:

            @activity.defn(name=name)
            async def _boom(*args, **kwargs):
                CALLS.append(name)
                raise RuntimeError(f"{name} exploded")

            return _boom
        return _stub(name, result)

    return [
        maybe_fail("prescreen_case", {"risk": risk, "flags": [], "payment_flag": False}),
        maybe_fail("run_orchestrator", {"intent": "wifi", "policy_topics": ["wifi"]}),
        maybe_fail("run_reservation_context", {"reservation_found": True}),
        maybe_fail("run_policy", {"confirmed": [], "missing": [], "requires_manager_approval": False}),
        maybe_fail("run_response", {"reply_text": "hello"}),
        maybe_fail("run_review", {"recommendation": "approve"}),
        maybe_fail("finalize_decision", "awaiting_approval"),
        maybe_fail("apply_human_decision", decision),
        maybe_fail("send_simulated", True),
        maybe_fail("mark_failed", None),
    ]


@pytest.fixture
async def env():
    async with await WorkflowEnvironment.start_time_skipping(
        data_converter=pydantic_data_converter
    ) as environment:
        yield environment


async def test_approved_case_runs_every_stage_then_sends(env):
    acts = build_activities()
    async with Worker(
        env.client, task_queue=TASK_QUEUE, workflows=[GuestMessageWorkflow], activities=acts
    ):
        handle = await env.client.start_workflow(
            GuestMessageWorkflow.run,
            CaseInput(case_id="case-approve"),
            id="wf-approve",
            task_queue=TASK_QUEUE,
        )
        await handle.signal(
            GuestMessageWorkflow.human_decision, HumanDecision(action="approve")
        )
        result = await handle.result()

    assert result == "sent_simulated"
    assert CALLS == [
        "prescreen_case",
        "run_orchestrator",
        "run_reservation_context",
        "run_policy",
        "run_response",
        "run_review",
        "finalize_decision",
        "apply_human_decision",
        "send_simulated",
    ]


async def test_critical_prescreen_skips_the_agent_pipeline(env):
    """The safety short-circuit: no orchestrator, no response drafting — the
    workflow goes straight to waiting for a human."""
    acts = build_activities(risk="critical")
    async with Worker(
        env.client, task_queue=TASK_QUEUE, workflows=[GuestMessageWorkflow], activities=acts
    ):
        handle = await env.client.start_workflow(
            GuestMessageWorkflow.run,
            CaseInput(case_id="case-critical"),
            id="wf-critical",
            task_queue=TASK_QUEUE,
        )
        await handle.signal(
            GuestMessageWorkflow.human_decision, HumanDecision(action="approve")
        )
        result = await handle.result()

    assert result == "sent_simulated"
    assert "run_orchestrator" not in CALLS
    assert "run_response" not in CALLS
    assert CALLS[0] == "prescreen_case"


async def test_rejection_does_not_send(env):
    acts = build_activities(decision="rejected")
    async with Worker(
        env.client, task_queue=TASK_QUEUE, workflows=[GuestMessageWorkflow], activities=acts
    ):
        handle = await env.client.start_workflow(
            GuestMessageWorkflow.run,
            CaseInput(case_id="case-reject"),
            id="wf-reject",
            task_queue=TASK_QUEUE,
        )
        await handle.signal(
            GuestMessageWorkflow.human_decision, HumanDecision(action="reject")
        )
        result = await handle.result()

    assert result == "rejected"
    assert "send_simulated" not in CALLS


async def test_no_decision_times_out_and_records_it(env):
    """Time skipping: the 24h approval wait elapses without a signal."""
    acts = build_activities()
    async with Worker(
        env.client, task_queue=TASK_QUEUE, workflows=[GuestMessageWorkflow], activities=acts
    ):
        handle = await env.client.start_workflow(
            GuestMessageWorkflow.run,
            CaseInput(case_id="case-timeout", approval_timeout_hours=24),
            id="wf-timeout",
            task_queue=TASK_QUEUE,
        )
        result = await handle.result()

    assert result == "timed_out"
    assert CALLS[-1] == "mark_failed"
    assert "send_simulated" not in CALLS


async def test_a_failing_stage_marks_the_case_failed(env):
    acts = build_activities(fail="run_policy")
    async with Worker(
        env.client, task_queue=TASK_QUEUE, workflows=[GuestMessageWorkflow], activities=acts
    ):
        handle = await env.client.start_workflow(
            GuestMessageWorkflow.run,
            CaseInput(case_id="case-fail"),
            id="wf-fail",
            task_queue=TASK_QUEUE,
        )
        result = await handle.result()

    assert result == "failed"
    assert CALLS.count("run_policy") == 3, "retry policy should give three attempts"
    assert CALLS[-1] == "mark_failed"
    assert "run_response" not in CALLS
