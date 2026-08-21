"""One entry point for executing an agent: `run_agent`.

Every call:
1. opens an `agent_runs` row (the trace anchor for this attempt),
2. builds a fresh agent + Runner + in-memory session — no ADK state survives
   between calls, which is what keeps Temporal activity retries safe,
3. streams the ADK events, recording llm_call/llm_response events,
4. validates the final text against the agent's Pydantic output model and
   raises `AgentOutputInvalidError` on any mismatch — the model's output is
   never used unvalidated.

Transient model failures (network, rate limits, timeouts) propagate as-is so
Temporal's RetryPolicy owns retries; only a validated-output contract breach
becomes the non-retryable AgentOutputInvalidError.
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
from src.core.exceptions import AgentOutputInvalidError
from src.core.logger import bind_case_id, get_logger
from src.models.agent_outputs import OUTPUT_MODELS
from src.stores.database.repositories import TraceRepository
from src.stores.database.session import session_scope

logger = get_logger(__name__)

APP_NAME = "aita-guest-ops"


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
        final_text = await _execute(agent_name, case_id, run_id, payload)
        validated = output_model.model_validate_json(final_text)
    except (ValidationError, json.JSONDecodeError, AgentOutputInvalidError) as error:
        _finish(run_id, case_id, "failed", error=f"invalid output: {error}",
                event=("validation_error", {"error": str(error)}))
        raise AgentOutputInvalidError(
            f"agent {agent_name} returned output that failed validation"
        ) from error
    except Exception as error:
        _finish(run_id, case_id, "failed", error=str(error))
        raise

    output = validated.model_dump()
    _finish(run_id, case_id, "succeeded", output=output,
            event=("llm_response", {"output": output}))
    logger.info("agent %s succeeded (run %s)", agent_name, run_id)
    return output


async def _execute(agent_name: str, case_id: str, run_id: str, payload: dict) -> str:
    agent = build_agent(agent_name, case_id, run_id)
    runner = Runner(
        app_name=APP_NAME,
        agent=agent,
        session_service=InMemorySessionService(),
    )
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id="pipeline", session_id=str(uuid4())
    )
    message = types.Content(
        role="user", parts=[types.Part(text=json.dumps(payload, ensure_ascii=False))]
    )
    with session_scope() as db:
        TraceRepository(db).add_event(
            run_id, case_id, "llm_call", {"agent": agent_name, "payload": payload}
        )

    final_text: str | None = None
    async for event in runner.run_async(
        user_id="pipeline", session_id=session.id, new_message=message
    ):
        if event.is_final_response() and event.content and event.content.parts:
            text = "".join(p.text for p in event.content.parts if p.text)
            if text.strip():
                final_text = text

    if final_text is None:
        raise AgentOutputInvalidError(f"agent {agent_name} produced no final text")
    return _strip_fences(final_text)


def _strip_fences(text: str) -> str:
    """Live models occasionally wrap JSON in markdown fences."""
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[-1]
        if stripped.endswith("```"):
            stripped = stripped[: -len("```")]
    return stripped.strip()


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
