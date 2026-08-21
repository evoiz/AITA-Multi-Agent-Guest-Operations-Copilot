"""Shared fixtures.

The whole suite runs on one in-memory SQLite database with the synthetic seed
loaded, and with MODEL_MODE=fake. `sqlite_db` redirects the engine/session
factory that `session_scope()` uses, so the code under test — pipeline
stages, agent tools, repositories — opens its own sessions exactly as it does
in production, against the test database.
"""

import os

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Force fake mode before any src import reads Settings: tests must never
# depend on a developer's .env or hit a paid API.
os.environ["MODEL_MODE"] = "fake"
os.environ.pop("FAKE_FAILURE", None)

from src.core.config import Settings, get_settings  # noqa: E402
from src.stores.database import session as db_session  # noqa: E402
from src.stores.database.models import Base  # noqa: E402


@pytest.fixture(autouse=True)
def _isolated_settings_cache():
    """`get_settings` is cached for the process; tests must not inherit each
    other's configuration."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def settings() -> Settings:
    """Settings that do not depend on a `.env` being present."""
    return Settings(model_mode="fake")


@pytest.fixture
def sqlite_db(monkeypatch):
    """A seeded in-memory database wired into the session module."""
    engine = create_engine(
        "sqlite://",
        # One shared connection, so the in-memory database survives between
        # checkouts instead of being recreated empty.
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    monkeypatch.setattr(db_session, "get_engine", lambda: engine)
    monkeypatch.setattr(db_session, "get_session_factory", lambda: factory)

    from scripts.seed import seed_session

    with factory() as session:
        seed_session(session)
        session.commit()
    yield factory
    Base.metadata.drop_all(engine)


@pytest.fixture
def db(sqlite_db):
    """A session on the seeded database, for arranging and asserting."""
    with sqlite_db() as session:
        yield session


@pytest.fixture
def make_case(sqlite_db):
    """Factory: create a case row and return its id."""
    from src.services.dedup import compute_dedup_key
    from src.stores.database.repositories import CaseRepository
    from src.stores.database.session import session_scope

    counter = {"n": 0}

    def _make(reservation_id: str, body: str, channel: str = "app") -> str:
        counter["n"] += 1
        with session_scope() as session:
            case, _ = CaseRepository(session).create_or_get(
                reservation_id,
                channel,
                body,
                compute_dedup_key(reservation_id, body, f"test-{counter['n']}"),
            )
            return case.id

    return _make


@pytest.fixture
def fake_temporal():
    from src.testing.fakes import FakeTemporalClient

    return FakeTemporalClient()


SEEDED_ADMIN = "amina.admin@aurorastays.example"
SEEDED_OPERATOR = "karim.ops@aurorastays.example"
SEEDED_VIEWER = "nadia.view@aurorastays.example"


@pytest.fixture
def api_client(sqlite_db, fake_temporal):
    """A TestClient whose session and Temporal client are the test doubles.

    Sends no identity header by default, so the case endpoints exercise the
    unattributed fallback exactly as an un-identified caller would. Tests that
    care about identity pass `headers={"X-User-Email": ...}` per request, and
    `admin_client` below is the identified-admin variant."""
    from fastapi.testclient import TestClient

    from src.main import app
    from src.routes.cases import get_temporal
    from src.stores.database.session import get_session

    def override_session():
        with sqlite_db() as session:
            yield session

    async def override_temporal():
        return fake_temporal

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_temporal] = override_temporal
    # The lifespan probes Temporal; with the overrides in place it must not
    # try to reach a real server.
    import src.temporal.client as temporal_client

    original = temporal_client.try_connect

    async def no_connect() -> bool:
        return True

    temporal_client.try_connect = no_connect
    try:
        with TestClient(app) as client:
            yield client
    finally:
        temporal_client.try_connect = original
        app.dependency_overrides.clear()


@pytest.fixture
def admin_client(api_client):
    """The same client, always identified as the seeded admin."""
    api_client.headers.update({"X-User-Email": SEEDED_ADMIN})
    return api_client
