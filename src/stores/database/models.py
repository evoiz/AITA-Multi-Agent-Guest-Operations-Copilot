"""ORM models for the guest-operations domain.

Column types are portable (`String`, `Text`, `DateTime`, `JSON`) rather than
Postgres-specific, so the test suite can run the same models on in-memory
SQLite with no server. Status/risk columns are plain strings validated by the
enums in `src.enums.case_status` — a DB-level enum would make every status
addition a migration for no MVP benefit.

Traceability: `agent_runs` and `agent_events` both carry `guest_message_id`,
so every model call and tool call joins back to the original guest message in
one hop.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _uuid() -> str:
    return str(uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base. Alembic autogenerate compares against
    `Base.metadata`, so every model must be imported before a migration is
    generated — see `alembic/env.py`."""


class User(Base):
    """An operator of the system — not a guest.

    Guests are still denormalized onto the reservation (`guest_name`,
    `guest_email`); this table is only for the people who work the queue, so
    that a decision can be attributed to an identity rather than to a string.
    """

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    """The natural key. Identity arrives as this value — see
    `src/routes/dependencies.py` for what that does and does not guarantee."""

    password_hash: Mapped[str | None] = mapped_column(String(128), default=None)
    """bcrypt hash. Nullable on purpose: an account with no password exists but
    cannot sign in, which is how an operator is provisioned before their
    password is set."""

    display_name: Mapped[str] = mapped_column(String(255), default="")
    role: Mapped[str] = mapped_column(String(16), default="viewer")
    """viewer | operator | admin — see src/enums/user_role.py"""

    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    """Deactivated instead of deleted: decisions reference users, and an audit
    trail must not lose the person who made a call."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    properties: Mapped[list["Property"]] = relationship(back_populates="company")


class Property(Base):
    __tablename__ = "properties"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    company_id: Mapped[str] = mapped_column(
        ForeignKey("companies.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    address: Mapped[str] = mapped_column(String(512), default="")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")

    company: Mapped[Company] = relationship(back_populates="properties")
    policies: Mapped[list["PropertyPolicy"]] = relationship(
        back_populates="property", lazy="selectin"
    )


class PropertyPolicy(Base):
    __tablename__ = "property_policies"
    __table_args__ = (
        # One policy per topic per property. Without this, the admin API could
        # create two conflicting `check_in` rules and hand the Policy agent
        # contradictory grounding — the seed used to be the only thing
        # preventing that.
        UniqueConstraint("property_id", "topic", name="uq_policy_property_topic"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    property_id: Mapped[str] = mapped_column(
        ForeignKey("properties.id", ondelete="CASCADE"), index=True
    )
    topic: Mapped[str] = mapped_column(String(64), index=True)
    """wifi | check_in | early_check_in | check_out | pets | smoking |
    emergency | parking — free-form on purpose; the Policy agent filters."""

    title: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = mapped_column(Text, default="")
    structured_value: Mapped[dict | None] = mapped_column(JSON, default=None)
    """Machine-readable form of the rule (e.g. {"ssid": ..., "password": ...},
    {"time": "15:00"}) so grounded answers quote data, not prose."""

    requires_manager_approval: Mapped[bool] = mapped_column(Boolean, default=False)

    property: Mapped[Property] = relationship(back_populates="policies")


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (
        # An inverted stay produces reservation context that means nothing.
        CheckConstraint("check_out > check_in", name="ck_reservation_dates"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    property_id: Mapped[str] = mapped_column(
        ForeignKey("properties.id", ondelete="CASCADE"), index=True
    )
    guest_name: Mapped[str] = mapped_column(String(255))
    guest_email: Mapped[str] = mapped_column(String(255), default="")
    check_in: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    check_out: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="confirmed")
    """confirmed | checked_in | checked_out | cancelled"""

    property: Mapped[Property] = relationship()


class GuestMessage(Base):
    """A guest message IS the case: its id is the case id everywhere —
    API paths, workflow id (`guest-case-<id>`), traces, logs."""

    __tablename__ = "guest_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    reservation_id: Mapped[str] = mapped_column(
        ForeignKey("reservations.id", ondelete="CASCADE"), index=True
    )
    channel: Mapped[str] = mapped_column(String(32), default="app")
    body: Mapped[str] = mapped_column(Text)

    dedup_key: Mapped[str] = mapped_column(String(64), unique=True)
    """sha256 of (reservation_id, normalized body, client key). The unique
    constraint is the idempotency backstop: two racing ingests cannot both
    insert, whatever the application layer believed."""

    intent: Mapped[str | None] = mapped_column(String(64), default=None)
    risk_level: Mapped[str] = mapped_column(String(16), default="normal")
    status: Mapped[str] = mapped_column(String(32), default="received", index=True)
    proposed_response: Mapped[str | None] = mapped_column(Text, default=None)
    workflow_id: Mapped[str | None] = mapped_column(String(128), default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, server_default=func.now()
    )

    reservation: Mapped[Reservation] = relationship()
    runs: Mapped[list["AgentRun"]] = relationship(
        back_populates="guest_message", order_by="AgentRun.sequence"
    )
    escalations: Mapped[list["Escalation"]] = relationship(
        back_populates="guest_message", order_by="Escalation.created_at"
    )
    outbound: Mapped["SimulatedOutboundMessage | None"] = relationship(
        back_populates="guest_message"
    )


class AgentRun(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    guest_message_id: Mapped[str] = mapped_column(
        ForeignKey("guest_messages.id", ondelete="CASCADE"), index=True
    )
    agent_name: Mapped[str] = mapped_column(String(64))
    sequence: Mapped[int] = mapped_column(Integer, default=0)
    """Order within the case's pipeline; retries reuse the next sequence so
    the trace shows every attempt."""

    status: Mapped[str] = mapped_column(String(16), default="running")
    """running | succeeded | failed"""

    model_mode: Mapped[str] = mapped_column(String(16), default="fake")
    input: Mapped[dict | None] = mapped_column(JSON, default=None)
    output: Mapped[dict | None] = mapped_column(JSON, default=None)
    error: Mapped[str | None] = mapped_column(Text, default=None)

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )

    guest_message: Mapped[GuestMessage] = relationship(back_populates="runs")
    events: Mapped[list["AgentEvent"]] = relationship(
        back_populates="run", order_by="AgentEvent.created_at", lazy="selectin"
    )


class AgentEvent(Base):
    __tablename__ = "agent_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    agent_run_id: Mapped[str] = mapped_column(
        ForeignKey("agent_runs.id", ondelete="CASCADE"), index=True
    )
    guest_message_id: Mapped[str] = mapped_column(
        ForeignKey("guest_messages.id", ondelete="CASCADE"), index=True
    )
    event_type: Mapped[str] = mapped_column(String(32))
    """llm_call | llm_response | tool_call | tool_result | validation_error"""

    payload: Mapped[dict | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    run: Mapped[AgentRun] = relationship(back_populates="events")


class Escalation(Base):
    __tablename__ = "escalations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    guest_message_id: Mapped[str] = mapped_column(
        ForeignKey("guest_messages.id", ondelete="CASCADE"), index=True
    )
    reason: Mapped[str] = mapped_column(Text)
    risk_level: Mapped[str] = mapped_column(String(16), default="normal")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    """pending | approved | rejected | expired"""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    guest_message: Mapped[GuestMessage] = relationship(back_populates="escalations")
    decisions: Mapped[list["ApprovalDecision"]] = relationship(
        back_populates="escalation", lazy="selectin"
    )


class ApprovalDecision(Base):
    __tablename__ = "approval_decisions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    escalation_id: Mapped[str] = mapped_column(
        ForeignKey("escalations.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(String(16))
    """approve | edit | reject"""

    edited_response: Mapped[str | None] = mapped_column(Text, default=None)

    decided_by_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None, index=True
    )
    """Who decided, as an identity — so "everything Sara approved" is a join
    rather than a string match."""

    decided_by: Mapped[str] = mapped_column(String(255), default="operator")
    """The same person's email, captured at decision time and never updated.
    Kept alongside the foreign key on purpose: an audit record must not change
    meaning when a user is renamed, deactivated or removed."""

    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    escalation: Mapped[Escalation] = relationship(back_populates="decisions")
    decided_by_user: Mapped["User | None"] = relationship()


class SimulatedOutboundMessage(Base):
    """The simulated "send". The UNIQUE guest_message_id is what makes a
    duplicate send impossible at the data layer, not merely unlikely."""

    __tablename__ = "simulated_outbound_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    guest_message_id: Mapped[str] = mapped_column(
        ForeignKey("guest_messages.id", ondelete="CASCADE"), unique=True
    )
    body: Mapped[str] = mapped_column(Text)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, server_default=func.now()
    )

    guest_message: Mapped[GuestMessage] = relationship(back_populates="outbound")
