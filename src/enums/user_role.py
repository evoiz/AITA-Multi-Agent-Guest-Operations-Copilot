from enum import Enum


class UserRole(str, Enum):
    """What an operator is allowed to do.

    Enforced in the controller layer, which already owns state transitions —
    not in the routes, and not in the database.
    """

    VIEWER = "viewer"
    """Read cases and traces. Cannot decide, cannot change reference data."""

    OPERATOR = "operator"
    """Everything a viewer can do, plus ingesting a case and taking the human
    decision on one (approve / edit / reject)."""

    ADMIN = "admin"
    """Everything an operator can do, plus the reference data — companies,
    properties, policies, reservations — and managing users."""


DECIDING_ROLES = {UserRole.OPERATOR, UserRole.ADMIN}
"""Roles allowed to ingest a case and to settle one."""

ADMIN_ROLES = {UserRole.ADMIN}
"""Roles allowed to write reference data and manage users."""
