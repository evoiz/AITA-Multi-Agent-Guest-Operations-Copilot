"""Synthetic seed data. Idempotent: fixed ids, upsert semantics — run it as
often as you like.

    python -m scripts.seed

The three reservations line up with the three required test scenarios:
res-0001 (Wi-Fi question), res-0002 (early check-in), res-0003 (safety).
Property prop-0002 deliberately has NO wifi policy, so the Policy agent's
"missing information" path is demonstrable with real data.

Three operators are seeded — an administrator whose address and password come
from `.env`, plus a demo operator and viewer — so role enforcement can be
demonstrated by signing in as each.
"""

from datetime import datetime, timedelta, timezone

from src.core.config import get_settings
from src.core.exceptions import InvalidCredentialsError
from src.core.logger import configure_logging, get_logger
from src.core.security import hash_password
from src.stores.database.models import (
    Company,
    Property,
    PropertyPolicy,
    Reservation,
    User,
)
from src.stores.database.repositories import CatalogRepository
from src.stores.database.session import session_scope

logger = get_logger(__name__)

_NOW = datetime.now(timezone.utc).replace(hour=15, minute=0, second=0, microsecond=0)

COMPANIES = [
    {"id": "cmp-0001", "name": "Aurora Stays Ltd"},
]

# Demo operators, one per role, so role enforcement can be shown rather than
# described. Their password comes from DEMO_USER_PASSWORD; without it they
# exist but cannot sign in.
DEMO_USERS = [
    {
        "id": "usr-0002",
        "email": "karim.ops@aurorastays.example",
        "display_name": "Karim Doueiri",
        "role": "operator",
        "is_active": True,
    },
    {
        "id": "usr-0003",
        "email": "nadia.view@aurorastays.example",
        "display_name": "Nadia Serhan",
        "role": "viewer",
        "is_active": True,
    },
]

PROPERTIES = [
    {
        "id": "prop-0001",
        "company_id": "cmp-0001",
        "name": "Seaside Villa Alba",
        "address": "12 Marine Parade, St Julian's",
        "timezone": "Europe/Malta",
    },
    {
        "id": "prop-0002",
        "company_id": "cmp-0001",
        "name": "Mountain Lodge Pinea",
        "address": "4 Alpine Way, Chamonix",
        "timezone": "Europe/Paris",
    },
]

POLICIES = [
    {
        "id": "pol-0001",
        "property_id": "prop-0001",
        "topic": "wifi",
        "title": "Wi-Fi access",
        "content": "The villa has fibre Wi-Fi. The router is in the hallway cabinet.",
        "structured_value": {"ssid": "VillaAlba-Guest", "password": "alba-sunset-2025"},
        "requires_manager_approval": False,
    },
    {
        "id": "pol-0002",
        "property_id": "prop-0001",
        "topic": "check_in",
        "title": "Check-in time",
        "content": "Standard check-in is from 3:00 PM (15:00).",
        "structured_value": {"time": "15:00"},
        "requires_manager_approval": False,
    },
    {
        "id": "pol-0003",
        "property_id": "prop-0001",
        "topic": "early_check_in",
        "title": "Early check-in",
        "content": (
            "Early check-in may be possible depending on housekeeping, and "
            "always requires confirmation by the property manager. It must "
            "never be promised to the guest before that confirmation."
        ),
        "structured_value": {"allowed": "conditional", "confirmed_by": "manager"},
        "requires_manager_approval": True,
    },
    {
        "id": "pol-0004",
        "property_id": "prop-0001",
        "topic": "check_out",
        "title": "Check-out time",
        "content": "Check-out is by 11:00 AM.",
        "structured_value": {"time": "11:00"},
        "requires_manager_approval": False,
    },
    {
        "id": "pol-0005",
        "property_id": "prop-0001",
        "topic": "emergency",
        "title": "Emergency procedure",
        "content": (
            "For fire, smoke, or gas: guests must leave the property "
            "immediately and call the local emergency number 112. The on-call "
            "manager is then notified by the operations team."
        ),
        "structured_value": {"emergency_number": "112"},
        "requires_manager_approval": False,
    },
    {
        "id": "pol-0006",
        "property_id": "prop-0001",
        "topic": "pets",
        "title": "Pets",
        "content": "Pets are not allowed at Seaside Villa Alba.",
        "structured_value": {"allowed": False},
        "requires_manager_approval": False,
    },
    {
        "id": "pol-0007",
        "property_id": "prop-0002",
        "topic": "check_in",
        "title": "Check-in time",
        "content": "Check-in is from 4:00 PM (16:00) at the lodge reception.",
        "structured_value": {"time": "16:00"},
        "requires_manager_approval": False,
    },
    {
        "id": "pol-0008",
        "property_id": "prop-0002",
        "topic": "emergency",
        "title": "Emergency procedure",
        "content": (
            "For fire, smoke, or gas: leave the lodge immediately and call "
            "112. Avalanche or weather emergencies: call the mountain rescue "
            "line listed at reception."
        ),
        "structured_value": {"emergency_number": "112"},
        "requires_manager_approval": False,
    },
    # NOTE: prop-0002 has no wifi policy on purpose — asking about Wi-Fi there
    # exercises the Policy agent's "missing information" path.
]

RESERVATIONS = [
    {
        "id": "res-0001",
        "property_id": "prop-0001",
        "guest_name": "Lina Haddad",
        "guest_email": "lina.haddad@example.com",
        "check_in": _NOW + timedelta(days=2),
        "check_out": _NOW + timedelta(days=7),
        "status": "confirmed",
    },
    {
        "id": "res-0002",
        "property_id": "prop-0001",
        "guest_name": "Omar Farouk",
        "guest_email": "omar.farouk@example.com",
        "check_in": _NOW + timedelta(days=1),
        "check_out": _NOW + timedelta(days=4),
        "status": "confirmed",
    },
    {
        "id": "res-0003",
        "property_id": "prop-0002",
        "guest_name": "Maya Chen",
        "guest_email": "maya.chen@example.com",
        "check_in": _NOW - timedelta(days=1),
        "check_out": _NOW + timedelta(days=3),
        "status": "checked_in",
    },
]


def _hash_env_password(password: str, variable: str) -> str:
    """Hash a password that came from `.env`, and explain the likely cause when
    it is too short.

    Docker Compose reads the project `.env` for its own interpolation, so a
    single `$` in a value is treated as a variable reference and silently
    eaten: `pa2$w0rd` reaches the container as `pa2`. The generic "at least 8
    characters" error then blames the operator for a password they typed
    correctly, which is the worst kind of error message. A literal `$` is
    escaped by doubling it.
    """
    try:
        return hash_password(password)
    except InvalidCredentialsError:
        raise InvalidCredentialsError(
            f"{variable} is only {len(password)} characters as the application "
            "received it. If your password contains a '$', Docker Compose read "
            "it as a variable and dropped the rest \u2014 escape it by doubling "
            "it ('$$'). Otherwise choose a password of at least 8 characters."
        ) from None


def seed_users(session) -> list[dict]:
    """The bootstrap administrator plus the demo operators.

    The administrator's address and password come from `ADMIN_EMAIL` and
    `ADMIN_PASSWORD` in the root `.env`, so the credential that can change
    every property and policy is never a literal in this repository. With no
    `ADMIN_PASSWORD` the account is still created — it simply cannot sign in,
    and the log says so.
    """
    settings = get_settings()
    catalog = CatalogRepository(session)

    admin = {
        "id": "usr-0001",
        "email": settings.admin_email.strip().lower(),
        "display_name": "Administrator",
        "role": "admin",
        "is_active": True,
    }
    if settings.admin_password:
        admin["password_hash"] = _hash_env_password(
            settings.admin_password.get_secret_value(), "ADMIN_PASSWORD"
        )
    users = [admin]

    demo_password = (
        _hash_env_password(
            settings.demo_user_password.get_secret_value(), "DEMO_USER_PASSWORD"
        )
        if settings.demo_user_password
        else None
    )
    for values in DEMO_USERS:
        row = dict(values)
        if demo_password:
            row["password_hash"] = demo_password
        users.append(row)

    for values in users:
        catalog.upsert(User, values)
    return users


def seed_session(session) -> None:
    """Upsert all synthetic rows on an open session. Shared by the CLI entry
    point and the test fixtures, so evals run against the same data the
    reviewer sees."""
    catalog = CatalogRepository(session)
    seed_users(session)
    for values in COMPANIES:
        catalog.upsert(Company, values)
    for values in PROPERTIES:
        catalog.upsert(Property, values)
    for values in POLICIES:
        catalog.upsert(PropertyPolicy, values)
    for values in RESERVATIONS:
        catalog.upsert(Reservation, values)


def main() -> None:
    configure_logging("INFO")
    settings = get_settings()
    with session_scope() as session:
        seed_session(session)
    logger.info(
        "Seeded %d users, %d companies, %d properties, %d policies, %d reservations",
        len(DEMO_USERS) + 1,
        len(COMPANIES),
        len(PROPERTIES),
        len(POLICIES),
        len(RESERVATIONS),
    )
    if settings.admin_password:
        logger.info("Administrator can sign in as %s", settings.admin_email)
    else:
        logger.warning(
            "ADMIN_PASSWORD is not set: %s exists but cannot sign in. Set it in "
            ".env and re-run `make seed`.",
            settings.admin_email,
        )
    if not settings.demo_user_password:
        logger.warning(
            "DEMO_USER_PASSWORD is not set: the operator and viewer accounts "
            "cannot sign in, so role enforcement cannot be demonstrated."
        )


if __name__ == "__main__":
    main()
