"""The onboarding API: creating the reference data the agents treat as truth.

Two themes run through these tests. First, a bad row here becomes a wrong
answer to a guest, so validation and uniqueness are enforced rather than
hoped for. Second, nothing that would erase an audit trail is reachable —
there is no DELETE for a company, a property or a reservation.
"""

from datetime import datetime, timedelta, timezone

from tests.conftest import SEEDED_ADMIN

TOMORROW = datetime.now(timezone.utc) + timedelta(days=1)


def _reservation_payload(**overrides) -> dict:
    body = {
        "property_id": "prop-0001",
        "guest_name": "Yara Nasr",
        "guest_email": "yara@example.com",
        "check_in": TOMORROW.isoformat(),
        "check_out": (TOMORROW + timedelta(days=3)).isoformat(),
    }
    return {**body, **overrides}


# ------------------------------------------------------- identity and roles


def test_admin_routes_refuse_an_anonymous_request(anon_client):
    """Reference data always names a person; there is no anonymous path."""
    response = anon_client.post("/api/admin/companies", json={"name": "Nobody Ltd"})

    assert response.status_code == 401
    assert response.json()["signal"] == "IDENTITY_REQUIRED"


def test_a_viewer_cannot_write_reference_data(viewer_client):
    response = viewer_client.post("/api/admin/companies", json={"name": "Viewer Ltd"})

    assert response.status_code == 403
    assert response.json()["signal"] == "PERMISSION_DENIED"


def test_an_operator_cannot_write_reference_data(api_client):
    """Working the queue and changing the rules the queue is judged against
    are different privileges."""
    response = api_client.post(
        "/api/admin/properties",
        json={"company_id": "cmp-0001", "name": "Operator House"},
    )

    assert response.status_code == 403


def test_a_deactivated_admin_loses_access_at_once(admin_client, client_factory):
    """Their token is still valid and unexpired; the account is not."""
    created = admin_client.post(
        "/api/admin/users",
        json={
            "email": "temp.admin@aurorastays.example",
            "role": "admin",
            "password": "temporary-access",
        },
    ).json()
    theirs = client_factory("temp.admin@aurorastays.example", "temporary-access")
    assert theirs.get("/api/admin/companies").status_code == 200

    admin_client.patch(f"/api/admin/users/{created['id']}", json={"is_active": False})

    assert theirs.get("/api/admin/companies").status_code == 403


def test_an_admin_may_read_and_write(admin_client):
    assert admin_client.get("/api/admin/companies").status_code == 200
    assert (
        admin_client.post("/api/admin/companies", json={"name": "Admin Ltd"}).status_code
        == 201
    )


# --------------------------------------------------------------- companies


def test_creating_a_company_generates_an_id(admin_client):
    response = admin_client.post("/api/admin/companies", json={"name": "Nordic Nests"})

    assert response.status_code == 201
    assert response.json()["name"] == "Nordic Nests"
    assert response.json()["id"]


def test_a_readable_id_can_be_supplied(admin_client):
    """Scripted setup and demos want stable ids like the seed's `cmp-0001`."""
    response = admin_client.post(
        "/api/admin/companies", json={"name": "Fixed Id Ltd", "id": "cmp-9001"}
    )

    assert response.json()["id"] == "cmp-9001"


def test_renaming_a_company(admin_client):
    created = admin_client.post("/api/admin/companies", json={"name": "Old Name"}).json()

    updated = admin_client.patch(
        f"/api/admin/companies/{created['id']}", json={"name": "New Name"}
    )

    assert updated.json()["name"] == "New Name"


def test_updating_a_missing_company_is_404(admin_client):
    response = admin_client.patch("/api/admin/companies/nope", json={"name": "Ghost"})
    assert response.status_code == 404
    assert response.json()["signal"] == "ENTITY_NOT_FOUND"


# --------------------------------------------------------------- properties


def test_a_property_must_belong_to_a_real_company(admin_client):
    """Validated, not trusted: a dangling company would leave a property no
    reservation could resolve a company for."""
    response = admin_client.post(
        "/api/admin/properties", json={"company_id": "cmp-nope", "name": "Orphan Villa"}
    )

    assert response.status_code == 404
    assert "cmp-nope" in response.json()["detail"]


def test_creating_a_property_defaults_address_and_timezone(admin_client):
    response = admin_client.post(
        "/api/admin/properties", json={"company_id": "cmp-0001", "name": "Cliff House"}
    )

    body = response.json()
    assert response.status_code == 201
    assert (body["address"], body["timezone"]) == ("", "UTC")
    assert body["policy_count"] == 0


def test_properties_can_be_filtered_by_company(admin_client):
    other = admin_client.post("/api/admin/companies", json={"name": "Other Ltd"}).json()
    admin_client.post(
        "/api/admin/properties", json={"company_id": other["id"], "name": "Their House"}
    )

    seeded = admin_client.get(
        "/api/admin/properties", params={"company_id": "cmp-0001"}
    ).json()

    assert {p["name"] for p in seeded} == {"Seaside Villa Alba", "Mountain Lodge Pinea"}


def test_property_detail_and_404(admin_client):
    assert admin_client.get("/api/admin/properties/prop-0001").json()["timezone"] == (
        "Europe/Malta"
    )
    assert admin_client.get("/api/admin/properties/nope").status_code == 404


# ----------------------------------------------------------------- policies


def test_creating_a_policy(admin_client):
    response = admin_client.post(
        "/api/admin/policies",
        json={
            "property_id": "prop-0002",
            "topic": "wifi",
            "title": "Wi-Fi access",
            "content": "Router is behind reception.",
            "structured_value": {"ssid": "Pinea-Guest", "password": "alpine-2026"},
        },
    )

    assert response.status_code == 201
    assert response.json()["structured_value"]["password"] == "alpine-2026"


def test_a_second_policy_on_the_same_topic_is_refused(admin_client):
    """The guard that only matters once CRUD exists: two `check_in` rules on
    one property would hand the Policy agent contradictory grounding."""
    response = admin_client.post(
        "/api/admin/policies",
        json={"property_id": "prop-0001", "topic": "check_in", "title": "Duplicate"},
    )

    assert response.status_code == 409
    assert response.json()["signal"] == "ENTITY_CONFLICT"
    assert "already has" in response.json()["detail"]


def test_the_same_topic_on_another_property_is_fine(admin_client):
    response = admin_client.post(
        "/api/admin/policies",
        json={"property_id": "prop-0002", "topic": "pets", "title": "Pets welcome"},
    )
    assert response.status_code == 201


def test_a_policy_needs_an_existing_property(admin_client):
    response = admin_client.post(
        "/api/admin/policies",
        json={"property_id": "prop-nope", "topic": "wifi", "title": "Ghost Wi-Fi"},
    )
    assert response.status_code == 404


def test_policy_topics_must_be_snake_case_keys(admin_client):
    """The topic is a key the agents match on, so it is constrained even
    though any *value* is allowed."""
    response = admin_client.post(
        "/api/admin/policies",
        json={"property_id": "prop-0002", "topic": "Luggage Storage!", "title": "No"},
    )
    assert response.status_code == 422


def test_listing_a_property_s_policies(admin_client):
    policies = admin_client.get("/api/admin/properties/prop-0001/policies").json()

    assert {p["topic"] for p in policies} == {
        "wifi", "check_in", "early_check_in", "check_out", "emergency", "pets",
    }


def test_editing_and_deleting_a_policy(admin_client):
    created = admin_client.post(
        "/api/admin/policies",
        json={"property_id": "prop-0002", "topic": "parking", "title": "Parking"},
    ).json()

    updated = admin_client.patch(
        f"/api/admin/policies/{created['id']}",
        json={"requires_manager_approval": True, "content": "Ask the manager."},
    )
    assert updated.json()["requires_manager_approval"] is True
    # A partial update must not blank the fields it did not mention.
    assert updated.json()["title"] == "Parking"

    assert admin_client.delete(f"/api/admin/policies/{created['id']}").status_code == 204
    assert admin_client.delete(f"/api/admin/policies/{created['id']}").status_code == 404


# -------------------------------------------------------------- reservations


def test_creating_a_reservation(admin_client):
    response = admin_client.post("/api/admin/reservations", json=_reservation_payload())

    assert response.status_code == 201
    assert response.json()["property_name"] == "Seaside Villa Alba"
    assert response.json()["status"] == "confirmed"


def test_listing_reservations_returns_the_full_admin_shape(admin_client):
    """The admin list must carry the full record (property_id, guest_email),
    not the new-case-form summary — the edit form is built from it."""
    created = admin_client.post(
        "/api/admin/reservations", json=_reservation_payload()
    ).json()

    response = admin_client.get("/api/admin/reservations")

    assert response.status_code == 200
    row = next(r for r in response.json() if r["id"] == created["id"])
    assert row["property_id"] == created["property_id"]
    assert row["guest_email"] == created["guest_email"]


def test_an_inverted_stay_is_rejected(admin_client):
    response = admin_client.post(
        "/api/admin/reservations",
        json=_reservation_payload(check_out=TOMORROW.isoformat()),
    )

    assert response.status_code == 422
    assert "check_out" in response.text


def test_a_reservation_is_cancelled_not_deleted(admin_client):
    """There is no DELETE: a reservation's cases and their traces hang off it."""
    created = admin_client.post(
        "/api/admin/reservations", json=_reservation_payload()
    ).json()

    cancelled = admin_client.patch(
        f"/api/admin/reservations/{created['id']}", json={"status": "cancelled"}
    )

    assert cancelled.json()["status"] == "cancelled"
    assert admin_client.delete(f"/api/admin/reservations/{created['id']}").status_code == 405


def test_a_new_reservation_is_immediately_usable_for_a_case(admin_client, fake_temporal):
    """The onboarding path has to join up with the operating path, or the
    system looks broken to whoever just added the booking."""
    created = admin_client.post(
        "/api/admin/reservations", json=_reservation_payload()
    ).json()

    assert created["id"] in {r["id"] for r in admin_client.get("/api/reservations").json()}

    case = admin_client.post(
        "/api/cases", json={"reservation_id": created["id"], "message": "Hello!"}
    )
    assert case.status_code == 201
    assert len(fake_temporal.started) == 1


# --------------------------------------------------------------------- users


def test_creating_an_operator(admin_client):
    response = admin_client.post(
        "/api/admin/users",
        json={
            "email": "Sara.Ops@AuroraStays.example",
            "display_name": "Sara Khoury",
            "role": "operator",
        },
    )

    assert response.status_code == 201
    # Normalized, so an identity header is not case-sensitive.
    assert response.json()["email"] == "sara.ops@aurorastays.example"
    assert response.json()["is_active"] is True


def test_a_duplicate_email_is_refused(admin_client):
    response = admin_client.post("/api/admin/users", json={"email": SEEDED_ADMIN})

    assert response.status_code == 409
    assert response.json()["signal"] == "ENTITY_CONFLICT"


def test_an_invalid_email_is_rejected(admin_client):
    response = admin_client.post("/api/admin/users", json={"email": "not-an-email"})
    assert response.status_code == 422


def test_a_role_can_be_changed(admin_client):
    created = admin_client.post(
        "/api/admin/users", json={"email": "promote.me@aurorastays.example"}
    ).json()
    assert created["role"] == "viewer"

    promoted = admin_client.patch(
        f"/api/admin/users/{created['id']}", json={"role": "operator"}
    )

    assert promoted.json()["role"] == "operator"


def test_an_unknown_role_is_rejected(admin_client):
    response = admin_client.post(
        "/api/admin/users",
        json={"email": "weird@aurorastays.example", "role": "superuser"},
    )
    assert response.status_code == 422


def test_users_are_deactivated_not_deleted(admin_client):
    created = admin_client.post(
        "/api/admin/users", json={"email": "retiring@aurorastays.example"}
    ).json()

    assert admin_client.delete(f"/api/admin/users/{created['id']}").status_code == 405

    deactivated = admin_client.patch(
        f"/api/admin/users/{created['id']}", json={"is_active": False}
    )
    assert deactivated.json()["is_active"] is False
    # Still listed, so the audit trail can still resolve them.
    assert created["id"] in {u["id"] for u in admin_client.get("/api/admin/users").json()}
    active = admin_client.get("/api/admin/users", params={"active_only": True}).json()
    assert created["id"] not in {u["id"] for u in active}


def test_unknown_fields_are_rejected_rather_than_ignored(admin_client):
    """A misspelled field silently dropped is a policy that silently does not
    do what the operator thought."""
    response = admin_client.post(
        "/api/admin/policies",
        json={
            "property_id": "prop-0002",
            "topic": "smoking",
            "title": "No smoking",
            "requires_manager_aproval": True,  # typo
        },
    )
    assert response.status_code == 422
