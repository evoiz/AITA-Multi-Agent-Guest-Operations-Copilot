"""The agent tools: what the model can and cannot reach.

The tools are the grounding boundary. Two properties matter here and are
easy to lose in a refactor: a tool never widens what it was asked for, and
the model never chooses which property it reads.
"""

import pytest

from src.agents.tools import available_topics, make_policy_tools, make_reservation_tools
from src.stores.database.repositories import CaseRepository, TraceRepository
from src.stores.database.session import session_scope


@pytest.fixture
def run_for(make_case):
    """Create a case and an agent-run row, and hand back the tool callables
    bound to them — the same closure the agents get."""

    def _make(reservation_id: str, body: str = "hello"):
        case_id = make_case(reservation_id, body)
        with session_scope() as session:
            run = TraceRepository(session).start_run(case_id, "policy", "fake", None)
            run_id = run.id
        return case_id, run_id

    return _make


def _policy_tool(case_id: str, run_id: str):
    return make_policy_tools(case_id, run_id)[0]


# ------------------------------------------------- never widen the request


def test_an_unknown_topic_returns_no_policies(run_for, sqlite_db):
    """The regression that matters: an unrecognised topic used to fall back to
    "every policy this property has", because an empty filter list was passed
    through as None. That turned a narrow question into a broad answer and
    could ground a reply on rules nobody asked about."""
    case_id, run_id = _ = run_for("res-0001")
    tool = _policy_tool(*_)

    result = tool(topics=["nonexistent_topic"])

    assert result["policies"] == []
    assert result["topics_without_policy"] == ["nonexistent_topic"]


def test_a_mixed_request_returns_only_what_was_asked_for(run_for):
    tool = _policy_tool(*run_for("res-0001"))

    result = tool(topics=["wifi", "nonexistent_topic"])

    assert [p["topic"] for p in result["policies"]] == ["wifi"]
    assert result["topics_without_policy"] == ["nonexistent_topic"]


def test_an_empty_request_returns_nothing(run_for):
    tool = _policy_tool(*run_for("res-0001"))

    assert tool(topics=[])["policies"] == []


def test_duplicate_topics_are_asked_once(run_for):
    tool = _policy_tool(*run_for("res-0001"))

    result = tool(topics=["wifi", "wifi"])

    assert len(result["policies"]) == 1


def test_a_missing_topic_is_reported_as_missing_not_guessed(run_for):
    """prop-0002 has no wifi policy. The tool must say so rather than return
    something adjacent."""
    tool = _policy_tool(*run_for("res-0003"))

    result = tool(topics=["wifi"])

    assert result["policies"] == []
    assert result["topics_without_policy"] == ["wifi"]


# ------------------------------------------- the model does not pick the row


def test_the_property_comes_from_the_case_not_the_model(run_for, sqlite_db):
    """res-0003 is at prop-0002, which has no wifi policy. Even though the
    seeded wifi policy exists on prop-0001, this case cannot reach it — the
    tool resolves the property from the case row."""
    tool = _policy_tool(*run_for("res-0003"))

    assert tool(topics=["check_in"])[  # prop-0002's own check-in policy
        "policies"
    ][0]["id"] == "pol-0007"


def test_the_reservation_tool_takes_no_arguments(run_for):
    """Nothing for the model to guess wrong."""
    import inspect

    tool = make_reservation_tools(*run_for("res-0001"))[0]

    assert list(inspect.signature(tool).parameters) == []
    assert tool()["guest"]["name"] == "Lina Haddad"


def test_a_case_whose_reservation_vanished_reports_not_found(run_for, sqlite_db):
    case_id, run_id = run_for("res-0001")
    with session_scope() as session:
        CaseRepository(session).update(case_id, reservation_id="gone")

    assert make_reservation_tools(case_id, run_id)[0]() == {"found": False}
    assert _policy_tool(case_id, run_id)(topics=["wifi"])["policies"] == []


# ----------------------------------------------- tool calls land in the trace


def test_every_call_and_result_is_recorded(run_for, sqlite_db):
    case_id, run_id = _ = run_for("res-0001")

    _policy_tool(*_)(topics=["wifi"])

    with session_scope() as session:
        events = [
            e
            for run in TraceRepository(session).trace(case_id)
            for e in run["events"]
        ]
    assert [e["event_type"] for e in events] == ["tool_call", "tool_result"]
    assert events[0]["payload"]["args"]["topics"] == ["wifi"]


# ------------------------------------------------ the vocabulary is data


def test_available_topics_are_the_property_s_own(sqlite_db):
    assert available_topics("res-0001") == [
        "check_in", "check_out", "early_check_in", "emergency", "pets", "wifi",
    ]
    # A different property, a different vocabulary — including no wifi.
    assert available_topics("res-0003") == ["check_in", "emergency"]


def test_a_missing_reservation_has_no_topics(sqlite_db):
    assert available_topics("res-nope") == []


def test_adding_a_policy_extends_the_vocabulary(sqlite_db, db):
    """This is what makes a new topic a data change rather than a deploy."""
    from src.stores.database.repositories import CatalogRepository

    before = available_topics("res-0001")
    CatalogRepository(db).create_policy(
        {
            "property_id": "prop-0001",
            "topic": "luggage_storage",
            "title": "Luggage storage",
            "content": "Bags can be left in the hallway cupboard after check-out.",
        }
    )
    db.commit()

    after = available_topics("res-0001")

    assert "luggage_storage" not in before
    assert "luggage_storage" in after
