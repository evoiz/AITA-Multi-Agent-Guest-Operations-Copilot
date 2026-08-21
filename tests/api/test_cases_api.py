"""API integration tests: real routes, controllers and repositories over the
seeded SQLite database, with a fake Temporal client.

The point of the fake client is the idempotency assertions: it records every
start_workflow and signal, so "two identical POSTs start exactly one
workflow" is checked, not assumed.
"""

from src.enums.case_status import CaseStatus
from src.services import pipeline
from src.stores.database.repositories import CaseRepository
from tests.conftest import SEEDED_OPERATOR

WIFI = {"reservation_id": "res-0001", "message": "What is the wifi password?"}


def test_ingest_creates_a_case_and_starts_one_workflow(api_client, fake_temporal):
    response = api_client.post("/api/cases", json=WIFI)

    assert response.status_code == 201
    body = response.json()
    assert body["deduplicated"] is False
    assert body["workflow_id"] == f"guest-case-{body['case_id']}"
    assert len(fake_temporal.started) == 1
    assert fake_temporal.started[0]["task_queue"] == "guest-ops"


def test_duplicate_ingest_is_idempotent(api_client, fake_temporal):
    """Same reservation and message twice: one case, one workflow, 200 the
    second time so a retrying client can tell nothing new happened."""
    first = api_client.post("/api/cases", json=WIFI)
    second = api_client.post("/api/cases", json=WIFI)

    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["case_id"] == second.json()["case_id"]
    assert second.json()["deduplicated"] is True
    assert len(fake_temporal.started) == 1


def test_whitespace_and_case_differences_still_deduplicate(api_client):
    first = api_client.post("/api/cases", json=WIFI)
    second = api_client.post(
        "/api/cases",
        json={**WIFI, "message": "  WHAT IS   the WiFi   password?  "},
    )
    assert first.json()["case_id"] == second.json()["case_id"]


def test_a_client_dedup_key_separates_deliberate_resends(api_client, fake_temporal):
    """Two genuinely different guest messages that happen to share text are
    separated by the caller's key."""
    first = api_client.post("/api/cases", json={**WIFI, "client_dedup_key": "msg-1"})
    second = api_client.post("/api/cases", json={**WIFI, "client_dedup_key": "msg-2"})

    assert first.json()["case_id"] != second.json()["case_id"]
    assert len(fake_temporal.started) == 2


def test_a_settled_case_is_not_restarted_by_a_re_delivered_message(
    api_client, sqlite_db, fake_temporal
):
    """At-least-once delivery must not rewind a case a human already settled:
    the answer was sent, so the duplicate returns the case untouched."""
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    with sqlite_db() as session:
        cases = CaseRepository(session)
        cases.update(case_id, status=CaseStatus.SENT_SIMULATED.value)
        cases.record_outbound(case_id, "already answered")
        session.commit()

    response = api_client.post("/api/cases", json=WIFI)

    assert response.status_code == 200
    assert response.json()["deduplicated"] is True
    assert response.json()["status"] == CaseStatus.SENT_SIMULATED.value
    # Only the original ingest ever started a workflow.
    assert len(fake_temporal.started) == 1
    detail = api_client.get(f"/api/cases/{case_id}").json()
    assert detail["status"] == CaseStatus.SENT_SIMULATED.value
    assert detail["outbound"]["body"] == "already answered"


def test_a_duplicate_of_a_case_still_in_flight_reattaches(api_client, fake_temporal):
    """Not-yet-settled cases keep the USE_EXISTING behaviour, so a lost first
    request cannot leave a case that never gets processed."""
    api_client.post("/api/cases", json=WIFI)

    second = api_client.post("/api/cases", json=WIFI)

    assert second.json()["deduplicated"] is True
    # start_workflow was called again, but the fake mirrors USE_EXISTING and
    # counts one start for the workflow id.
    assert len(fake_temporal.started) == 1


def test_unknown_reservation_is_rejected_before_any_workflow(api_client, fake_temporal):
    response = api_client.post(
        "/api/cases", json={"reservation_id": "nope", "message": "hello"}
    )

    assert response.status_code == 404
    assert response.json()["signal"] == "RESERVATION_NOT_FOUND"
    assert fake_temporal.started == []


def test_message_validation_rejects_empty_body(api_client):
    response = api_client.post(
        "/api/cases", json={"reservation_id": "res-0001", "message": ""}
    )
    assert response.status_code == 422


def test_list_and_filter_cases(api_client, sqlite_db):
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    with sqlite_db() as session:
        CaseRepository(session).update(
            case_id, status=CaseStatus.AWAITING_APPROVAL.value
        )
        session.commit()

    everything = api_client.get("/api/cases").json()
    filtered = api_client.get("/api/cases", params={"status": "awaiting_approval"}).json()
    empty = api_client.get("/api/cases", params={"status": "failed"}).json()

    assert [c["id"] for c in everything] == [case_id]
    assert [c["id"] for c in filtered] == [case_id]
    assert empty == []


def test_case_detail_carries_reservation_context(api_client):
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]

    detail = api_client.get(f"/api/cases/{case_id}").json()

    assert detail["reservation"]["guest_name"] == "Lina Haddad"
    assert detail["property"]["name"] == "Seaside Villa Alba"
    assert detail["outbound"] is None


def test_missing_case_returns_404(api_client):
    assert api_client.get("/api/cases/nope").status_code == 404
    assert api_client.get("/api/cases/nope/trace").status_code == 404
    assert (
        api_client.post("/api/cases/nope/decision", json={"action": "approve"}).status_code
        == 404
    )


async def test_trace_reports_every_agent_run_and_tool_call(api_client, sqlite_db):
    """The trace endpoint is the auditable record: one row per agent run, with
    the tool calls that grounded it."""
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    await pipeline.run_case(case_id)

    trace = api_client.get(f"/api/cases/{case_id}/trace").json()

    assert [run["agent_name"] for run in trace] == [
        "prescreen",
        "orchestrator",
        "reservation_context",
        "policy",
        "response",
        "review",
    ]
    assert all(run["status"] == "succeeded" for run in trace)
    tool_events = [
        event
        for run in trace
        for event in run["events"]
        if event["event_type"] == "tool_call"
    ]
    assert {e["payload"]["tool"] for e in tool_events} == {
        "get_reservation_context",
        "get_property_policies",
    }


async def test_decision_signals_the_workflow_once_the_case_is_reviewable(
    api_client, sqlite_db, fake_temporal
):
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    await pipeline.run_case(case_id)

    response = api_client.post(
        f"/api/cases/{case_id}/decision",
        json={"action": "approve"},
        headers={"X-User-Email": SEEDED_OPERATOR},
    )

    assert response.status_code == 200
    assert response.json()["accepted"] is True
    assert [s[0] for s in fake_temporal.signals] == [f"guest-case-{case_id}"]
    # The signal carries the resolved identity, not a client-supplied name.
    signalled = fake_temporal.signals[0][2]
    assert signalled.decided_by == SEEDED_OPERATOR
    assert signalled.decided_by_user_id


def test_decision_on_a_case_still_processing_is_rejected(api_client, fake_temporal):
    """The API validates the transition instead of firing a signal the
    workflow is not waiting for."""
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]

    response = api_client.post(
        f"/api/cases/{case_id}/decision", json={"action": "approve"}
    )

    assert response.status_code == 409
    assert response.json()["signal"] == "INVALID_CASE_STATE"
    assert fake_temporal.signals == []


async def test_edit_without_text_is_rejected(api_client, sqlite_db):
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    await pipeline.run_case(case_id)

    response = api_client.post(
        f"/api/cases/{case_id}/decision", json={"action": "edit", "edited_response": "  "}
    )

    assert response.status_code == 409


def test_reservations_endpoint_lists_seeded_options(api_client):
    options = api_client.get("/api/reservations").json()
    assert {o["id"] for o in options} == {"res-0001", "res-0002", "res-0003"}
