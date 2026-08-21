"""Signing in and out.

`POST /api/auth/login` is the only endpoint in the application that does not
require a token — everything else needs the one it hands back.

There is no logout endpoint. The token is stateless and short-lived, so
signing out is the client discarding it; adding a server endpoint that cannot
actually invalidate anything would be theatre. Immediate revocation is handled
where it belongs: deactivate the operator, and the next request fails because
`current_user` re-reads the row (see `src/routes/dependencies.py`).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from src.controllers.AuthController import AuthController
from src.core.security import decode_access_token
from src.models.auth import LoginRequest, LoginResponse, MeResponse
from src.routes.dependencies import CurrentUser
from src.stores.database.session import get_session

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])


def controller(session: Annotated[Session, Depends(get_session)]) -> AuthController:
    return AuthController(session)


@auth_router.post("/login", response_model=LoginResponse)
def login(
    body: LoginRequest, ctl: Annotated[AuthController, Depends(controller)]
) -> LoginResponse:
    """Exchange an email and password for a bearer token."""
    token, expires_in, user = ctl.login(body.email, body.password)
    return LoginResponse(access_token=token, expires_in=expires_in, user=user)


@auth_router.get("/me", response_model=MeResponse)
def me(
    actor: CurrentUser,
    authorization: Annotated[str | None, Header()] = None,
) -> MeResponse:
    """Who the current token belongs to, as the database sees them now.

    The dashboard calls this on load to restore a session, and the answer
    reflects the *current* row — so an operator demoted since sign-in gets the
    right controls without having to sign in again.

    The expiry comes from the token's own `exp` claim rather than from
    now-plus-the-configured-lifetime: those differ for any token issued before
    the last restart or a settings change, and the client needs the real one.
    """
    claims = decode_access_token((authorization or "").partition(" ")[2].strip())
    expires_at = datetime.fromtimestamp(claims["exp"], tz=timezone.utc)
    return MeResponse(user=actor, expires_at=expires_at.isoformat())
