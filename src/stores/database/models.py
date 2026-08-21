"""ORM models.

The example schema persists conversations, because that is what most AI
services end up needing first — history to replay, and token usage to bill or
budget against. Replace it with the project's real tables; keep the shape.

Column types are portable (`String`, `Text`, `Integer`, `DateTime`) rather
than Postgres-specific, so the test suite can run the same models on
in-memory SQLite with no server. Reach for `JSONB`, `ARRAY`, or `pgvector`
when a column genuinely needs them — and expect those tests to need a real
database.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return str(uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base. Alembic autogenerate compares against
    `Base.metadata`, so every model must be imported before a migration is
    generated — see `alembic/env.py`."""


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    title: Mapped[str | None] = mapped_column(String(255), default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    turns: Mapped[list["ChatTurn"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatTurn.position",
        lazy="selectin",
        # selectin loads all turns in one extra query instead of one per
        # conversation; history is always read whole.
    )


class ChatTurn(Base):
    __tablename__ = "chat_turns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    """Explicit ordering. Timestamps collide at the resolution a fast
    turn-and-reply can produce, and then history replays out of order."""

    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text, default="")

    model: Mapped[str | None] = mapped_column(String(128), default=None)
    provider: Mapped[str | None] = mapped_column(String(64), default=None)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    conversation: Mapped[Conversation] = relationship(back_populates="turns")
