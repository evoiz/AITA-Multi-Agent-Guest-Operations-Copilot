from enum import Enum


class ResponseSignal(str, Enum):
    """Stable, machine-readable outcome codes for API responses.

    Clients branch on these instead of on prose, so error copy can change
    without breaking anyone.
    """

    SERVICE_HEALTHY = "SERVICE_HEALTHY"
    INTERNAL_ERROR = "INTERNAL_ERROR"

    PROVIDER_ERROR = "PROVIDER_ERROR"
    PROVIDER_NOT_CONFIGURED = "PROVIDER_NOT_CONFIGURED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_CAPABILITY_UNSUPPORTED = "PROVIDER_CAPABILITY_UNSUPPORTED"
