"""The Temporal worker process.

    python -m src.temporal.worker

Connects to the dev server (`temporal server start-dev`), registers the
guest-message workflow and all activities, and runs until interrupted.
"""

from __future__ import annotations

import asyncio

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.worker import Worker

from src.core.config import get_settings
from src.core.logger import configure_logging, get_logger
from src.temporal.activities import ALL_ACTIVITIES
from src.temporal.workflows import GuestMessageWorkflow

logger = get_logger(__name__)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)

    client = await Client.connect(
        settings.temporal_address,
        namespace=settings.temporal_namespace,
        data_converter=pydantic_data_converter,
    )
    worker = Worker(
        client,
        task_queue=settings.temporal_task_queue,
        workflows=[GuestMessageWorkflow],
        activities=ALL_ACTIVITIES,
    )
    logger.info(
        "worker started: queue=%s temporal=%s model_mode=%s",
        settings.temporal_task_queue,
        settings.temporal_address,
        settings.model_mode,
    )
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
