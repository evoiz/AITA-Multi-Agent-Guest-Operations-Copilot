from fastapi import APIRouter

from src.core.config import get_settings
from src.enums.response_signal import ResponseSignal
from src.models.health import HealthResponse

base_router = APIRouter(tags=["health"])


@base_router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        signal=ResponseSignal.SERVICE_HEALTHY,
        status="ok",
        app_version=settings.app_version,
        llm_provider=settings.llm_provider,
    )
