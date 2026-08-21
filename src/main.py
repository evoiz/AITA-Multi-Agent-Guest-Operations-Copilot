"""Application wiring: logging, startup checks, routers, error translation."""

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from src.core.config import get_settings
from src.core.exceptions import ApplicationError
from src.core.logger import configure_logging, get_logger
from src.enums.response_signal import ResponseSignal
from src.routes.base import base_router

settings = get_settings()
configure_logging(log_level=settings.log_level)
logger = get_logger(__name__)

ERROR_STATUS_CODES: dict[ResponseSignal, int] = {
    ResponseSignal.CASE_NOT_FOUND: status.HTTP_404_NOT_FOUND,
    ResponseSignal.RESERVATION_NOT_FOUND: status.HTTP_404_NOT_FOUND,
    ResponseSignal.ENTITY_NOT_FOUND: status.HTTP_404_NOT_FOUND,
    ResponseSignal.INVALID_CASE_STATE: status.HTTP_409_CONFLICT,
    ResponseSignal.ENTITY_CONFLICT: status.HTTP_409_CONFLICT,
    ResponseSignal.IDENTITY_REQUIRED: status.HTTP_401_UNAUTHORIZED,
    ResponseSignal.IDENTITY_UNKNOWN: status.HTTP_401_UNAUTHORIZED,
    ResponseSignal.INVALID_CREDENTIALS: status.HTTP_401_UNAUTHORIZED,
    ResponseSignal.TOKEN_INVALID: status.HTTP_401_UNAUTHORIZED,
    ResponseSignal.PERMISSION_DENIED: status.HTTP_403_FORBIDDEN,
    ResponseSignal.WORKFLOW_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    ResponseSignal.AGENT_OUTPUT_INVALID: status.HTTP_502_BAD_GATEWAY,
    ResponseSignal.MODEL_ERROR: status.HTTP_502_BAD_GATEWAY,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Temporal is optional at boot: the read-side API works without it, and
    # ingestion reports WORKFLOW_UNAVAILABLE per-request if it stays down.
    from src.temporal.client import try_connect

    app.state.temporal_connected = await try_connect()
    if not app.state.temporal_connected:
        logger.warning(
            "Temporal is not reachable at %s — case ingestion will fail until it is",
            settings.temporal_address,
        )
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

# Only reached when the UI is served from a different origin. The dev server
# and the nginx image both proxy the API paths, so the default setup is
# same-origin and this middleware never fires.
if settings.cors_origins:
    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.exception_handler(ApplicationError)
async def handle_application_error(
    request: Request, error: ApplicationError
) -> JSONResponse:
    """One place where a domain failure becomes an HTTP response.

    Routes raise; they do not build error payloads. That keeps the status-code
    policy in a single table instead of scattered across endpoints.
    """
    status_code = ERROR_STATUS_CODES.get(
        error.signal, status.HTTP_500_INTERNAL_SERVER_ERROR
    )
    if status_code >= 500:
        logger.exception("Request failed", exc_info=error)
    return JSONResponse(
        status_code=status_code,
        content={"signal": error.signal.value, "detail": str(error)},
    )


app.include_router(base_router)

from src.routes.admin import admin_router  # noqa: E402  (import after app config)
from src.routes.auth import auth_router  # noqa: E402
from src.routes.cases import cases_router  # noqa: E402

app.include_router(auth_router)
app.include_router(cases_router)
app.include_router(admin_router)
