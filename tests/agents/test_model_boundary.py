"""The model seam: which model gets built, and what the agents are given.

These are the assertions that keep the live path from silently regressing.
The important one is `test_litellm_model_gets_no_output_schema`: ADK forwards
an agent's output_schema to LiteLLM as `response_format`, which Cohere's chat
API rejects outright — every call, before any HTTP request. If that gate ever
comes off, live mode breaks completely rather than subtly.
"""

import pytest

from src.agents.definitions import build_agent
from src.agents.fake_llm import FakeLlm
from src.agents.model import build_model, supports_native_output_schema
from src.agents.runner import _extract_json
from src.core.config import get_settings


@pytest.fixture
def live_cohere(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    monkeypatch.setenv("AGENT_MODEL", "cohere_chat/command-a-plus-05-2026")
    monkeypatch.setenv("COHERE_API_KEY", "test-key-not-used")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def live_gemini(monkeypatch):
    monkeypatch.setenv("MODEL_MODE", "live")
    monkeypatch.setenv("AGENT_MODEL", "gemini-2.5-flash")
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key-not-used")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# ------------------------------------------------------------ model building


def test_fake_mode_builds_a_per_agent_fake_model():
    model = build_model("review")
    assert isinstance(model, FakeLlm)
    assert model.agent_name == "review"


def test_gemini_is_passed_through_natively(live_gemini):
    """A gemini name goes to ADK's own integration, not through LiteLLM."""
    assert build_model("review") == "gemini-2.5-flash"


def test_any_other_model_goes_through_litellm_with_bounded_parameters(live_cohere):
    from google.adk.models.lite_llm import LiteLlm

    model = build_model("review")

    assert isinstance(model, LiteLlm)
    assert model.model == "cohere_chat/command-a-plus-05-2026"
    args = model._additional_args
    assert args["drop_params"] is True
    assert args["max_tokens"] == get_settings().agent_max_output_tokens
    assert args["temperature"] == get_settings().agent_temperature
    # The call must give up before the activity timeout, so Temporal sees a
    # clean failure it can retry rather than a killed activity.
    from src.temporal.workflows import AGENT_TIMEOUT

    assert args["timeout"] < AGENT_TIMEOUT.total_seconds()


# ------------------------------------------------------- the capability gate


def test_fake_and_gemini_enforce_the_schema_natively(live_gemini):
    assert supports_native_output_schema() is True


def test_litellm_models_do_not(live_cohere):
    assert supports_native_output_schema() is False


def test_litellm_model_gets_no_output_schema(live_cohere):
    """Attaching it would make ADK send `response_format` to a provider that
    rejects the parameter — the runner validates instead."""
    agent = build_agent("review", "case-1", "run-1")
    assert agent.output_schema is None


def test_schema_capable_model_keeps_its_output_schema(live_gemini):
    from src.models.agent_outputs import ReviewVerdict

    agent = build_agent("review", "case-1", "run-1")
    assert agent.output_schema is ReviewVerdict


def test_tool_agents_carry_their_db_backed_tools_in_every_mode(live_cohere):
    context = build_agent("reservation_context", "case-1", "run-1")
    policy = build_agent("policy", "case-1", "run-1")

    assert [f.__name__ for f in context.tools] == ["get_reservation_context"]
    assert [f.__name__ for f in policy.tools] == ["get_property_policies"]
    # Tool agents never get a schema; they are validated in the runner.
    assert context.output_schema is None and policy.output_schema is None


def test_unknown_agent_is_rejected():
    with pytest.raises(ValueError, match="unknown agent"):
        build_agent("nope", "case-1", "run-1")


# ------------------------------------------------------- JSON extraction


@pytest.mark.parametrize(
    "raw",
    [
        '{"a": 1}',
        '  {"a": 1}  ',
        '```json\n{"a": 1}\n```',
        '```\n{"a": 1}\n```',
        'Here is the JSON you asked for:\n{"a": 1}',
        '{"a": 1}\nLet me know if you need anything else.',
        '```json\n{"a": 1}',  # unterminated fence
    ],
)
def test_json_is_recovered_from_whatever_the_model_wrapped_it_in(raw):
    """Strict about contents, tolerant about packaging: a model with no
    enforceable response schema adds fences and pleasantries."""
    import json

    assert json.loads(_extract_json(raw)) == {"a": 1}


def test_nested_objects_survive_extraction():
    import json

    raw = 'Sure!\n```json\n{"a": {"b": [1, 2]}, "c": "}"}\n```\nDone.'
    assert json.loads(_extract_json(raw)) == {"a": {"b": [1, 2]}, "c": "}"}
