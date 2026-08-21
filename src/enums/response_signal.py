from enum import Enum


class ResponseSignal(str, Enum):
    """Stable, machine-readable outcome codes for API responses.

    Clients branch on these instead of on prose, so error copy can change
    without breaking anyone.
    """

    SERVICE_HEALTHY = "SERVICE_HEALTHY"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    CASE_NOT_FOUND = "CASE_NOT_FOUND"
    RESERVATION_NOT_FOUND = "RESERVATION_NOT_FOUND"
    INVALID_CASE_STATE = "INVALID_CASE_STATE"
    WORKFLOW_UNAVAILABLE = "WORKFLOW_UNAVAILABLE"

    AGENT_OUTPUT_INVALID = "AGENT_OUTPUT_INVALID"
    MODEL_ERROR = "MODEL_ERROR"
