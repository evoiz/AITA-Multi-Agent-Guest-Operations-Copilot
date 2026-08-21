"""Failure paths: a malformed agent response and a model timeout.

Both are injected at the model seam (FAKE_FAILURE), so the failure travels
the real code path: ADK → runner validation → pipeline → case status.
"""

import pytest

from src.core.exceptions import AgentOutputInvalidError, ModelTransientError
from src.enums.case_status import CaseStatus
from src.services import pipeline
from src.stores.database.repositories import CaseRepository, TraceRepository

pytestmark = pytest.mark.eval


async def test_malformed_agent_output_fails_the_case_and_is_recorded(
    make_case, sqlite_db, monkeypatch
):
    """The review agent answers non-JSON. Nothing downstream may consume it:
    the run is marked failed, both attempts are recorded as validation_error
    events, the case is failed, and no response is ever sent."""
    monkeypatch.setenv("FAKE_FAILURE", "malformed")
    case_id = make_case("res-0001", "What is the wifi password?")

    status = await pipeline.run_case(case_id)

    assert status == CaseStatus.FAILED.value
    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
        trace = TraceRepository(session).trace(case_id)

    review_run = next(r for r in trace if r["agent_name"] == "review")
    assert review_run["status"] == "failed"
    assert "invalid output" in review_run["error"]
    # One repair attempt is made before the contract is declared broken, and
    # both attempts are visible in the trace.
    assert [e["event_type"] for e in review_run["events"]] == [
        "llm_call",
        "validation_error",
        "llm_call",
        "validation_error",
    ]
    assert [e["payload"]["attempt"] for e in review_run["events"] if "attempt" in e["payload"]] == [1, 2]
    assert review_run["events"][2]["payload"]["repair"] is True
    # Earlier stages still succeeded — a failure is isolated, not retroactive.
    assert next(r for r in trace if r["agent_name"] == "policy")["status"] == "succeeded"
    assert detail["outbound"] is None


async def test_malformed_output_raises_the_non_retryable_error_from_the_stage(
    make_case, monkeypatch
):
    """`run_case` swallows failures to mark the case; the stage itself raises
    AgentOutputInvalidError, which the workflow registers as non-retryable."""
    monkeypatch.setenv("FAKE_FAILURE", "malformed")
    case_id = make_case("res-0001", "What is the wifi password?")

    with pytest.raises(AgentOutputInvalidError):
        await pipeline.review_stage(case_id, {"reply_text": "hi"}, {})


async def test_model_timeout_fails_the_case_without_a_partial_send(
    make_case, sqlite_db, monkeypatch
):
    monkeypatch.setenv("FAKE_FAILURE", "timeout")
    case_id = make_case("res-0001", "What is the wifi password?")

    status = await pipeline.run_case(case_id)

    assert status == CaseStatus.FAILED.value
    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
        trace = TraceRepository(session).trace(case_id)
    assert detail["proposed_response"] is None
    assert detail["outbound"] is None
    failed = [r for r in trace if r["status"] == "failed"]
    assert failed and "timeout" in failed[0]["error"].lower()


async def test_timeout_is_classified_transient_so_temporal_retries_it(
    make_case, monkeypatch
):
    """A provider timeout must NOT be reported as a broken output contract:
    it is classified as transient, and — unlike AgentOutputInvalidError — it
    is absent from the workflow's non-retryable list, so Temporal retries."""
    from src.temporal.workflows import AGENT_RETRY

    monkeypatch.setenv("FAKE_FAILURE", "timeout")
    case_id = make_case("res-0001", "hello")

    with pytest.raises(ModelTransientError):
        await pipeline.orchestrator_stage(case_id)

    assert "AgentOutputInvalidError" in AGENT_RETRY.non_retryable_error_types
    assert "ModelTransientError" not in AGENT_RETRY.non_retryable_error_types


async def test_a_deleted_case_does_not_crash_the_pipeline(sqlite_db):
    status = await pipeline.run_case("no-such-case")
    assert status == CaseStatus.FAILED.value
