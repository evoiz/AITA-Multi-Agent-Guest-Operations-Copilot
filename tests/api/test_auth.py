"""Signing in, and what a token is and is not good for.

The properties worth pinning here are the ones that are easy to lose and
expensive to lose: a failed login must not reveal whether an account exists, a
token must not be forgeable or outlive its expiry, a password hash must never
leave the server, and revoking someone must take effect on their next request
rather than whenever their token happens to lapse.
"""

from datetime import datetime, timedelta, timezone

import jwt
import pytest

from src.core.security import ALGORITHM, ISSUER, hash_password, verify_password
from tests.conftest import (
    ADMIN_PASSWORD,
    DEMO_PASSWORD,
    SEEDED_ADMIN,
    SEEDED_OPERATOR,
    SEEDED_VIEWER,
)

SECRET = "test-only-signing-key-not-used-anywhere-else"


def _token(claims: dict, secret: str = SECRET) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": "usr-0001",
        "email": SEEDED_ADMIN,
        "role": "admin",
        "iss": ISSUER,
        "iat": now,
        "exp": now + timedelta(minutes=5),
        **claims,
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------- login


def test_signing_in_returns_a_token_and_the_operator(anon_client):
    response = anon_client.post(
        "/api/auth/login", json={"email": SEEDED_ADMIN, "password": ADMIN_PASSWORD}
    )

    body = response.json()
    assert response.status_code == 200
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 480 * 60
    assert body["user"]["role"] == "admin"
    assert body["access_token"].count(".") == 2


def test_the_email_is_not_case_sensitive(anon_client):
    response = anon_client.post(
        "/api/auth/login",
        json={"email": SEEDED_ADMIN.upper(), "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 200


@pytest.mark.parametrize(
    "email,password",
    [
        (SEEDED_ADMIN, "wrong-password"),
        ("nobody@nowhere.example", ADMIN_PASSWORD),
        ("nobody@nowhere.example", "also-wrong"),
    ],
)
def test_every_failure_looks_identical(anon_client, email, password):
    """A wrong password and a non-existent account must be indistinguishable,
    or the API becomes a way to find out who works here."""
    response = anon_client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )

    assert response.status_code == 401
    assert response.json()["signal"] == "INVALID_CREDENTIALS"
    assert response.json()["detail"] == "that email and password do not match"


def test_an_account_with_no_password_cannot_sign_in(anon_client, admin_client):
    """Provisioning someone does not give them access until a password is set."""
    created = admin_client.post(
        "/api/admin/users",
        json={"email": "unset@test.example", "role": "operator"},
    ).json()
    assert created["has_password"] is False

    response = anon_client.post(
        "/api/auth/login", json={"email": "unset@test.example", "password": ""}
    )
    assert response.status_code in (401, 422)


def test_a_deactivated_operator_cannot_sign_in(anon_client, admin_client):
    created = admin_client.post(
        "/api/admin/users",
        json={"email": "leaver@test.example", "role": "operator", "password": "leaving-soon"},
    ).json()
    admin_client.patch(f"/api/admin/users/{created['id']}", json={"is_active": False})

    response = anon_client.post(
        "/api/auth/login", json={"email": "leaver@test.example", "password": "leaving-soon"}
    )
    assert response.status_code == 401


# ------------------------------------------------------------------- tokens


def test_endpoints_refuse_an_anonymous_caller(anon_client):
    for path in ("/api/cases", "/api/reservations", "/api/auth/me", "/api/admin/users"):
        response = anon_client.get(path)
        assert response.status_code == 401, path
        assert response.json()["signal"] in {"IDENTITY_REQUIRED", "TOKEN_INVALID"}


def test_health_needs_no_token(anon_client):
    """The one endpoint a load balancer must reach without credentials."""
    assert anon_client.get("/health").status_code == 200


@pytest.mark.parametrize(
    "header",
    [
        {"Authorization": "not-a-scheme"},
        {"Authorization": "Bearer "},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer not.a.jwt"},
    ],
)
def test_a_malformed_authorization_header_is_refused(anon_client, header):
    assert anon_client.get("/api/cases", headers=header).status_code == 401


def test_a_token_signed_with_another_key_is_refused(anon_client):
    """The signature is the whole point: a forged token must not work."""
    forged = _token({}, secret="an-attackers-guess")

    response = anon_client.get("/api/cases", headers=_auth(forged))

    assert response.status_code == 401
    assert response.json()["signal"] == "TOKEN_INVALID"


def test_an_expired_token_is_refused(anon_client):
    now = datetime.now(timezone.utc)
    expired = _token({"iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)})

    response = anon_client.get("/api/cases", headers=_auth(expired))

    assert response.status_code == 401
    assert "expired" in response.json()["detail"]


def test_a_token_from_another_issuer_is_refused(anon_client):
    response = anon_client.get("/api/cases", headers=_auth(_token({"iss": "somewhere-else"})))
    assert response.status_code == 401


def test_a_token_naming_an_account_that_no_longer_exists_is_refused(anon_client):
    response = anon_client.get("/api/cases", headers=_auth(_token({"sub": "usr-ghost"})))

    assert response.status_code == 401
    assert response.json()["signal"] == "IDENTITY_UNKNOWN"


def test_a_role_claimed_in_the_token_does_not_grant_anything(anon_client):
    """The claim is a rendering hint. Authorization reads the database, so a
    viewer holding a token that says `admin` still cannot write."""
    viewer_claiming_admin = _token(
        {"sub": "usr-0003", "email": SEEDED_VIEWER, "role": "admin"}
    )

    response = anon_client.post(
        "/api/admin/companies",
        json={"name": "Should Not Exist"},
        headers=_auth(viewer_claiming_admin),
    )

    assert response.status_code == 403
    assert response.json()["signal"] == "PERMISSION_DENIED"


# ------------------------------------------------- revocation takes effect now


def test_deactivating_an_operator_invalidates_their_session_immediately(
    api_client, admin_client, sqlite_db
):
    """Not at token expiry. This is why `current_user` re-reads the row."""
    assert api_client.get("/api/cases").status_code == 200

    users = admin_client.get("/api/admin/users").json()
    karim = next(u for u in users if u["email"] == SEEDED_OPERATOR)
    admin_client.patch(f"/api/admin/users/{karim['id']}", json={"is_active": False})

    response = api_client.get("/api/cases")
    assert response.status_code == 403
    assert "deactivated" in response.json()["detail"]


def test_demoting_an_operator_takes_effect_on_the_next_request(
    api_client, admin_client, make_case
):
    from src.services import pipeline

    users = admin_client.get("/api/admin/users").json()
    karim = next(u for u in users if u["email"] == SEEDED_OPERATOR)
    admin_client.patch(f"/api/admin/users/{karim['id']}", json={"role": "viewer"})

    # Their token still says "operator"; the database says otherwise.
    me = api_client.get("/api/auth/me").json()
    assert me["user"]["role"] == "viewer"


# --------------------------------------------------------------------- me


def test_me_reports_the_current_row_and_the_token_expiry(admin_client):
    body = admin_client.get("/api/auth/me").json()

    assert body["user"]["email"] == SEEDED_ADMIN
    assert body["user"]["has_password"] is True
    expires = datetime.fromisoformat(body["expires_at"])
    assert timedelta(hours=7) < expires - datetime.now(timezone.utc) < timedelta(hours=9)


def test_no_response_ever_carries_a_password_hash(admin_client, anon_client):
    login = anon_client.post(
        "/api/auth/login", json={"email": SEEDED_ADMIN, "password": ADMIN_PASSWORD}
    ).text
    me = admin_client.get("/api/auth/me").text
    users = admin_client.get("/api/admin/users").text

    for payload in (login, me, users):
        assert "$2b$" not in payload
        assert "password_hash" not in payload


# ------------------------------------------------------------- passwords


def test_an_admin_can_set_a_password_and_the_operator_can_then_sign_in(
    admin_client, anon_client
):
    created = admin_client.post(
        "/api/admin/users", json={"email": "newhire@test.example", "role": "operator"}
    ).json()

    updated = admin_client.put(
        f"/api/admin/users/{created['id']}/password", json={"password": "a-good-password"}
    )
    assert updated.status_code == 200
    assert updated.json()["has_password"] is True

    response = anon_client.post(
        "/api/auth/login",
        json={"email": "newhire@test.example", "password": "a-good-password"},
    )
    assert response.status_code == 200


def test_a_short_password_is_rejected(admin_client):
    created = admin_client.post(
        "/api/admin/users", json={"email": "weak@test.example", "role": "viewer"}
    ).json()

    response = admin_client.put(
        f"/api/admin/users/{created['id']}/password", json={"password": "short"}
    )
    assert response.status_code == 422


def test_only_an_admin_may_set_a_password(api_client, viewer_client, admin_client):
    created = admin_client.post(
        "/api/admin/users", json={"email": "target@test.example", "role": "viewer"}
    ).json()

    for client in (api_client, viewer_client):
        response = client.put(
            f"/api/admin/users/{created['id']}/password", json={"password": "hijacked-pw"}
        )
        assert response.status_code == 403


# ------------------------------------------------------------- primitives


def test_hashing_is_salted_so_two_identical_passwords_differ():
    first, second = hash_password("the-same-password"), hash_password("the-same-password")

    assert first != second
    assert verify_password("the-same-password", first)
    assert verify_password("the-same-password", second)


def test_verification_rejects_the_wrong_password_and_a_missing_hash():
    stored = hash_password("correct-horse")

    assert verify_password("correct-horse", stored) is True
    assert verify_password("wrong-horse", stored) is False
    assert verify_password("anything", None) is False


def test_a_password_is_never_stored_in_the_clear():
    assert "correct-horse" not in hash_password("correct-horse")
