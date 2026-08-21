from fastapi import APIRouter, Request

from src.core.config import get_settings
from src.enums.response_signal import ResponseSignal
from src.models.health import HealthResponse

base_router = APIRouter(tags=["health"])


@base_router.get("/health", response_model=HealthResponse)
def health_check(request: Request) -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        signal=ResponseSignal.SERVICE_HEALTHY,
        status="ok",
        app_version=settings.app_version,
        model_mode=settings.model_mode,
        agent_model=settings.agent_model if settings.model_mode == "live" else "fake",
        # Set by the lifespan; absent means the connection attempt failed or
        # has not happened. Health stays 200 either way — Temporal being down
        # degrades ingestion, it does not make the API unhealthy.
        temporal_connected=getattr(request.app.state, "temporal_connected", False),
    )
