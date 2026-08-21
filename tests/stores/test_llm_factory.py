import pytest

from src.core.config import Settings
from src.core.exceptions import UnknownProviderError
from src.stores.llm.base import BaseLLMProvider
from src.stores.llm.factory import (
    LLMProviderFactory,
    register_provider,
    unregister_provider,
)
from src.stores.llm.protocols import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    StreamingLLMClient,
)


class StubProvider(BaseLLMProvider):
    name = "stub"
    package_name = "stub_sdk"
    api_key_setting = "llm_api_key"
    default_model_id = "stub-model"

    def _build_client(self):  # pragma: no cover - never reached in these tests
        raise AssertionError("the client must not be built eagerly")

    def _complete(self, request: LLMRequest) -> LLMResponse:
        return self.finalize(request, text=request.messages[-1].content)


@pytest.fixture
def registered_stub():
    register_provider(StubProvider)
    yield StubProvider
    unregister_provider(StubProvider.name)


def test_builtin_providers_are_listed() -> None:
    assert {"anthropic", "openai", "gemini"} <= set(LLMProviderFactory.available())


def test_unknown_provider_is_rejected() -> None:
    factory = LLMProviderFactory(settings=Settings(llm_provider="nope"))

    with pytest.raises(UnknownProviderError):
        factory.resolve()


def test_registered_provider_is_created_from_settings(registered_stub) -> None:
    settings = Settings(llm_provider="stub", llm_api_key="key")

    client = LLMProviderFactory(settings=settings).create()

    assert isinstance(client, registered_stub)
    assert isinstance(client, LLMClient)
    assert client.model_id == "stub-model"


def test_a_non_streaming_provider_is_not_a_streaming_client(registered_stub) -> None:
    """The narrower protocol is what a streaming call site should require."""
    client = LLMProviderFactory(
        settings=Settings(llm_provider="stub", llm_api_key="key")
    ).create()

    assert not isinstance(client, StreamingLLMClient)


def test_explicit_provider_overrides_settings(registered_stub) -> None:
    settings = Settings(llm_provider="anthropic", llm_api_key="key")

    assert (
        LLMProviderFactory(settings=settings).resolve("stub") is registered_stub
    )


def test_resolve_does_not_construct_the_provider(registered_stub) -> None:
    """Startup validation must not need credentials or a network call."""
    settings = Settings(llm_provider="stub")  # deliberately no API key

    assert LLMProviderFactory(settings=settings).resolve() is registered_stub


def test_builtin_providers_import_lazily() -> None:
    """Resolving one vendor must not import another vendor's module."""
    import sys

    for name in ("anthropic", "openai", "gemini"):
        module = f"src.stores.llm.providers.{name}_provider"
        sys.modules.pop(module, None)

    LLMProviderFactory(settings=Settings(llm_provider="anthropic")).resolve()

    assert "src.stores.llm.providers.anthropic_provider" in sys.modules
    assert "src.stores.llm.providers.openai_provider" not in sys.modules
