"""Expected failures, named so call sites can react without string matching.

The split that matters for the agent pipeline is transient vs permanent, and
`agents/runner.py` is where a provider failure is classified into one of them:

- `ModelTransientError` — rate limit, connection failure, provider timeout.
  The same call may succeed later, so it propagates to Temporal's per-activity
  RetryPolicy, and the trace says "provider unavailable" rather than blaming
  the model's output.
- `AgentOutputInvalidError` — the output contract was broken twice (the runner
  already retried once with a correction). Listed as non-retryable in the
  workflow: a broken contract is a human's problem, not something to hammer.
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
