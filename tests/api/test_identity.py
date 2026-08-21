"""Who the system thinks is acting, and what that is worth.

`src/routes/dependencies.py` identifies an operator; it does not authenticate
one. These tests pin the behaviour that follows from that honestly:

- the case endpoints keep working un-identified, attributing to a named
  fallback account rather than to nothing;
- the admin endpoints refuse to act without a named person;
- a decision is attributed to a row in `users`, not to a string the client
  chose — which is the actual improvement over the old free-text field.
"""

from src.enums.case_status import CaseStatus
from src.routes.dependencies import FALLBACK_EMAIL
from src.services import pipeline
from src.stores.database.repositories import CaseRepository
from tests.conftest import SEEDED_ADMIN, SEEDED_OPERATOR, SEEDED_VIEWER

WIFI = {"reservation_id": "res-0001", "message": "What is the wifi password?"}


# ----------------------------------------------------- resolving an identity


def test_case_endpoints_work_without_an_identity(api_client):
    """The MVP's open posture on the operating path is deliberate and
    unchanged — but it is attributed, not anonymous."""
    assert api_client.post("/api/cases", json=WIFI).status_code == 201


def test_an_unknown_email_is_refused_even_on_case_endpoints(api_client):
    """A header that names nobody is an error, not a silent fallback: it is
    almost always a typo or a stale client."""
    response = api_client.post(
        "/api/cases", json=WIFI, headers={"X-User-Email": "who@nowhere.example"}
    )

    assert response.status_code == 401
    assert response.json()["signal"] == "IDENTITY_UNKNOWN"


def test_the_header_is_case_insensitive(api_client, sqlite_db):
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    with sqlite_db() as session:
        CaseRepository(session).update(
            case_id, status=CaseStatus.AWAITING_APPROVAL.value
        )
        session.commit()

    response = api_client.post(
        f"/api/cases/{case_id}/decision",
        json={"action": "approve"},
        headers={"X-User-Email": SEEDED_OPERATOR.upper()},
    )

    assert response.status_code == 200


# ----------------------------------------------------------- role enforcement


async def test_a_viewer_cannot_settle_a_case(api_client, make_case, sqlite_db):
    """Reading the queue and deciding on it are different privileges, and the
    check lives in the controller because that is what owns the state
    machine."""
    case_id = make_case("res-0001", "What is the wifi password?")
    await pipeline.run_case(case_id)

    response = api_client.post(
        f"/api/cases/{case_id}/decision",
        json={"action": "approve"},
        headers={"X-User-Email": SEEDED_VIEWER},
    )

    assert response.status_code == 403
    assert response.json()["signal"] == "PERMISSION_DENIED"


async def test_a_viewer_can_still_read_everything(api_client, make_case):
    case_id = make_case("res-0001", "What is the wifi password?")
    await pipeline.run_case(case_id)
    headers = {"X-User-Email": SEEDED_VIEWER}

    assert api_client.get("/api/cases", headers=headers).status_code == 200
    assert api_client.get(f"/api/cases/{case_id}", headers=headers).status_code == 200
    assert api_client.get(f"/api/cases/{case_id}/trace", headers=headers).status_code == 200


async def test_an_operator_and_an_admin_may_both_decide(
    api_client, make_case, fake_temporal
):
    for email in (SEEDED_OPERATOR, SEEDED_ADMIN):
        case_id = make_case("res-0001", f"Wifi please, asked by {email}")
        await pipeline.run_case(case_id)

        response = api_client.post(
            f"/api/cases/{case_id}/decision",
            json={"action": "approve"},
            headers={"X-User-Email": email},
        )

        assert response.status_code == 200, email
    assert len(fake_temporal.signals) == 2


# ------------------------------------------------- attribution is an identity


async def test_a_decision_records_the_operator_s_id_and_an_email_snapshot(
    api_client, make_case, sqlite_db
):
    """The audit record keeps both: the foreign key so "everything Karim
    approved" is a join, and the email captured at decision time so the record
    does not change meaning if he is later renamed or deactivated."""
    case_id = make_case("res-0001", "What is the wifi password?")
    await pipeline.run_case(case_id)

    api_client.post(
        f"/api/cases/{case_id}/decision",
        json={"action": "approve"},
        headers={"X-User-Email": SEEDED_OPERATOR},
    )
    # The API signals the workflow; the workflow applies it. Run that stage.
    await pipeline.apply_decision_stage(
        case_id,
        {
            "action": "approve",
            "decided_by": SEEDED_OPERATOR,
            "decided_by_user_id": "usr-0002",
        },
    )

    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
    decision = detail["escalation"]["decisions"][0]
    assert decision["decided_by_user_id"] == "usr-0002"
    assert decision["decided_by"] == SEEDED_OPERATOR
    assert decision["decided_by_role"] == "operator"


async def test_an_unidentified_decision_is_attributed_to_the_fallback(
    api_client, make_case, sqlite_db
):
    """Not to nobody, and not to a name the client invented."""
    case_id = make_case("res-0001", "What is the wifi password?")
    await pipeline.run_case(case_id)

    api_client.post(f"/api/cases/{case_id}/decision", json={"action": "approve"})
    await pipeline.apply_decision_stage(
        case_id,
        {"action": "approve", "decided_by": FALLBACK_EMAIL, "decided_by_user_id": "usr-0000"},
    )

    with sqlite_db() as session:
        detail = CaseRepository(session).get_detail(case_id)
    assert detail["escalation"]["decisions"][0]["decided_by"] == FALLBACK_EMAIL


def test_a_client_cannot_claim_an_identity_in_the_request_body(api_client, sqlite_db):
    """The security change: `decided_by` used to be whatever the caller typed.
    Sending it now is rejected outright rather than quietly honoured."""
    case_id = api_client.post("/api/cases", json=WIFI).json()["case_id"]
    with sqlite_db() as session:
        CaseRepository(session).update(
            case_id, status=CaseStatus.AWAITING_APPROVAL.value
        )
        session.commit()

    response = api_client.post(
        f"/api/cases/{case_id}/decision",
        json={"action": "approve", "decided_by": "ceo@aurorastays.example"},
    )

    assert response.status_code == 422
