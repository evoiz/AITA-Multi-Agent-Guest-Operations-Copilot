"""Engine and session lifecycle.

The engine is built once per process and the URL comes from `Settings`, so
there is still exactly one `.env` — Alembic reads the same value through the
same object rather than parsing the file itself.

Sessions are synchronous on purpose: the rest of the application is, and
Starlette runs `def` endpoints in a threadpool, so blocking here cannot stall
the event loop. Going async would mean an async driver, async sessions, and
`async def` all the way up — worth doing deliberately, not by accident.
"""

from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from src.core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        # One round trip per checkout, in exchange for immunity to connections
        # killed by a restart, a failover, or an idle timeout.
        pool_pre_ping=True,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        echo=settings.database_echo,
    )


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        expire_on_commit=False,
        # Without this, every attribute read after commit issues a fresh
        # SELECT — and objects returned from a closed session raise instead.
    )


def get_session() -> Iterator[Session]:
    """FastAPI dependency: one session per request.

        @router.get("/conversations/{id}")
        def read(id: str, session: Session = Depends(get_session)): ...
    """
    with get_session_factory()() as session:
        yield session


@contextmanager
def session_scope() -> Iterator[Session]:
    """One transaction, committed on success and rolled back on error.

    For Temporal activities and scripts, which have no request to hang a
    dependency on.
    """
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
