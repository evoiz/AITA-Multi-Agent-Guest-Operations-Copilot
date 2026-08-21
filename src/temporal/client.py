"""Temporal client for the API process.

One cached client per process; the FastAPI lifespan probes it once so /health
can report connectivity, and the routes fetch it per call. All temporalio
imports stay inside functions so importing this module never drags the SDK
into contexts that do not need it (tests with a fake client, tooling).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.core.config import get_settings
from src.core.exceptions import WorkflowUnavailableError
from src.core.logger import get_logger

if TYPE_CHECKING:
    from temporalio.client import Client

logger = get_logger(__name__)

_client: "Client | None" = None


async def get_temporal_client() -> "Client":
    """Connect on first use and cache. Raises WorkflowUnavailableError when
    the server cannot be reached, which the API maps to a 503."""
    global _client
    if _client is None:
        from temporalio.client import Client
        from temporalio.contrib.pydantic import pydantic_data_converter

        settings = get_settings()
        try:
            _client = await Client.connect(
                settings.temporal_address,
                namespace=settings.temporal_namespace,
                data_converter=pydantic_data_converter,
            )
        except Exception as error:  # RuntimeError from the bridge on refusal
            raise WorkflowUnavailableError(
                f"cannot reach Temporal at {settings.temporal_address}: {error}"
            ) from error
    return _client


async def try_connect() -> bool:
    """Boot-time probe: True when Temporal answered, False otherwise."""
    try:
        await get_temporal_client()
        return True
    except WorkflowUnavailableError:
        return False


def reset_client() -> None:
    """For tests: drop the cached client."""
    global _client
    _client = None
