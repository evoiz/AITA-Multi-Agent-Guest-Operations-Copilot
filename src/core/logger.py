"""Logging with a case-id correlation field.

Any code that works on a case calls `bind_case_id(case_id)`; every log line
emitted afterwards on that context (request handler, Temporal activity,
agent tool) carries `case=<id>`, so one grep reconstructs a case's story
across API, worker, and agent boundaries.
"""

import logging
from contextvars import ContextVar

_case_id: ContextVar[str | None] = ContextVar("case_id", default=None)


def bind_case_id(case_id: str | None) -> None:
    _case_id.set(case_id)


class _CaseIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.case = _case_id.get() or "-"
        return True


def configure_logging(log_level: str) -> None:
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s | %(levelname)s | case=%(case)s | %(name)s | %(message)s",
    )
    for handler in logging.getLogger().handlers:
        handler.addFilter(_CaseIdFilter())


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    # The filter lives on the root handlers, but standalone scripts and tests
    # may log before configure_logging ran; make the field safe everywhere.
    if not any(isinstance(f, _CaseIdFilter) for f in logger.filters):
        logger.addFilter(_CaseIdFilter())
    return logger
