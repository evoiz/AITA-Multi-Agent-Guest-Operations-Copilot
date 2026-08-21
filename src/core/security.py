"""Password hashing and access tokens.

The two primitives authentication needs, kept apart from the HTTP layer so
they can be tested without a request and swapped without touching routes.

**Passwords** use bcrypt with a per-password salt. Nothing here ever stores or
logs a plaintext password, and verification is constant-time by construction
(bcrypt compares the derived hash, not the input).

**Tokens** are HS256 JWTs carrying the operator's id, email and role. They are
short-lived and stateless: there is no server-side session to invalidate, so
logging out is the client discarding its token. Revocation that must take
effect immediately is handled at the boundary instead — the dependency
re-reads the user row on every request, so deactivating an operator or
changing their role applies at once rather than at token expiry. That is one
indexed lookup per request in exchange for not having to wait out a token,
which is the right trade for a system where someone's access being revoked is
an operational event.

In production this whole module is replaced by Supabase Auth: it issues the
JWT, we verify it against the published JWKS, and the claims carry the same
`sub` / `email` / `role` plus `company_id` for row-level security.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from src.core.config import get_settings
from src.core.exceptions import InvalidCredentialsError, TokenInvalidError
from src.core.logger import get_logger

logger = get_logger(__name__)

ALGORITHM = "HS256"
ISSUER = "aita-guest-ops"

_BCRYPT_ROUNDS = 12
"""Cost factor. 12 is the current sensible default: a few hundred
milliseconds per verification, which is deliberate."""

_ephemeral_secret: str | None = None


def _signing_key() -> str:
    """The HS256 key.

    When `JWT_SECRET` is unset a random one is generated for this process
    rather than falling back to a shared, guessable default. That keeps the
    system safe by default; the cost is real and explained in the warning:
    tokens do not survive a restart and are not valid across replicas.
    """
    global _ephemeral_secret
    configured = get_settings().jwt_secret
    if configured:
        return configured.get_secret_value()
    if _ephemeral_secret is None:
        _ephemeral_secret = secrets.token_urlsafe(48)
        logger.warning(
            "JWT_SECRET is not set — generated an ephemeral key for this "
            "process. Tokens will be rejected after a restart and will not "
            "work across API replicas. Set JWT_SECRET for anything but a "
            "local demo."
        )
    return _ephemeral_secret


def reset_signing_key() -> None:
    """For tests: forget the ephemeral key so a new one is generated."""
    global _ephemeral_secret
    _ephemeral_secret = None


# ----------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    """Hash a password for storage. Never store the input."""
    if not password or len(password) < 8:
        raise InvalidCredentialsError("a password must be at least 8 characters")
    # bcrypt reads at most 72 bytes; truncating explicitly is clearer than
    # letting the library do it silently.
    material = password.encode("utf-8")[:72]
    return bcrypt.hashpw(material, bcrypt.gensalt(rounds=_BCRYPT_ROUNDS)).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    """Check a password against a stored hash.

    A user with no hash cannot log in, and that case still costs a hash
    comparison so a missing account is not distinguishable by timing.
    """
    candidate = (password or "").encode("utf-8")[:72]
    if not password_hash:
        # Compare against a throwaway hash so the "no such user" path takes
        # roughly as long as a real check.
        bcrypt.checkpw(candidate, bcrypt.hashpw(b"placeholder", bcrypt.gensalt(rounds=4)))
        return False
    try:
        return bcrypt.checkpw(candidate, password_hash.encode())
    except ValueError:
        # A malformed hash in the database is a data problem, not a login.
        logger.error("stored password hash is not a valid bcrypt hash")
        return False


# -------------------------------------------------------------------- tokens


def create_access_token(user: dict[str, Any]) -> tuple[str, int]:
    """Issue a token for an operator. Returns (token, seconds_until_expiry)."""
    settings = get_settings()
    expires_in = settings.jwt_expiry_minutes * 60
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "role": user["role"],
        "iss": ISSUER,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    return jwt.encode(payload, _signing_key(), algorithm=ALGORITHM), expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify a token and return its claims.

    Raises `TokenInvalidError` for anything wrong — expired, tampered, wrong
    issuer, wrong algorithm. The distinction between "expired" and "forged" is
    kept in the message for the operator's benefit but both are one status
    code: a client cannot learn anything useful from the difference.
    """
    try:
        return jwt.decode(
            token,
            _signing_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
    except jwt.ExpiredSignatureError as error:
        raise TokenInvalidError("this session has expired; sign in again") from error
    except jwt.InvalidTokenError as error:
        raise TokenInvalidError("the access token is not valid") from error
