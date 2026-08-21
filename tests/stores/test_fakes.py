import pytest

from src.core.exceptions import ProviderRateLimitError
from src.stores.llm.protocols import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    StreamingLLMClient,
)
from src.testing.fakes import FakeLLMProvider


def test_fake_satisfies_both_client_protocols() -> None:
    provider = FakeLLMProvider()

    assert isinstance(provider, LLMClient)
    assert isinstance(provider, StreamingLLMClient)


def test_fake_returns_queued_responses_in_order() -> None:
    provider = FakeLLMProvider(
        responses=[LLMResponse(data={"step": 1}), LLMResponse(data={"step": 2})]
    )

    first = provider.complete(LLMRequest.single("a"))
    second = provider.complete(LLMRequest.single("b"))

    assert (first.data, second.data) == ({"step": 1}, {"step": 2})
    assert [r.messages[0].content for r in provider.requests] == ["a", "b"]


def test_queued_exceptions_are_raised() -> None:
    provider = FakeLLMProvider(responses=[ProviderRateLimitError("slow down")])

    with pytest.raises(ProviderRateLimitError):
        provider.complete(LLMRequest.single("a"))
