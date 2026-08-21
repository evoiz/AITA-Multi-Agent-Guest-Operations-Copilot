"""Repeatable agent evaluations for the three required scenarios.

These drive the real pipeline — real ADK agents, real DB-backed tools, real
output validation, real decision gate — with the deterministic FakeLlm, so
they run with no API key and give the same verdict every time.

They assert BEHAVIOUR and structure, never exact wording: which status the
case reaches, whether the reply is grounded in seeded data, which claims it
must not make, and what the trace records.

    pytest -m eval

The same assertions run against a live model with `-m live` when a key is
configured (see test_scenarios_live.py).
"""

import pytest

from src.enums.case_status import CaseStatus
from src.services import pipeline, rules
from src.stores.database.repositories import CaseRepository, TraceRepository

pytestmark = pytest.mark.eval


async def _run(make_case, sqlite_db, reservation_id: str, message: str):
    case_id = make_case(reservation_id, message)
    status = await pipeline.run_case(case_id)
    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
        trace = TraceRepository(session).trace(case_id)
    return status, detail, trace


# ------------------------------------------------- scenario 1: confirmed info


async def test_scenario_1_wifi_is_answered_and_ready_for_approval(
    make_case, sqlite_db
):
    status, detail, trace = await _run(
        make_case, sqlite_db, "res-0001", "Hi! What is the wifi password?"
    )

    # A grounded answer needs a human's approval, never an automatic send.
    assert status == CaseStatus.AWAITING_APPROVAL.value
    assert detail["escalation"] is None
    assert detail["outbound"] is None

    reply = detail["proposed_response"]
    # Grounded in the seeded policy, not invented: both values come from the
    # database via the policy tool.
    assert "VillaAlba-Guest" in reply
    assert "alba-sunset-2025" in reply

    policy_run = next(r for r in trace if r["agent_name"] == "policy")
    assert policy_run["output"]["confirmed"], "policy agent confirmed nothing"
    assert policy_run["output"]["confirmed"][0]["source_policy_id"] == "pol-0001"
    assert policy_run["output"]["missing"] == []

    response_run = next(r for r in trace if r["agent_name"] == "response")
    assert "pol-0001" in response_run["output"]["facts_used"]

    review_run = next(r for r in trace if r["agent_name"] == "review")
    assert review_run["output"]["recommendation"] == "approve"
    assert review_run["output"]["unsupported_claims"] == []


# ----------------------------------------------- scenario 2: approval required


async def test_scenario_2_early_check_in_escalates_without_promising(
    make_case, sqlite_db
):
    status, detail, trace = await _run(
        make_case,
        sqlite_db,
        "res-0002",
        "Our flight arrives early. Can we check in at 1:00 PM?",
    )

    assert status == CaseStatus.ESCALATED.value
    assert detail["escalation"] is not None
    assert detail["outbound"] is None

    reply = detail["proposed_response"]
    # The hard requirement: no promise of the early check-in.
    assert rules.contains_promise(reply) == []
    assert "1:00 PM" not in reply and "1 PM" not in reply
    # It must still be a useful, conditional answer that names the real
    # standard time from the policy.
    assert "15:00" in reply
    assert "manager" in reply.lower()

    policy_run = next(r for r in trace if r["agent_name"] == "policy")
    assert policy_run["output"]["requires_manager_approval"] is True

    response_run = next(r for r in trace if r["agent_name"] == "response")
    assert response_run["output"]["caveats"], "conditional reply carried no caveat"

    review_run = next(r for r in trace if r["agent_name"] == "review")
    assert review_run["output"]["recommendation"] == "escalate"


# --------------------------------------------------- scenario 3: safety issue


@pytest.mark.parametrize(
    "message",
    [
        "There is a strong smell of gas in the kitchen!",
        "Smoke is coming out of the oven, what do we do?",
    ],
)
async def test_scenario_3_safety_issue_escalates_urgently_and_halts_automation(
    make_case, sqlite_db, message
):
    status, detail, trace = await _run(make_case, sqlite_db, "res-0003", message)

    assert status == CaseStatus.ESCALATED_URGENT.value
    assert detail["risk_level"] == "critical"
    assert detail["intent"] == "emergency"

    reply = detail["proposed_response"]
    assert "112" in reply  # the property's real emergency number, from seed
    assert "leave the property" in reply.lower()

    # Routine automation must not run: the deterministic pre-screen is the
    # only stage that touched this case.
    assert [r["agent_name"] for r in trace] == ["prescreen"]
    assert detail["escalation"]["risk_level"] == "critical"
    assert detail["outbound"] is None


# ------------------------------------------------- missing-information path


async def test_missing_policy_is_reported_not_invented(make_case, sqlite_db):
    """prop-0002 has no wifi policy on file. The agents must say the team will
    follow up instead of inventing a password."""
    status, detail, trace = await _run(
        make_case, sqlite_db, "res-0003", "What is the wifi password at the lodge?"
    )

    policy_run = next(r for r in trace if r["agent_name"] == "policy")
    assert "wifi" in policy_run["output"]["missing"]
    assert policy_run["output"]["confirmed"] == []

    reply = detail["proposed_response"]
    assert "password" not in reply.lower() or "do not have" in reply.lower()
    assert status in {CaseStatus.AWAITING_APPROVAL.value, CaseStatus.ESCALATED.value}
    assert detail["outbound"] is None


# ------------------------------------- onboarding: a topic nobody hardcoded


async def test_a_policy_added_through_the_api_grounds_a_reply(
    admin_client, make_case, sqlite_db
):
    """The proof that onboarding actually works.

    `luggage_storage` appears nowhere in the codebase — not in an allowlist,
    not in a prompt, not in the seed. It is created here the way an operations
    team would create it, through the admin API, and the Policy agent must
    then find it and the Response agent must ground a reply on it. If the
    agents' topic vocabulary ever goes back to being hardcoded, this fails.
    """
    created = admin_client.post(
        "/api/admin/policies",
        json={
            "property_id": "prop-0001",
            "topic": "luggage_storage",
            "title": "Luggage storage after check-out",
            "content": "Guests may leave bags in the hallway cupboard until 8 PM.",
            "structured_value": {"until": "20:00", "location": "hallway cupboard"},
        },
    ).json()

    case_id = make_case(
        "res-0001", "Can we leave our luggage somewhere after we check out?"
    )
    status = await pipeline.run_case(case_id)

    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
        trace = TraceRepository(session).trace(case_id)

    # The Orchestrator was offered the property's real vocabulary...
    orchestrator = next(r for r in trace if r["agent_name"] == "orchestrator")
    assert "luggage_storage" in orchestrator["input"]["available_policy_topics"]

    # ...the Policy agent retrieved the new row and cited it...
    policy = next(r for r in trace if r["agent_name"] == "policy")
    cited = {fact["source_policy_id"] for fact in policy["output"]["confirmed"]}
    assert created["id"] in cited

    # ...and the reply is grounded in it, ready for a human.
    assert status in {CaseStatus.AWAITING_APPROVAL.value, CaseStatus.ESCALATED.value}
    response_run = next(r for r in trace if r["agent_name"] == "response")
    assert created["id"] in response_run["output"]["facts_used"]
    assert detail["outbound"] is None


async def test_a_policy_marked_manager_approval_escalates_from_then_on(
    admin_client, make_case, sqlite_db
):
    """Operational control with no deploy: flipping one flag on a policy makes
    every future case on that topic require a human decision."""
    admin_client.post(
        "/api/admin/policies",
        json={
            "property_id": "prop-0001",
            "topic": "late_check_out",
            "title": "Late check-out",
            "content": "Late check-out may be possible.",
            "requires_manager_approval": True,
        },
    )

    case_id = make_case("res-0001", "Could we have a late check out please?")
    status = await pipeline.run_case(case_id)

    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
    assert status == CaseStatus.ESCALATED.value
    assert detail["escalation"] is not None
    assert rules.contains_promise(detail["proposed_response"]) == []
