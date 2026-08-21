"""Generation-provider selection: one name in, one `LLMClient` out.

The lazy-import and open-registry mechanics live in `stores/registry.py`; this
module supplies the built-in names and the boundary's public surface.
"""

from __future__ import annotations

from functools import lru_cache

from src.core.config import Settings, get_settings
from src.stores.llm.base import BaseLLMProvider
from src.stores.llm.enums import LLMProviderName
from src.stores.llm.protocols import LLMClient
from src.stores.registry import ProviderRegistry

LLM_PROVIDERS = ProviderRegistry(
    "LLM",
    {
        LLMProviderName.ANTHROPIC.value: (
            "src.stores.llm.providers.anthropic_provider:AnthropicProvider"
        ),
        LLMProviderName.OPENAI.value: (
            "src.stores.llm.providers.openai_provider:OpenAIProvider"
        ),
        LLMProviderName.GEMINI.value: (
            "src.stores.llm.providers.gemini_provider:GeminiProvider"
        ),
    },
)


def register_provider(provider_class: type) -> type:
    """Register a generation provider. Usable as a decorator.

        @register_provider
        class BedrockProvider(BaseLLMProvider):
            name = "bedrock"
            ...
    """
    return LLM_PROVIDERS.register(provider_class)


def unregister_provider(name: str) -> None:
    """Drop a registration. Mainly for test teardown."""
    LLM_PROVIDERS.unregister(name)


class LLMProviderFactory:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def create(self, provider: str | LLMProviderName | None = None) -> LLMClient:
        """Build a client for `provider`, or for the configured default."""
        return self.resolve(provider)(settings=self.settings)

    def resolve(
        self, provider: str | LLMProviderName | None = None
    ) -> type[BaseLLMProvider]:
        """Look up the provider class without constructing it.

        Separate from `create` so startup can verify that the configured
        provider exists and its SDK is installed, without needing credentials.
        """
        return LLM_PROVIDERS.resolve(self._normalize(provider))

    def _normalize(self, provider: str | LLMProviderName | None) -> str:
        value = provider if provider is not None else self.settings.llm_provider
        if isinstance(value, LLMProviderName):
            return value.value
        return str(value).strip().lower()

    @staticmethod
    def available() -> list[str]:
        return LLM_PROVIDERS.available()


@lru_cache
def get_llm_client(provider: str | None = None) -> LLMClient:
    """Process-wide client, cached like `get_settings()`.

    Vendor clients hold connection pools; rebuilding one per request throws
    that away. The cache is keyed by name, so a router can hold several at
    once:

        fast = get_llm_client("gemini")   # cheap classification
        deep = get_llm_client()           # configured default for hard work

    Use `LLMProviderFactory(settings=...).create()` when a call site needs its
    own instance — different settings, a test double, a sub-agent.
    """
    return LLMProviderFactory().create(provider)
