"""Use-case logic for onboarding reference data and managing operators.

Imports no `fastapi`. Role checks happen at the route edge (see
`src/routes/dependencies.py`); what lives here is the domain reasoning: that a
parent must exist before a child, that uniqueness violations become a named
conflict, and that some things must never be deleted.

**On deletes.** `properties`, `reservations` and `companies` are the roots of
`ON DELETE CASCADE` chains that run down through `guest_messages` into
`agent_runs` and `agent_events`. Deleting a property would therefore erase the
audit trail of every case ever filed against it — silently. So they cannot be
deleted through this API at all: a reservation is cancelled, a user is
deactivated, and only policies (which nothing references) are truly removed.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.controllers.BaseController import BaseController
from src.core.exceptions import EntityConflictError, EntityNotFoundError
from src.stores.database.repositories import CatalogRepository, UserRepository


class AdminController(BaseController):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session
        self.catalog = CatalogRepository(session)
        self.users = UserRepository(session)

    # ------------------------------------------------------------- companies

    def list_companies(self) -> list[dict[str, Any]]:
        return self.catalog.list_companies()

    def create_company(self, name: str, id: str | None) -> dict[str, Any]:
        return self._commit(lambda: self.catalog.create_company(name=name, id=id))

    def update_company(self, company_id: str, **fields: Any) -> dict[str, Any]:
        result = self._commit(lambda: self.catalog.update_company(company_id, **fields))
        return self._found(result, "company", company_id)

    # ------------------------------------------------------------ properties

    def list_properties(self, company_id: str | None = None) -> list[dict[str, Any]]:
        return self.catalog.list_properties(company_id)

    def get_property(self, property_id: str) -> dict[str, Any]:
        return self._found(self.catalog.get_property(property_id), "property", property_id)

    def create_property(self, values: dict[str, Any]) -> dict[str, Any]:
        # Validated rather than trusted: a dangling company_id would produce a
        # property no reservation could ever resolve a company for.
        self._require(self.catalog.get_company(values["company_id"]), "company",
                     values["company_id"])
        return self._commit(lambda: self.catalog.create_property(values))

    def update_property(self, property_id: str, **fields: Any) -> dict[str, Any]:
        result = self._commit(lambda: self.catalog.update_property(property_id, **fields))
        return self._found(result, "property", property_id)

    # -------------------------------------------------------------- policies

    def list_policies(self, property_id: str) -> list[dict[str, Any]]:
        self._require(self.catalog.get_property(property_id), "property", property_id)
        return self.catalog.list_policies(property_id)

    def create_policy(self, values: dict[str, Any]) -> dict[str, Any]:
        self._require(self.catalog.get_property(values["property_id"]), "property",
                      values["property_id"])
        return self._commit(
            lambda: self.catalog.create_policy(values),
            conflict=(
                f"this property already has a '{values['topic']}' policy. One "
                "policy per topic — edit the existing one instead, so the "
                "agents never see two conflicting rules."
            ),
        )

    def update_policy(self, policy_id: str, **fields: Any) -> dict[str, Any]:
        result = self._commit(
            lambda: self.catalog.update_policy(policy_id, **fields),
            conflict="this property already has a policy on that topic",
        )
        return self._found(result, "policy", policy_id)

    def delete_policy(self, policy_id: str) -> None:
        deleted = self._commit(lambda: self.catalog.delete_policy(policy_id))
        if not deleted:
            raise EntityNotFoundError(f"policy {policy_id} not found")

    # ---------------------------------------------------------- reservations

    def list_reservations(self) -> list[dict[str, Any]]:
        return self.catalog.list_reservations_admin()

    def get_reservation(self, reservation_id: str) -> dict[str, Any]:
        return self._found(
            self.catalog.get_reservation(reservation_id), "reservation", reservation_id
        )

    def create_reservation(self, values: dict[str, Any]) -> dict[str, Any]:
        self._require(self.catalog.get_property(values["property_id"]), "property",
                      values["property_id"])
        return self._commit(lambda: self.catalog.create_reservation(values))

    def update_reservation(self, reservation_id: str, **fields: Any) -> dict[str, Any]:
        """Cancelling is `status="cancelled"`. There is no delete: a
        reservation's cases and their traces hang off it."""
        result = self._commit(
            lambda: self.catalog.update_reservation(reservation_id, **fields)
        )
        return self._found(result, "reservation", reservation_id)

    # ----------------------------------------------------------------- users

    def list_users(self, active_only: bool = False) -> list[dict[str, Any]]:
        return self.users.list(active_only=active_only)

    def create_user(self, values: dict[str, Any]) -> dict[str, Any]:
        return self._commit(
            lambda: self.users.create(values),
            conflict=f"an operator with the email {values['email']} already exists",
        )

    def update_user(self, user_id: str, **fields: Any) -> dict[str, Any]:
        result = self._commit(lambda: self.users.update(user_id, **fields))
        return self._found(result, "user", user_id)

    # ------------------------------------------------------------- internals

    def _commit(self, work, conflict: str | None = None):
        """Run a repository write and own the transaction boundary.

        A uniqueness violation arrives here as `IntegrityError` from the
        database — the constraint is the authority, not a pre-check that could
        lose a race — and leaves as a named domain error.
        """
        try:
            result = work()
            self.session.commit()
            return result
        except IntegrityError as error:
            self.session.rollback()
            raise EntityConflictError(conflict or "that value is already taken") from error

    @staticmethod
    def _found(result: Any, kind: str, row_id: str) -> Any:
        if result is None:
            raise EntityNotFoundError(f"{kind} {row_id} not found")
        return result

    @staticmethod
    def _require(result: Any, kind: str, row_id: str) -> None:
        if result is None:
            raise EntityNotFoundError(f"{kind} {row_id} not found")
