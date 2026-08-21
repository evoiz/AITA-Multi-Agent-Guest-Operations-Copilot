"""One entry point for executing an agent: `run_agent`.

Every call:
1. opens an `agent_runs` row (the trace anchor for this attempt),
2. builds a fresh agent + Runner + in-memory session — no ADK state survives
   between calls, which is what keeps Temporal activity retries safe,
3. streams the ADK events, recording llm_call/llm_response events,
4. validates the final text against the agent's Pydantic output model and
   raises `AgentOutputInvalidError` on any mismatch — the model's output is
   never used unvalidated.

Two things exist for the live path specifically. A model that cannot be given
a response schema (Cohere — see `model.supports_native_output_schema`) will
occasionally wrap its JSON in prose or a markdown fence, so `_extract_json`
is tolerant about the packaging while staying strict about the contents. And
because a live model is stochastic, one **repair attempt** is made with an
explicit correction before the output contract is declared broken.

Transient provider failures (rate limit, connection, timeout) are re-raised as
`ModelTransientError` so the trace says "provider unavailable" rather than
"bad output", and so Temporal's RetryPolicy owns the retry. Only a contract
breach becomes the non-retryable `AgentOutputInvalidError`.
"""

from __future__ import annotations

import json
from uuid import uuid4

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel, ValidationError

from src.agents.definitions import build_agent
from src.core.config import get_settings
from src.core.exceptions import AgentOutputInvalidError, ModelTransientError
from src.core.logger import bind_case_id, get_logger
from src.models.agent_outputs import OUTPUT_MODELS
from src.stores.database.repositories import TraceRepository
from src.stores.database.session import session_scope

logger = get_logger(__name__)

APP_NAME = "aita-guest-ops"

REPAIR_PROMPT = (
    "Your previous reply was not valid JSON for the required schema: {error}\n"
    "Reply again with ONLY the JSON object — no explanation, no markdown "
    "fence, and no keys outside the schema."
)

TRANSIENT_ERROR_NAMES = {
    "RateLimitError",
    "APIConnectionError",
    "ServiceUnavailableError",
    "InternalServerError",
    "Timeout",
    "APITimeoutError",
    "ContextWindowExceededError",
}
"""litellm/ADK error class names worth retrying. Matched by name so this
module never imports a vendor SDK just to catch it."""


def _classify(error: Exception) -> Exception:
    """Turn a provider failure into a named domain error, leaving anything
    unrecognised exactly as it was."""
    module = type(error).__module__ or ""
    if "litellm" in module or "google" in module:
        if type(error).__name__ in TRANSIENT_ERROR_NAMES:
            return ModelTransientError(f"{type(error).__name__}: {error}")
    if isinstance(error, TimeoutError):
        return ModelTransientError(str(error))
    return error


async def run_agent(agent_name: str, case_id: str, payload: dict) -> dict:
    """Run one agent over a JSON payload; return its validated output dict."""
    bind_case_id(case_id)
    settings = get_settings()
    output_model: type[BaseModel] = OUTPUT_MODELS[agent_name]

    with session_scope() as session:
        run = TraceRepository(session).start_run(
            case_id, agent_name, settings.model_mode, payload
        )
        run_id = run.id

    logger.info("agent %s starting (run %s)", agent_name, run_id)
    try:
        validated = await _generate_validated(
            agent_name, case_id, run_id, payload, output_model
        )
    except AgentOutputInvalidError as error:
        _finish(run_id, case_id, "failed", error=f"invalid output: {error}")
        raise
    except Exception as error:
        classified = _classify(error)
        _finish(run_id, case_id, "failed", error=str(classified))
        raise classified from error

    output = validated.model_dump()
    _finish(run_id, case_id, "succeeded", output=output,
            event=("llm_response", {"output": output}))
    logger.info("agent %s succeeded (run %s)", agent_name, run_id)
    return output


async def _generate_validated(
    agent_name: str,
    case_id: str,
    run_id: str,
    payload: dict,
    output_model: type[BaseModel],
) -> BaseModel:
    """Generate, validate, and on a contract breach retry exactly once with a
    correction. Raises AgentOutputInvalidError when both attempts fail."""
    correction: str | None = None
    last_error: Exception | None = None

    for attempt in (1, 2):
        text = ""
        try:
            # `_execute` is inside the try because a schema-capable model has
            # ADK validate the output mid-flow: that failure must reach the
            # repair path too, not escape as a raw ValidationError.
            text = await _execute(agent_name, case_id, run_id, payload, correction)
            return output_model.model_validate_json(_extract_json(text))
        except (ValidationError, ValueError) as error:
            last_error = error
            _record_event(
                run_id,
                case_id,
                "validation_error",
                {"attempt": attempt, "error": str(error)[:1000], "raw": text[:2000]},
            )
            logger.warning(
                "agent %s attempt %d produced invalid output: %s",
                agent_name,
                attempt,
                str(error)[:200],
            )
            correction = REPAIR_PROMPT.format(error=str(error)[:500])

    raise AgentOutputInvalidError(
        f"agent {agent_name} returned output that failed validation twice: {last_error}"
    )


async def _execute(
    agent_name: str,
    case_id: str,
    run_id: str,
    payload: dict,
    correction: str | None = None,
) -> str:
    """One ADK invocation. `correction` appends a repair instruction to the
    user turn; a fresh session each time keeps attempts independent."""
    agent = build_agent(agent_name, case_id, run_id)
    runner = Runner(
        app_name=APP_NAME,
        agent=agent,
        session_service=InMemorySessionService(),
    )
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id="pipeline", session_id=str(uuid4())
    )
    text = json.dumps(payload, ensure_ascii=False)
    if correction:
        text = f"{text}\n\n{correction}"
    message = types.Content(role="user", parts=[types.Part(text=text)])

    _record_event(
        run_id,
        case_id,
        "llm_call",
        {"agent": agent_name, "payload": payload, "repair": bool(correction)},
    )

    final_text: str | None = None
    async for event in runner.run_async(
        user_id="pipeline", session_id=session.id, new_message=message
    ):
        if event.is_final_response() and event.content and event.content.parts:
            chunk = "".join(p.text for p in event.content.parts if p.text)
            if chunk.strip():
                final_text = chunk

    if final_text is None:
        raise ValueError(f"agent {agent_name} produced no final text")
    return final_text


def _extract_json(text: str) -> str:
    """Pull the JSON object out of a model reply.

    Strict about the contents (the caller validates against the schema),
    tolerant about the packaging: a model with no enforceable response schema
    may return a markdown fence or a sentence of preamble.
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[-1] if "\n" in stripped else stripped[3:]
        fence = stripped.rfind("```")
        if fence != -1:
            stripped = stripped[:fence]
        stripped = stripped.strip()
    # A JSON object always spans the first `{` to the last `}`, so slicing to
    # them removes preamble and trailing pleasantries alike without touching
    # braces inside the object.
    start, end = stripped.find("{"), stripped.rfind("}")
    if start != -1 and end > start:
        stripped = stripped[start : end + 1]
    return stripped.strip()


def _record_event(run_id: str, case_id: str, event_type: str, payload: dict) -> None:
    with session_scope() as session:
        TraceRepository(session).add_event(run_id, case_id, event_type, payload)


def _finish(
    run_id: str,
    case_id: str,
    status: str,
    output: dict | None = None,
    error: str | None = None,
    event: tuple[str, dict] | None = None,
) -> None:
    with session_scope() as session:
        trace = TraceRepository(session)
        trace.finish_run(run_id, status, output=output, error=error)
        if event is not None:
            trace.add_event(run_id, case_id, event[0], event[1])
