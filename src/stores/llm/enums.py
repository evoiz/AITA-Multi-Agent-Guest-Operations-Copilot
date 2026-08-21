from enum import Enum


class LLMProviderName(str, Enum):
    """Providers that ship with the project.

    A convenience for call sites and for validating `LLM_PROVIDER`, not a
    closed set: the factory accepts any registered name, so a provider added
    with `@register_provider` works without touching this enum.
    """

    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GEMINI = "gemini"
