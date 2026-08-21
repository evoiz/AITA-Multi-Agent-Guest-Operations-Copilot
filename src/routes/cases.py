"""Case endpoints. Routes translate HTTP to a controller call and back — no
business logic, no error payloads (see the handler in src/main.py)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from src.controllers.CaseController import CaseController, TemporalClientLike
from src.models.cases import (
    AgentRunTrace,
    CaseDetail,
    CaseSummary,
    CreateCaseRequest,
    CreateCaseResponse,
    DecisionRequest,
    DecisionResponse,
    ReservationOption,
)
from src.routes.dependencies import CurrentUser, OperatorUser
from src.stores.database.session import get_session
from src.temporal.client import get_temporal_client

cases_router = APIRouter(prefix="/api", tags=["cases"])


async def get_temporal() -> TemporalClientLike:
    """Overridden in tests with a fake client, so the API is testable without
    a Temporal server."""
    return await get_temporal_client()


def controller(
    session: Annotated[Session, Depends(get_session)],
    temporal: Annotated[TemporalClientLike, Depends(get_temporal)],
) -> CaseController:
    return CaseController(session, temporal)


ControllerDep = Annotated[CaseController, Depends(controller)]


@cases_router.post(
    "/cases", response_model=CreateCaseResponse, status_code=status.HTTP_201_CREATED
)
async def create_case(
    body: CreateCaseRequest,
    response: Response,
    ctl: ControllerDep,
    actor: CurrentUser,
) -> CreateCaseResponse:
    """Ingest a guest message.

    Identity is resolved (a header naming nobody is an error) but no role is
    required: this endpoint stands in for an inbound channel webhook, not an
    operator action. In production it authenticates by request signature — see
    the README's production auth section — which is why filing a message is
    not gated on `operator`.
    """
    case_id, case_status, deduplicated, workflow_id = await ctl.ingest(
        reservation_id=body.reservation_id,
        message=body.message,
        channel=body.channel,
        client_dedup_key=body.client_dedup_key,
    )
    if deduplicated:
        # 200, not 201: nothing was created. Same body either way, so a
        # retrying client can ignore the distinction.
        response.status_code = status.HTTP_200_OK
    return CreateCaseResponse(
        case_id=case_id,
        status=case_status,
        deduplicated=deduplicated,
        workflow_id=workflow_id,
    )


@cases_router.get("/cases", response_model=list[CaseSummary])
def list_cases(
    ctl: ControllerDep,
    actor: CurrentUser,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict[str, Any]]:
    return ctl.list_cases(status_filter, limit)


@cases_router.get("/reservations", response_model=list[ReservationOption])
def list_reservations(ctl: ControllerDep, actor: CurrentUser) -> list[dict[str, Any]]:
    """Seeded reservations, so the dashboard can file a message against one."""
    return ctl.list_reservations()


@cases_router.get("/cases/{case_id}", response_model=CaseDetail)
def get_case(case_id: str, ctl: ControllerDep, actor: CurrentUser) -> dict[str, Any]:
    return ctl.get_case(case_id)


@cases_router.get("/cases/{case_id}/trace", response_model=list[AgentRunTrace])
def get_trace(case_id: str, ctl: ControllerDep, actor: CurrentUser) -> list[dict[str, Any]]:
    return ctl.get_trace(case_id)


@cases_router.post("/cases/{case_id}/decision", response_model=DecisionResponse)
async def decide(
    case_id: str, body: DecisionRequest, ctl: ControllerDep, actor: OperatorUser
) -> DecisionResponse:
    """Approve, edit or reject an escalated response. Approving (or editing)
    also triggers the simulated send inside the workflow — nothing is ever
    sent to a real guest."""
    detail = await ctl.decide(case_id, body.action, body.edited_response, actor)
    return DecisionResponse(
        case_id=case_id, action=body.action, accepted=True, detail=detail
    )
