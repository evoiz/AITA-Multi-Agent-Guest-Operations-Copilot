import logging

from src.core.config import Settings, get_settings
from src.core.logger import get_logger


class BaseController:
    """Shared plumbing for controllers: settings and a named logger.

    Controllers hold the use-case logic. Routes translate HTTP to a controller
    call and back; nothing in a controller should import `fastapi`, which is
    what keeps the logic testable without a client.
    """

    def __init__(self) -> None:
        self.app_settings: Settings = get_settings()
        self.logger: logging.Logger = get_logger(self.__class__.__name__)
