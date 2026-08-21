"""Signing in.

Imports no `fastapi`. One rule shapes everything here: a failed sign-in tells
the caller nothing beyond "that did not work". A wrong email, a wrong
password, an account with no password set, and a deactivated account all
return the same error, so the API cannot be used to enumerate who works here.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from src.controllers.BaseController import BaseController
from src.core.exceptions import EntityNotFoundError, InvalidCredentialsError
from src.core.security import create_access_token, hash_password, verify_password
from src.stores.database.repositories import UserRepository


class AuthController(BaseController):
    def __init__(self, session: Session) -> None:
        super().__init__()
        self.session = session
        self.users = UserRepository(session)

    def login(self, email: str, password: str) -> tuple[str, int, dict[str, Any]]:
        """Verify credentials and issue a token.

        Returns (token, seconds_until_expiry, user). Raises
        `InvalidCredentialsError` for every kind of failure.
        """
        user = self.users.get_by_email(email)
        stored = self.users.password_hash_for(email)

        # verify_password still does work when there is no hash, so a
        # non-existent account does not answer faster than a real one.
        if not verify_password(password, stored) or user is None or not user["is_active"]:
            self.logger.warning("failed sign-in for %s", email)
            raise InvalidCredentialsError("that email and password do not match")

        token, expires_in = create_access_token(user)
        self.logger.info("signed in: %s (%s)", user["email"], user["role"])
        return token, expires_in, user

    def set_password(self, user_id: str, password: str) -> dict[str, Any]:
        """Set or replace an operator's password. Admin-only at the route."""
        updated = self.users.update(user_id, password_hash=hash_password(password))
        if updated is None:
            raise EntityNotFoundError(f"user {user_id} not found")
        self.session.commit()
        self.logger.info("password set for %s", updated["email"])
        return updated
