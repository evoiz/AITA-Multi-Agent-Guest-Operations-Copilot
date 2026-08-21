"""Persistence and idempotency at the repository layer, on in-memory SQLite.

The models use portable column types precisely so this suite can run anywhere.
"""

from src.enums.case_status import CaseStatus
from src.services.dedup import compute_dedup_key
from src.stores.database.repositories import (
    CaseRepository,
    CatalogRepository,
    TraceRepository,
)


def test_dedup_key_ignores_whitespace_and_case():
    a = compute_dedup_key("res-1", "What is the WIFI password?")
    b = compute_dedup_key("res-1", "  what is   the wifi password?  ")
    assert a == b


def test_dedup_key_separates_reservations_and_client_keys():
    base = compute_dedup_key("res-1", "hello")
    assert compute_dedup_key("res-2", "hello") != base
    assert compute_dedup_key("res-1", "hello", "k1") != base
    assert compute_dedup_key("res-1", "hello", "k1") != compute_dedup_key(
        "res-1", "hello", "k2"
    )


def test_create_or_get_returns_the_same_case_for_a_duplicate(db):
    cases = CaseRepository(db)
    key = compute_dedup_key("res-0001", "hi")

    first, created_first = cases.create_or_get("res-0001", "app", "hi", key)
    second, created_second = cases.create_or_get("res-0001", "app", "hi", key)

    assert (created_first, created_second) == (True, False)
    assert first.id == second.id


def test_outbound_can_only_be_recorded_once(db):
    """The simulated send is idempotent at the data layer: a second attempt
    reports False instead of duplicating the message."""
    cases = CaseRepository(db)
    case, _ = cases.create_or_get(
        "res-0001", "app", "hi", compute_dedup_key("res-0001", "hi")
    )

    assert cases.record_outbound(case.id, "first") is True
    assert cases.record_outbound(case.id, "second") is False

    detail = cases.get_detail(case.id)
    assert detail["outbound"]["body"] == "first"


def test_detail_joins_reservation_and_property(db):
    cases = CaseRepository(db)
    case, _ = cases.create_or_get(
        "res-0002", "email", "hello", compute_dedup_key("res-0002", "hello")
    )

    detail = cases.get_detail(case.id)

    assert detail["guest_name"] == "Omar Farouk"
    assert detail["property"]["name"] == "Seaside Villa Alba"
    assert detail["status"] == CaseStatus.RECEIVED.value


def test_missing_case_reads_return_none(db):
    cases = CaseRepository(db)
    assert cases.get("nope") is None
    assert cases.get_detail("nope") is None


def test_escalation_and_decision_flow(db):
    cases = CaseRepository(db)
    case, _ = cases.create_or_get(
        "res-0001", "app", "early?", compute_dedup_key("res-0001", "early?")
    )
    escalation = cases.add_escalation(case.id, "needs manager", "normal")
    cases.add_decision(escalation, "edit", "edited text", "reviewer")

    detail = cases.get_detail(case.id)
    assert detail["escalation"]["status"] == "approved"
    assert detail["escalation"]["decisions"][0]["edited_response"] == "edited text"


def test_trace_orders_runs_and_nests_events(db):
    cases, trace = CaseRepository(db), TraceRepository(db)
    case, _ = cases.create_or_get(
        "res-0001", "app", "hi", compute_dedup_key("res-0001", "hi")
    )

    first = trace.start_run(case.id, "orchestrator", "fake", {"a": 1})
    trace.add_event(first.id, case.id, "llm_call", {"x": 1})
    trace.finish_run(first.id, "succeeded", output={"intent": "wifi"})
    second = trace.start_run(case.id, "policy", "fake", None)
    trace.finish_run(second.id, "failed", error="boom")

    rows = trace.trace(case.id)
    assert [r["agent_name"] for r in rows] == ["orchestrator", "policy"]
    assert [r["sequence"] for r in rows] == [1, 2]
    assert rows[0]["events"][0]["event_type"] == "llm_call"
    assert rows[1]["error"] == "boom"


def test_policies_can_be_filtered_by_topic(db):
    catalog = CatalogRepository(db)

    wifi = catalog.get_policies("prop-0001", ["wifi"])
    none_at_lodge = catalog.get_policies("prop-0002", ["wifi"])
    everything = catalog.get_policies("prop-0001")

    assert [p["id"] for p in wifi] == ["pol-0001"]
    assert none_at_lodge == []
    assert len(everything) == 6


def test_reservation_bundle_shape(db):
    bundle = CatalogRepository(db).get_reservation_bundle("res-0003")

    assert bundle["guest"]["name"] == "Maya Chen"
    assert bundle["property"]["id"] == "prop-0002"
    assert bundle["reservation"]["status"] == "checked_in"
    assert CatalogRepository(db).get_reservation_bundle("nope") is None
