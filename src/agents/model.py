"""The model factory: the single seam where fake vs live is decided.

- MODEL_MODE=fake → `FakeLlm`, scripted per agent, no key, no network.
- MODEL_MODE=live → `AGENT_MODEL`:
    - names starting with `gemini` go to ADK's native Gemini integration
      (GOOGLE_API_KEY / GEMINI_API_KEY);
    - anything else goes through ADK's LiteLLM connector, so
      `cohere_chat/command-a-plus-05-2026` (COHERE_API_KEY) or any other
      LiteLLM model string works without code changes.

`supports_native_output_schema()` is the capability check that keeps the live
path honest — see its docstring. Nothing else in the codebase may branch on
the provider.
"""

from __future__ import annotations

import os

from google.adk.models.base_llm import BaseLlm

from src.core.config import get_settings
from src.agents.fake_llm import FakeLlm


def _export_keys() -> None:
    """ADK and LiteLLM read credentials from the process environment; export
    what Settings loaded from the root .env, without overriding anything the
    user exported themselves."""
    settings = get_settings()
    if settings.google_api_key:
        os.environ.setdefault("GOOGLE_API_KEY", settings.google_api_key.get_secret_value())
    if settings.gemini_api_key:
        secret = settings.gemini_api_key.get_secret_value()
        os.environ.setdefault("GEMINI_API_KEY", secret)
        os.environ.setdefault("GOOGLE_API_KEY", secret)
    if settings.cohere_api_key:
        os.environ.setdefault("COHERE_API_KEY", settings.cohere_api_key.get_secret_value())


def _is_litellm_model() -> bool:
    settings = get_settings()
    return settings.model_mode == "live" and not settings.agent_model.startswith("gemini")


def supports_native_output_schema() -> bool:
    """Whether the configured model can enforce a response schema itself.

    ADK forwards an agent's `output_schema` to LiteLLM as OpenAI-style
    `response_format={"type": "json_schema", ...}`. Cohere's chat API does not
    accept `response_format` at all, so LiteLLM raises `UnsupportedParamsError`
    before it even issues the HTTP request — every call, not occasionally.

    So for a LiteLLM model the schema is not attached at all, and
    `runner.run_agent` is the single place output is enforced (which is the
    contract this codebase already declares). Gemini and the FakeLlm enforce
    it natively, so they keep the schema and get both.
    """
    return not _is_litellm_model()


def build_model(agent_name: str) -> BaseLlm | str:
    settings = get_settings()
    if settings.model_mode == "fake":
        return FakeLlm(agent_name=agent_name)

    _export_keys()
    if settings.agent_model.startswith("gemini"):
        return settings.agent_model

    from google.adk.models.lite_llm import LiteLlm

    return LiteLlm(
        model=settings.agent_model,
        # Grounding and classification, not prose invention: keep it cold.
        temperature=settings.agent_temperature,
        max_tokens=settings.agent_max_output_tokens,
        # Fail the call before the Temporal activity's own timeout, so a slow
        # provider produces a clean retry instead of a killed activity.
        timeout=settings.agent_timeout_seconds,
        # Defence in depth: any parameter this provider does not support is
        # dropped rather than raised. `supports_native_output_schema` already
        # keeps the response schema off this path; this covers the rest.
        drop_params=True,
    )
