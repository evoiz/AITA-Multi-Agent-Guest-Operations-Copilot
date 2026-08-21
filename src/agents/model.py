"""The model factory: the single seam where fake vs live is decided.

- MODEL_MODE=fake → `FakeLlm`, scripted per agent, no key, no network.
- MODEL_MODE=live → `AGENT_MODEL`:
    - names starting with `gemini` go to ADK's native Gemini integration
      (GOOGLE_API_KEY / GEMINI_API_KEY);
    - anything else goes through ADK's LiteLLM connector, so
      `cohere/command-a-03-2025` (COHERE_API_KEY) or any other LiteLLM model
      string works without code changes.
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


def build_model(agent_name: str) -> BaseLlm | str:
    settings = get_settings()
    if settings.model_mode == "fake":
        return FakeLlm(agent_name=agent_name)

    _export_keys()
    if settings.agent_model.startswith("gemini"):
        return settings.agent_model

    from google.adk.models.lite_llm import LiteLlm

    return LiteLlm(model=settings.agent_model)
