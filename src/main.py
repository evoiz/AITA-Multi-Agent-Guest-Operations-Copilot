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
from src.routes.chat import chat_router
from src.stores.llm.factory import LLMProviderFactory

settings = get_settings()
configure_logging(log_level=settings.log_level)
logger = get_logger(__name__)

ERROR_STATUS_CODES: dict[ResponseSignal, int] = {
    ResponseSignal.PROVIDER_NOT_CONFIGURED: status.HTTP_500_INTERNAL_SERVER_ERROR,
    ResponseSignal.PROVIDER_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    ResponseSignal.PROVIDER_CAPABILITY_UNSUPPORTED: status.HTTP_501_NOT_IMPLEMENTED,
    ResponseSignal.PROVIDER_ERROR: status.HTTP_502_BAD_GATEWAY,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Fail loudly at boot on a misspelled provider name or a missing SDK,
    # rather than on a client's first request. `resolve` looks the provider
    # class up without constructing it, so this needs no credentials and
    # opens no connection.
    llm = LLMProviderFactory().resolve()
    logger.info("LLM provider resolved", extra={"provider": llm.name})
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
app.include_router(chat_router)
