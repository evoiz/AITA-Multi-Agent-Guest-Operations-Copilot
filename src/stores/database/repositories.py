"""Repositories: the seam between ORM rows and the rest of the application.

Controllers, agent tools, and Temporal activities talk to a repository, never
to a `Session` directly and never to a model class. Read methods hand back
plain dicts so nothing above this file serializes ORM rows — the same shapes
feed API responses, agent tool results, and eval assertions.

Writes `flush()` rather than `commit()`: the caller owns the transaction
boundary (`session_scope()` for activities and scripts, the request
dependency for routes).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.stores.database.models import (
    AgentEvent,
    AgentRun,
    ApprovalDecision,
    Company,
    Escalation,
    GuestMessage,
    Property,
    PropertyPolicy,
    Reservation,
    SimulatedOutboundMessage,
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


# --------------------------------------------------------------------- catalog


class CatalogRepository:
    """Reference data: companies, properties, policies, reservations."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_reservation_bundle(self, reservation_id: str) -> dict[str, Any] | None:
        """Everything the Reservation Context agent may state about a booking,
        in one shape. Returns None when the reservation does not exist."""
        reservation = self.session.get(Reservation, reservation_id)
        if reservation is None:
            return None
        prop = reservation.property
        return {
            "reservation": {
                "id": reservation.id,
                "status": reservation.status,
                "check_in": _iso(reservation.check_in),
                "check_out": _iso(reservation.check_out),
            },
            "guest": {
                "name": reservation.guest_name,
                "email": reservation.guest_email,
            },
            "property": {
                "id": prop.id,
                "name": prop.name,
                "address": prop.address,
                "timezone": prop.timezone,
                "company_id": prop.company_id,
            },
        }

    def get_policies(
        self, property_id: str, topics: list[str] | None = None
    ) -> list[dict[str, Any]]:
        statement = select(PropertyPolicy).where(
            PropertyPolicy.property_id == property_id
        )
        if topics:
            statement = statement.where(PropertyPolicy.topic.in_(topics))
        return [
            {
                "id": policy.id,
                "topic": policy.topic,
                "title": policy.title,
                "content": policy.content,
                "structured_value": policy.structured_value,
                "requires_manager_approval": policy.requires_manager_approval,
            }
            for policy in self.session.scalars(statement)
        ]

    def list_reservations(self) -> list[dict[str, Any]]:
        """For the dashboard's new-case form: who can we file a message for."""
        statement = select(Reservation).order_by(Reservation.check_in)
        return [
            {
                "id": r.id,
                "guest_name": r.guest_name,
                "property_name": r.property.name,
                "check_in": _iso(r.check_in),
                "check_out": _iso(r.check_out),
                "status": r.status,
            }
            for r in self.session.scalars(statement)
        ]

    # Seed helpers: idempotent upserts by fixed id.

    def upsert(self, model: type, values: dict[str, Any]) -> None:
        row = self.session.get(model, values["id"])
        if row is None:
            self.session.add(model(**values))
        else:
            for key, value in values.items():
                setattr(row, key, value)
        self.session.flush()


# ----------------------------------------------------------------------- cases


class CaseRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # -------------------------------------------------------------- ingest

    def create_or_get(
        self, reservation_id: str, channel: str, body: str, dedup_key: str
    ) -> tuple[GuestMessage, bool]:
        """Insert the case, or return the existing one with the same
        dedup_key. The unique constraint decides races, not application
        logic: a concurrent duplicate insert loses and is re-read."""
        existing = self.session.scalar(
            select(GuestMessage).where(GuestMessage.dedup_key == dedup_key)
        )
        if existing is not None:
            return existing, False

        case = GuestMessage(
            reservation_id=reservation_id,
            channel=channel,
            body=body,
            dedup_key=dedup_key,
        )
        self.session.add(case)
        try:
            self.session.flush()
        except IntegrityError:
            self.session.rollback()
            existing = self.session.scalar(
                select(GuestMessage).where(GuestMessage.dedup_key == dedup_key)
            )
            if existing is None:  # pragma: no cover - constraint just fired
                raise
            return existing, False
        return case, True

    # --------------------------------------------------------------- reads

    def get(self, case_id: str) -> GuestMessage | None:
        return self.session.get(GuestMessage, case_id)

    def get_detail(self, case_id: str) -> dict[str, Any] | None:
        case = self.get(case_id)
        if case is None:
            return None
        reservation = case.reservation
        prop = reservation.property
        latest_escalation = case.escalations[-1] if case.escalations else None
        return {
            **self._summary(case),
            "reservation": {
                "id": reservation.id,
                "guest_name": reservation.guest_name,
                "guest_email": reservation.guest_email,
                "check_in": _iso(reservation.check_in),
                "check_out": _iso(reservation.check_out),
                "status": reservation.status,
            },
            "property": {"id": prop.id, "name": prop.name, "address": prop.address},
            "escalation": (
                {
                    "id": latest_escalation.id,
                    "reason": latest_escalation.reason,
                    "risk_level": latest_escalation.risk_level,
                    "status": latest_escalation.status,
                    "decisions": [
                        {
                            "action": d.action,
                            "edited_response": d.edited_response,
                            "decided_by": d.decided_by,
                            "decided_at": _iso(d.decided_at),
                        }
                        for d in latest_escalation.decisions
                    ],
                }
                if latest_escalation
                else None
            ),
            "outbound": (
                {"body": case.outbound.body, "sent_at": _iso(case.outbound.sent_at)}
                if case.outbound
                else None
            ),
        }

    def list(self, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        statement = select(GuestMessage).order_by(GuestMessage.created_at.desc())
        if status:
            statement = statement.where(GuestMessage.status == status)
        return [
            self._summary(case)
            for case in self.session.scalars(statement.limit(limit))
        ]

    def _summary(self, case: GuestMessage) -> dict[str, Any]:
        return {
            "id": case.id,
            "reservation_id": case.reservation_id,
            "guest_name": case.reservation.guest_name,
            "channel": case.channel,
            "body": case.body,
            "intent": case.intent,
            "risk_level": case.risk_level,
            "status": case.status,
            "proposed_response": case.proposed_response,
            "workflow_id": case.workflow_id,
            "created_at": _iso(case.created_at),
            "updated_at": _iso(case.updated_at),
        }

    # -------------------------------------------------------------- writes

    def update(self, case_id: str, **fields: Any) -> None:
        case = self.get(case_id)
        if case is None:
            return
        for key, value in fields.items():
            setattr(case, key, value)
        self.session.flush()

    def add_escalation(
        self, case_id: str, reason: str, risk_level: str
    ) -> Escalation:
        escalation = Escalation(
            guest_message_id=case_id, reason=reason, risk_level=risk_level
        )
        self.session.add(escalation)
        self.session.flush()
        return escalation

    def latest_escalation(self, case_id: str) -> Escalation | None:
        return self.session.scalar(
            select(Escalation)
            .where(Escalation.guest_message_id == case_id)
            .order_by(Escalation.created_at.desc())
            .limit(1)
        )

    def add_decision(
        self,
        escalation: Escalation,
        action: str,
        edited_response: str | None,
        decided_by: str,
    ) -> ApprovalDecision:
        decision = ApprovalDecision(
            escalation_id=escalation.id,
            action=action,
            edited_response=edited_response,
            decided_by=decided_by,
        )
        escalation.status = "approved" if action in ("approve", "edit") else "rejected"
        self.session.add(decision)
        self.session.flush()
        return decision

    def record_outbound(self, case_id: str, body: str) -> bool:
        """Insert the simulated send once. Returns False when one already
        exists — the UNIQUE constraint backs this up under races."""
        existing = self.session.scalar(
            select(SimulatedOutboundMessage).where(
                SimulatedOutboundMessage.guest_message_id == case_id
            )
        )
        if existing is not None:
            return False
        self.session.add(SimulatedOutboundMessage(guest_message_id=case_id, body=body))
        try:
            self.session.flush()
        except IntegrityError:
            self.session.rollback()
            return False
        return True


# ----------------------------------------------------------------------- trace


class TraceRepository:
    """Every agent run and every tool/model event, keyed to the case."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def start_run(
        self, case_id: str, agent_name: str, model_mode: str, input: dict | None
    ) -> AgentRun:
        sequence = (
            self.session.scalar(
                select(AgentRun.sequence)
                .where(AgentRun.guest_message_id == case_id)
                .order_by(AgentRun.sequence.desc())
                .limit(1)
            )
            or 0
        ) + 1
        run = AgentRun(
            guest_message_id=case_id,
            agent_name=agent_name,
            sequence=sequence,
            model_mode=model_mode,
            input=input,
        )
        self.session.add(run)
        self.session.flush()
        return run

    def finish_run(
        self,
        run_id: str,
        status: str,
        output: dict | None = None,
        error: str | None = None,
    ) -> None:
        run = self.session.get(AgentRun, run_id)
        if run is None:
            return
        run.status = status
        run.output = output
        run.error = error
        run.finished_at = datetime.now(timezone.utc)
        self.session.flush()

    def add_event(
        self, run_id: str, case_id: str, event_type: str, payload: dict | None
    ) -> None:
        self.session.add(
            AgentEvent(
                agent_run_id=run_id,
                guest_message_id=case_id,
                event_type=event_type,
                payload=payload,
            )
        )
        self.session.flush()

    def trace(self, case_id: str) -> list[dict[str, Any]]:
        statement = (
            select(AgentRun)
            .where(AgentRun.guest_message_id == case_id)
            .order_by(AgentRun.sequence)
        )
        return [
            {
                "id": run.id,
                "agent_name": run.agent_name,
                "sequence": run.sequence,
                "status": run.status,
                "model_mode": run.model_mode,
                "input": run.input,
                "output": run.output,
                "error": run.error,
                "started_at": _iso(run.started_at),
                "finished_at": _iso(run.finished_at),
                "events": [
                    {
                        "event_type": event.event_type,
                        "payload": event.payload,
                        "created_at": _iso(event.created_at),
                    }
                    for event in run.events
                ],
            }
            for run in self.session.scalars(statement)
        ]


__all__ = [
    "CatalogRepository",
    "CaseRepository",
    "TraceRepository",
    "Company",
    "Property",
    "PropertyPolicy",
    "Reservation",
]
