"""Onboarding endpoints: companies, properties, policies, reservations, users.

Every route here requires an identified operator with the `admin` role — see
`src/routes/dependencies.py` for exactly what that guarantees (and what it
does not). Routes translate HTTP and nothing more.

There is no DELETE for companies, properties or reservations: those are the
roots of ON DELETE CASCADE chains that reach a case's whole audit trail. See
`AdminController` for the reasoning.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from src.controllers.AdminController import AdminController
from src.controllers.AuthController import AuthController
from src.core.security import hash_password
from src.models.admin import (
    CompanyCreate,
    CompanyOut,
    CompanyUpdate,
    PolicyCreate,
    PolicyOut,
    PolicyUpdate,
    PropertyCreate,
    PropertyOut,
    PropertyUpdate,
    ReservationCreate,
    ReservationOut,
    ReservationUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)
from src.models.auth import PasswordUpdate
from src.routes.dependencies import AdminUser
from src.stores.database.session import get_session

admin_router = APIRouter(prefix="/api/admin", tags=["admin"])


def controller(
    session: Annotated[Session, Depends(get_session)],
) -> AdminController:
    return AdminController(session)


Ctl = Annotated[AdminController, Depends(controller)]
Created = status.HTTP_201_CREATED


# ------------------------------------------------------------------ companies


@admin_router.get("/companies", response_model=list[CompanyOut])
def list_companies(ctl: Ctl, actor: AdminUser) -> list[dict[str, Any]]:
    return ctl.list_companies()


@admin_router.post("/companies", response_model=CompanyOut, status_code=Created)
def create_company(body: CompanyCreate, ctl: Ctl, actor: AdminUser) -> dict[str, Any]:
    return ctl.create_company(name=body.name, id=body.id)


@admin_router.patch("/companies/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: str, body: CompanyUpdate, ctl: Ctl, actor: AdminUser
) -> dict[str, Any]:
    return ctl.update_company(company_id, **body.model_dump(exclude_unset=True))


# ----------------------------------------------------------------- properties


@admin_router.get("/properties", response_model=list[PropertyOut])
def list_properties(
    ctl: Ctl,
    actor: AdminUser,
    company_id: Annotated[str | None, Query()] = None,
) -> list[dict[str, Any]]:
    return ctl.list_properties(company_id)


@admin_router.get("/properties/{property_id}", response_model=PropertyOut)
def get_property(property_id: str, ctl: Ctl, actor: AdminUser) -> dict[str, Any]:
    return ctl.get_property(property_id)


@admin_router.post("/properties", response_model=PropertyOut, status_code=Created)
def create_property(body: PropertyCreate, ctl: Ctl, actor: AdminUser) -> dict[str, Any]:
    return ctl.create_property(body.model_dump())


@admin_router.patch("/properties/{property_id}", response_model=PropertyOut)
def update_property(
    property_id: str, body: PropertyUpdate, ctl: Ctl, actor: AdminUser
) -> dict[str, Any]:
    return ctl.update_property(property_id, **body.model_dump(exclude_unset=True))


# ------------------------------------------------------------------- policies


@admin_router.get("/properties/{property_id}/policies", response_model=list[PolicyOut])
def list_policies(property_id: str, ctl: Ctl, actor: AdminUser) -> list[dict[str, Any]]:
    return ctl.list_policies(property_id)


@admin_router.post("/policies", response_model=PolicyOut, status_code=Created)
def create_policy(body: PolicyCreate, ctl: Ctl, actor: AdminUser) -> dict[str, Any]:
    """Creating a policy with a topic nothing has used before is supported and
    needs no deploy: the agents read their topic vocabulary from the policies
    on file."""
    return ctl.create_policy(body.model_dump())


@admin_router.patch("/policies/{policy_id}", response_model=PolicyOut)
def update_policy(
    policy_id: str, body: PolicyUpdate, ctl: Ctl, actor: AdminUser
) -> dict[str, Any]:
    return ctl.update_policy(policy_id, **body.model_dump(exclude_unset=True))


@admin_router.delete("/policies/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_policy(policy_id: str, ctl: Ctl, actor: AdminUser) -> Response:
    ctl.delete_policy(policy_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------- reservations


@admin_router.get("/reservations", response_model=list[ReservationOut])
def list_reservations(ctl: Ctl, actor: AdminUser) -> list[dict[str, Any]]:
    return ctl.list_reservations()


@admin_router.get("/reservations/{reservation_id}", response_model=ReservationOut)
def get_reservation(reservation_id: str, ctl: Ctl, actor: AdminUser) -> dict[str, Any]:
    return ctl.get_reservation(reservation_id)


@admin_router.post("/reservations", response_model=ReservationOut, status_code=Created)
def create_reservation(
    body: ReservationCreate, ctl: Ctl, actor: AdminUser
) -> dict[str, Any]:
    return ctl.create_reservation(body.model_dump())


@admin_router.patch("/reservations/{reservation_id}", response_model=ReservationOut)
def update_reservation(
    reservation_id: str, body: ReservationUpdate, ctl: Ctl, actor: AdminUser
) -> dict[str, Any]:
    """Cancel by sending `{"status": "cancelled"}`. There is no delete."""
    return ctl.update_reservation(reservation_id, **body.model_dump(exclude_unset=True))


# ---------------------------------------------------------------------- users


@admin_router.get("/users", response_model=list[UserOut])
def list_users(
    ctl: Ctl,
    actor: AdminUser,
    active_only: Annotated[bool, Query()] = False,
) -> list[dict[str, Any]]:
    return ctl.list_users(active_only=active_only)


@admin_router.post("/users", response_model=UserOut, status_code=Created)
def create_user(body: UserCreate, ctl: Ctl, actor: AdminUser) -> dict[str, Any]:
    """Provision an operator. A password may be set now or later; without one
    the account exists but cannot sign in."""
    values = body.model_dump()
    values["role"] = body.role.value
    password = values.pop("password", None)
    if password:
        values["password_hash"] = hash_password(password)
    return ctl.create_user(values)


@admin_router.put("/users/{user_id}/password", response_model=UserOut)
def set_user_password(
    user_id: str,
    body: PasswordUpdate,
    session: Annotated[Session, Depends(get_session)],
    actor: AdminUser,
) -> dict[str, Any]:
    """Set or replace an operator's password.

    Deliberately a separate endpoint from the rest of the user record: a
    credential should not be changeable by the same PATCH that renames
    somebody, and this way the audit story for "who changed a password" is a
    single route.
    """
    return AuthController(session).set_password(user_id, body.password)


@admin_router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: str, body: UserUpdate, ctl: Ctl, actor: AdminUser
) -> dict[str, Any]:
    """Deactivate with `{"is_active": false}`. Users are never deleted: their
    decisions must keep pointing at a real person."""
    fields = body.model_dump(exclude_unset=True)
    if body.role is not None:
        fields["role"] = body.role.value
    return ctl.update_user(user_id, **fields)
