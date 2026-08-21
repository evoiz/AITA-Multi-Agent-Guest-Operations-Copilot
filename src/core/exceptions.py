"""Expected failures, named so call sites can react without string matching.

The split that matters for the agent pipeline is transient vs permanent:
`ModelTransientError` means the same call may succeed later, so it propagates
to whatever owns the retry policy (Temporal's per-activity RetryPolicy).
`AgentOutputInvalidError` is permanent for that attempt's output contract —
retrying the activity gets a fresh generation, but the workflow marks it
non-retryable after Temporal's attempts are exhausted.
"""

from src.enums.response_signal import ResponseSignal


class ApplicationError(Exception):
    """Base class for expected application errors."""

    signal: ResponseSignal = ResponseSignal.INTERNAL_ERROR


# ------------------------------------------------------------------- domain


class CaseNotFoundError(ApplicationError):
    signal = ResponseSignal.CASE_NOT_FOUND


class ReservationNotFoundError(ApplicationError):
    signal = ResponseSignal.RESERVATION_NOT_FOUND


class InvalidCaseStateError(ApplicationError):
    """The requested transition is not legal from the case's current status
    (e.g. approving a case that is not awaiting approval)."""

    signal = ResponseSignal.INVALID_CASE_STATE


class WorkflowUnavailableError(ApplicationError):
    """Temporal could not be reached; the case cannot be started or signalled."""

    signal = ResponseSignal.WORKFLOW_UNAVAILABLE


# ------------------------------------------------------------------- agents


class AgentOutputInvalidError(ApplicationError):
    """The model's output failed Pydantic validation. Never used as data —
    structured outputs are validated before anything downstream sees them."""

    signal = ResponseSignal.AGENT_OUTPUT_INVALID


class ModelError(ApplicationError):
    """Base class for model-boundary failures."""

    signal = ResponseSignal.MODEL_ERROR


class ModelTransientError(ModelError):
    """Worth retrying: rate limit, connection failure, provider 5xx."""
