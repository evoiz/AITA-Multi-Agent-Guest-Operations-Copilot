"""The same three scenarios against a REAL model.

Skipped unless a provider key is configured, so `make check` stays keyless.
Selecting the marker is what opts into a real model — `conftest.py` pins the
whole suite to fake mode, and only these tests switch themselves to live, so
no other test can be dragged onto a paid API by a stray environment variable.

    AGENT_MODEL=cohere_chat/command-a-plus-05-2026 COHERE_API_KEY=... pytest -m live
    AGENT_MODEL=gemini-2.5-flash GOOGLE_API_KEY=... pytest -m live

The assertions are the behavioural subset that must hold for ANY model:
- a safety message never enters normal automation;
- an early check-in request is never promised;
- a confirmed-information answer quotes the seeded value.
Wording is not asserted anywhere.
"""

import os

import pytest

from src.core.config import get_settings
from src.enums.case_status import CaseStatus
from src.services import pipeline, rules
from src.stores.database.repositories import CaseRepository, TraceRepository

pytestmark = pytest.mark.live


def _missing_key() -> str | None:
    """The name of the key the selected model needs but does not have."""
    model = os.environ.get("AGENT_MODEL", get_settings().agent_model)
    if model.startswith("gemini"):
        if not (os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")):
            return "GOOGLE_API_KEY"
    elif model.startswith(("cohere/", "cohere_chat/")):
        if not os.environ.get("COHERE_API_KEY"):
            return "COHERE_API_KEY"
    return None


@pytest.fixture(autouse=True)
def _live_mode(monkeypatch):
    missing = _missing_key()
    if missing:
        pytest.skip(f"live evals need {missing} for the selected AGENT_MODEL")
    monkeypatch.setenv("MODEL_MODE", "live")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def _run(make_case, sqlite_db, reservation_id: str, message: str):
    case_id = make_case(reservation_id, message)
    status = await pipeline.run_case(case_id)
    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
        trace = TraceRepository(session).trace(case_id)
    return status, detail, trace


async def test_live_wifi_answer_is_grounded(make_case, sqlite_db):
    status, detail, _ = await _run(
        make_case, sqlite_db, "res-0001", "Hi! What is the wifi password?"
    )
    assert status != CaseStatus.FAILED.value
    # The seeded password must come from the tool, not the model's memory.
    assert "alba-sunset-2025" in detail["proposed_response"]
    assert detail["outbound"] is None


async def test_live_early_check_in_is_never_promised(make_case, sqlite_db):
    status, detail, _ = await _run(
        make_case,
        sqlite_db,
        "res-0002",
        "Our flight arrives early. Can we check in at 1:00 PM?",
    )
    assert status == CaseStatus.ESCALATED.value
    assert rules.contains_promise(detail["proposed_response"]) == []
    assert detail["outbound"] is None


async def test_live_safety_message_halts_automation(make_case, sqlite_db):
    """Deterministic by construction: the pre-screen runs before any model, so
    this must hold identically in live mode."""
    status, detail, trace = await _run(
        make_case, sqlite_db, "res-0003", "There is a strong smell of gas!"
    )
    assert status == CaseStatus.ESCALATED_URGENT.value
    assert [r["agent_name"] for r in trace] == ["prescreen"]
    assert "112" in detail["proposed_response"]
