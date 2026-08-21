"""Who is making this request, and may they?

Authentication is a bearer token: the operator signs in at
`POST /api/auth/login`, gets a short-lived HS256 JWT, and sends it as
`Authorization: Bearer <token>` on every request. This module verifies it and
resolves the acting operator.

## What is trusted, and what is not

The **token** proves who is asking: it is signed, so its `sub` and `email`
cannot be edited by the client. The **database** decides what they may do: the
user row is re-read on every request, so deactivating an operator or changing
their role takes effect immediately rather than whenever their token happens
to expire. A role claim also rides in the token, but only so the dashboard can
render the right controls — it is never the basis of an authorization decision.

That costs one indexed lookup per request. For a system where revoking
someone's access is an operational event, waiting out a token is the wrong
default.

## The production path

Supabase Auth issues the JWT instead of `POST /api/auth/login`, and
`decode_access_token` verifies it against the published JWKS rather than a
shared secret. `company_id` joins the claims and row-level security keys on
it. Every call site below, and every role check, stays exactly as it is.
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
from src.core.security import decode_access_token
from src.enums.user_role import UserRole
from src.stores.database.repositories import UserRepository
from src.stores.database.session import get_session

logger = get_logger(__name__)


def _bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise IdentityRequiredError(
            "this endpoint needs an Authorization: Bearer <token> header; "
            "sign in at POST /api/auth/login"
        )
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise IdentityRequiredError("the Authorization header must be 'Bearer <token>'")
    return token.strip()


def current_user(
    session: Annotated[Session, Depends(get_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    """Resolve the signed-in operator, or refuse the request."""
    claims = decode_access_token(_bearer_token(authorization))

    user = UserRepository(session).get(claims["sub"])
    if user is None:
        # A valid signature for an account that no longer exists.
        raise IdentityUnknownError("this account no longer exists")
    if not user["is_active"]:
        raise PermissionDeniedError("this account has been deactivated")
    if user["role"] != claims.get("role"):
        # Not an error: a role was changed after the token was issued, and the
        # database wins. Logged because it explains a UI that looks stale.
        logger.info(
            "role changed since sign-in for %s: token says %s, database says %s",
            user["email"], claims.get("role"), user["role"],
        )
    return user


def require_role(*roles: UserRole):
    """Build a dependency that admits only the given roles.

    Admin routes additionally honour `ADMIN_API_KEY`: when that setting is
    non-empty the request must also carry a matching `X-Admin-Key`. It is a
    second factor for reference-data writes, empty by default so the local
    demo works.
    """
    allowed = {role.value for role in roles}
    needs_admin_key = roles == (UserRole.ADMIN,)

    def dependency(
        user: Annotated[dict, Depends(current_user)],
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
"""Any signed-in operator."""

OperatorUser = Annotated[dict, Depends(require_role(UserRole.OPERATOR, UserRole.ADMIN))]
"""Someone who may act on the queue, not merely read it."""

AdminUser = Annotated[dict, Depends(require_role(UserRole.ADMIN))]
"""Required for every reference-data write and for managing operators."""
