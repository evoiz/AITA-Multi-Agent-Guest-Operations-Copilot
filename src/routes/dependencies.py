"""Who is making this request, and may they?

## Read this before trusting anything here

This module **identifies** an operator. It does **not authenticate** one. The
caller states who they are in an `X-User-Email` header and the server looks
that email up in the `users` table — so anyone who knows an operator's email
can act as them. That is a deliberate, documented MVP simplification, not an
oversight.

It exists in this shape for two reasons:

1. It makes a decision attributable to a real row in `users` instead of to the
   free-text string the client used to send in the request body. A client can
   no longer claim to be anyone simply by typing a name — the same principle
   the agent tools apply to model-supplied ids.
2. It is the single swap-in point for real authentication. In production this
   function verifies a Supabase JWT (JWKS, `aud`, `exp`) and reads the email,
   role and `company_id` from the token's **claims**. Every call site and every
   role check stays exactly as it is; one function changes.

Until that swap happens, anything sensitive must sit behind a network boundary,
and `ADMIN_API_KEY` (below) is the switch to turn on for any non-local deploy.

Roles are enforced here at the edge and re-stated in the controller for the
case lifecycle, because the controller already owns state transitions.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from src.core.config import get_settings
from src.core.exceptions import (
    IdentityRequiredError,
    IdentityUnknownError,
    PermissionDeniedError,
)
from src.core.logger import get_logger
from src.enums.user_role import UserRole
from src.stores.database.repositories import UserRepository
from src.stores.database.session import get_session

logger = get_logger(__name__)

FALLBACK_EMAIL = "system@local"
"""Who an un-identified request acts as on the case endpoints.

Seeded as an `operator`, never an `admin`: an anonymous request can work the
queue (the MVP's existing open posture) but can never touch reference data.
"""


def current_user(
    session: Annotated[Session, Depends(get_session)],
    x_user_email: Annotated[str | None, Header()] = None,
) -> dict:
    """Resolve the acting operator, falling back to the unattributed account.

    Used by the case endpoints, which keep working without a header so the
    demo and the existing test suite are unaffected.
    """
    users = UserRepository(session)
    if x_user_email:
        user = users.get_by_email(x_user_email)
        if user is None:
            raise IdentityUnknownError(f"no operator with email {x_user_email}")
        if not user["is_active"]:
            raise PermissionDeniedError(f"operator {x_user_email} is deactivated")
        return user

    fallback = users.get_by_email(FALLBACK_EMAIL)
    if fallback is None:
        raise IdentityRequiredError(
            "no X-User-Email header and no fallback operator is seeded"
        )
    logger.warning("request carries no identity; acting as %s", FALLBACK_EMAIL)
    return fallback


def identified_user(
    session: Annotated[Session, Depends(get_session)],
    x_user_email: Annotated[str | None, Header()] = None,
) -> dict:
    """Resolve the acting operator, with **no** fallback.

    Used by the admin endpoints: writing reference data always names a person.
    """
    if not x_user_email:
        raise IdentityRequiredError(
            "this endpoint requires an X-User-Email header naming an operator"
        )
    return current_user(session=session, x_user_email=x_user_email)


def require_role(*roles: UserRole):
    """Build a dependency that admits only the given roles.

    Admin routes additionally honour `ADMIN_API_KEY`: when that setting is
    non-empty the request must also carry a matching `X-Admin-Key`. It is empty
    by default so the local demo works, and it is the first thing to set for
    any deployment that is reachable by anyone else.
    """
    allowed = {role.value for role in roles}
    needs_admin_key = UserRole.ADMIN in roles and len(allowed) == 1

    def dependency(
        user: Annotated[dict, Depends(identified_user)],
        x_admin_key: Annotated[str | None, Header()] = None,
    ) -> dict:
        if needs_admin_key:
            configured = get_settings().admin_api_key
            if configured and x_admin_key != configured.get_secret_value():
                raise PermissionDeniedError(
                    "this deployment requires a valid X-Admin-Key header"
                )
        if user["role"] not in allowed:
            raise PermissionDeniedError(
                f"role '{user['role']}' cannot do this; requires one of "
                f"{sorted(allowed)}"
            )
        return user

    return dependency


CurrentUser = Annotated[dict, Depends(current_user)]
"""The acting operator on a case endpoint — falls back when un-identified."""

AdminUser = Annotated[dict, Depends(require_role(UserRole.ADMIN))]
"""An explicitly identified admin. Required for every reference-data write."""
