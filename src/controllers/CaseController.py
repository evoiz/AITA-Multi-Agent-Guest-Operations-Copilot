"""Use-case logic for guest-message cases.

Imports no `fastapi`: the routes translate HTTP to these calls and back. The
Temporal client is injected, so API tests drive the whole controller with a
fake client and no server.
"""

from __future__ import annotations

from typing import Any, Protocol

from sqlalchemy.orm import Session

from src.controllers.BaseController import BaseController
from src.core.exceptions import (
    CaseNotFoundError,
    InvalidCaseStateError,
    PermissionDeniedError,
    ReservationNotFoundError,
    WorkflowUnavailableError,
)
from src.core.logger import bind_case_id
from src.enums.case_status import (
    APPROVABLE_STATUSES,
    TERMINAL_STATUSES,
    CaseStatus,
)
from src.enums.user_role import DECIDING_ROLES
from src.services.dedup import compute_dedup_key
from src.stores.database.repositories import (
    CaseRepository,
    CatalogRepository,
    TraceRepository,
)
from src.temporal.shared import CaseInput, HumanDecision, workflow_id_for


class TemporalClientLike(Protocol):
    async def start_workflow(
        self, workflow: Any, arg: Any = None, *, id: str, task_queue: str, **kwargs: Any
    ) -> Any: ...

    def get_workflow_handle(self, workflow_id: str) -> Any: ...


class CaseController(BaseController):
    def __init__(self, session: Session, temporal: TemporalClientLike | None = None):
        super().__init__()
        self.session = session
        self.temporal = temporal
        self.cases = CaseRepository(session)
        self.catalog = CatalogRepository(session)
        self.trace = TraceRepository(session)

    # -------------------------------------------------------------- ingest

    async def ingest(
        self,
        reservation_id: str,
        message: str,
        channel: str,
        client_dedup_key: str | None,
    ) -> tuple[str, str, bool, str | None]:
        """Create the case (or find the existing one) and make sure exactly
        one workflow is running for it.

        Idempotency has three layers: the dedup key resolves the case, the
        workflow id plus USE_EXISTING resolves the workflow, and a case that
        has already been settled is never restarted. Returns
        (case_id, status, deduplicated, workflow_id).
        """
        if self.catalog.get_reservation_bundle(reservation_id) is None:
            # The reservation id comes from the caller, so it is validated
            # here rather than trusted — the same rule the agent tools follow.
            raise ReservationNotFoundError(f"reservation {reservation_id} not found")

        dedup_key = compute_dedup_key(reservation_id, message, client_dedup_key)
        case, created = self.cases.create_or_get(
            reservation_id, channel, message, dedup_key
        )
        case_id = case.id
        bind_case_id(case_id)

        workflow_id = workflow_id_for(case_id)
        status = CaseStatus(case.status)
        if created:
            self.cases.update(case_id, workflow_id=workflow_id)
        self.session.commit()

        # A re-delivered message must not rewind a case that already reached a
        # terminal state — the guest was answered, or a human rejected the
        # draft. Re-processing such a case is an explicit operation.
        if status in TERMINAL_STATUSES:
            self.logger.info("duplicate of a settled case (%s); not restarting", status.value)
            return case_id, case.status, True, workflow_id

        # Started after the commit: a workflow must never reference a case
        # row that a rolled-back transaction removed. USE_EXISTING makes this
        # a no-op when the workflow for this case is already running.
        started = await self._start_workflow(case_id, workflow_id)
        self.logger.info(
            "ingested case (new=%s, workflow_started=%s)", created, started
        )
        return case_id, case.status, not created, workflow_id

    async def _start_workflow(self, case_id: str, workflow_id: str) -> bool:
        if self.temporal is None:
            raise WorkflowUnavailableError("no Temporal client available")
        from temporalio.common import WorkflowIDConflictPolicy

        from src.temporal.workflows import GuestMessageWorkflow

        try:
            await self.temporal.start_workflow(
                GuestMessageWorkflow.run,
                CaseInput(
                    case_id=case_id,
                    approval_timeout_hours=self.app_settings.approval_timeout_hours,
                ),
                id=workflow_id,
                task_queue=self.app_settings.temporal_task_queue,
                id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
            )
            return True
        except WorkflowUnavailableError:
            raise
        except Exception as error:
            raise WorkflowUnavailableError(f"could not start workflow: {error}") from error

    # --------------------------------------------------------------- reads

    def list_cases(self, status: str | None, limit: int) -> list[dict[str, Any]]:
        return self.cases.list(status=status, limit=limit)

    def get_case(self, case_id: str) -> dict[str, Any]:
        detail = self.cases.get_detail(case_id)
        if detail is None:
            raise CaseNotFoundError(f"case {case_id} not found")
        return detail

    def get_trace(self, case_id: str) -> list[dict[str, Any]]:
        if self.cases.get(case_id) is None:
            raise CaseNotFoundError(f"case {case_id} not found")
        return self.trace.trace(case_id)

    def list_reservations(self) -> list[dict[str, Any]]:
        return self.catalog.list_reservations()

    # ------------------------------------------------------ human decision

    async def decide(
        self,
        case_id: str,
        action: str,
        edited_response: str | None,
        actor: dict,
    ) -> str:
        """Validate the transition here, then signal the workflow — the
        workflow, not the API, applies the decision and performs the
        simulated send, so one path owns the state machine.

        `actor` is the operator resolved from the request's identity, not a
        name the client supplied. Their role is re-checked here because this
        layer owns the case's state machine.
        """
        case = self.cases.get(case_id)
        if case is None:
            raise CaseNotFoundError(f"case {case_id} not found")
        bind_case_id(case_id)

        if actor["role"] not in {r.value for r in DECIDING_ROLES}:
            raise PermissionDeniedError(
                f"role '{actor['role']}' cannot settle a case; an operator or "
                "admin must decide"
            )

        status = CaseStatus(case.status)
        if status not in APPROVABLE_STATUSES:
            raise InvalidCaseStateError(
                f"case is {status.value}; a decision is only accepted while it is "
                f"one of {sorted(s.value for s in APPROVABLE_STATUSES)}"
            )
        if action == "edit" and not (edited_response or "").strip():
            raise InvalidCaseStateError("an edit decision needs an edited_response")

        if self.temporal is None:
            raise WorkflowUnavailableError("no Temporal client available")

        from src.temporal.workflows import GuestMessageWorkflow

        handle = self.temporal.get_workflow_handle(
            case.workflow_id or workflow_id_for(case_id)
        )
        try:
            await handle.signal(
                GuestMessageWorkflow.human_decision,
                HumanDecision(
                    action=action,
                    edited_response=edited_response,
                    decided_by_user_id=actor["id"],
                    decided_by=actor["email"],
                ),
            )
        except Exception as error:
            raise WorkflowUnavailableError(
                f"could not signal the workflow: {error}"
            ) from error

        self.logger.info(
            "human decision signalled: %s by %s (%s)",
            action, actor["email"], actor["role"],
        )
        return f"decision '{action}' signalled to the workflow"
