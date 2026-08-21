"""The contract every provider inherits, exercised without any vendor SDK."""

import pytest

from src.core.config import Settings
from src.core.exceptions import (
    ModelIdMissingError,
    ProviderAPIKeyMissingError,
    ProviderCapabilityError,
    ProviderConnectionError,
    ProviderNotInstalledError,
    ProviderRateLimitError,
)
from src.stores.llm.base import BaseLLMProvider, StreamingProvider
from src.stores.llm.protocols import (
    FinishReason,
    ImagePart,
    LLMRequest,
    LLMResponse,
    Message,
    Role,
    StreamingLLMClient,
    ToolSpec,
)


class VendorError(Exception):
    def __init__(self, status_code: int | None) -> None:
        super().__init__(f"vendor said {status_code}")
        self.status_code = status_code


class ExplodingProvider(BaseLLMProvider):
    name = "exploding"
    package_name = "nonexistent_sdk"
    api_key_setting = "llm_api_key"
    default_model_id = "model"

    def __init__(self, settings=None, status_code: int | None = 500) -> None:
        super().__init__(settings=settings)
        self.forced_status = status_code

    def _build_client(self):
        return object()

    def _complete(self, request: LLMRequest) -> LLMResponse:
        raise VendorError(self.forced_status)


@pytest.fixture
def configured() -> Settings:
    return Settings(llm_api_key="key", llm_model_id="model")


# ------------------------------------------------------------ error contract


def test_rate_limits_are_raised_for_the_retry_policy(configured) -> None:
    provider = ExplodingProvider(settings=configured, status_code=429)

    with pytest.raises(ProviderRateLimitError):
        provider.complete(LLMRequest.single("hi"))


@pytest.mark.parametrize("status_code", [None, 408, 500, 503])
def test_transient_failures_are_raised(configured, status_code) -> None:
    provider = ExplodingProvider(settings=configured, status_code=status_code)

    with pytest.raises(ProviderConnectionError):
        provider.complete(LLMRequest.single("hi"))


def test_permanent_failures_are_returned_not_raised(configured) -> None:
    """A rejected request fails one call, not the whole job."""
    provider = ExplodingProvider(settings=configured, status_code=400)

    response = provider.complete(LLMRequest.single("hi"))

    assert not response.ok
    assert "400" in (response.error or "")
    assert response.finish_reason is FinishReason.ERROR


# -------------------------------------------------------------- capabilities


def test_a_non_streaming_provider_has_no_stream_method(configured) -> None:
    """`StreamingLLMClient` is a runtime-checkable Protocol, and those check
    only that an attribute exists. A base-class `stream()` that raised
    "unsupported" would make every provider pass the isinstance check, so the
    method exists only on `StreamingProvider` subclasses."""
    provider = ExplodingProvider(settings=configured)

    assert not isinstance(provider, StreamingLLMClient)
    assert not hasattr(provider, "stream")
    assert provider.supports_streaming is False


def test_a_streaming_provider_reports_transient_failures(configured) -> None:
    """Streaming keeps the same error contract as `complete()`: retryable
    failures are raised, not buried in a chunk."""

    class Streaming(StreamingProvider, ExplodingProvider):
        name = "streaming-exploding"

        def _stream(self, request):
            raise VendorError(503)
            yield  # pragma: no cover - unreachable, marks this a generator

    provider = Streaming(settings=configured)

    assert isinstance(provider, StreamingLLMClient)
    with pytest.raises(ProviderConnectionError):
        list(provider.stream(LLMRequest.single("hi")))


def test_a_streaming_provider_returns_permanent_failures_in_the_last_chunk(
    configured,
) -> None:
    class Streaming(StreamingProvider, ExplodingProvider):
        name = "streaming-rejected"

        def _stream(self, request):
            raise VendorError(400)
            yield  # pragma: no cover - unreachable, marks this a generator

    chunks = list(Streaming(settings=configured).stream(LLMRequest.single("hi")))

    assert len(chunks) == 1
    assert chunks[0].done
    assert not chunks[0].response.ok


def test_tools_are_refused_when_unsupported(configured) -> None:
    class NoTools(ExplodingProvider):
        name = "no-tools"
        supports_tools = False

    request = LLMRequest.single("hi", tools=[ToolSpec(name="search")])

    with pytest.raises(ProviderCapabilityError):
        NoTools(settings=configured).complete(request)


def test_images_are_refused_when_unsupported(configured) -> None:
    class NoVision(ExplodingProvider):
        name = "no-vision"
        supports_images = False

    request = LLMRequest.single("hi", images=[ImagePart(data=b"x")])

    with pytest.raises(ProviderCapabilityError):
        NoVision(settings=configured).complete(request)


# --------------------------------------------------------------- config


def test_missing_api_key_is_rejected_at_construction() -> None:
    with pytest.raises(ProviderAPIKeyMissingError):
        ExplodingProvider(settings=Settings(llm_api_key=None, llm_model_id="m"))


def test_model_id_is_required_when_the_provider_has_no_default() -> None:
    class NoDefault(ExplodingProvider):
        name = "no-default"
        default_model_id = None

    with pytest.raises(ModelIdMissingError):
        NoDefault(settings=Settings(llm_api_key="key", llm_model_id=None))


def test_a_missing_sdk_stays_a_configuration_error(configured) -> None:
    """Wrapping it as a client error would swap PROVIDER_NOT_CONFIGURED for
    PROVIDER_ERROR and send the reader looking for a network fault."""

    class Uninstalled(ExplodingProvider):
        name = "uninstalled"
        package_name = "definitely_not_installed_sdk"
        pip_name = "definitely-not-installed"

        def _build_client(self):
            return self.import_sdk()

    provider = Uninstalled(settings=configured)

    with pytest.raises(ProviderNotInstalledError) as caught:
        provider.client

    # The message names the distribution, not the import path.
    assert "definitely-not-installed" in str(caught.value)


# ------------------------------------------------------------------ helpers


def test_system_turns_are_pulled_out_of_the_conversation(configured) -> None:
    """Callers may append a system message instead of setting `system`;
    vendors want the two merged and separated."""
    request = LLMRequest(
        system="Be terse.",
        messages=[
            Message(role=Role.SYSTEM, content="Answer in French."),
            Message.user("Hello"),
        ],
    )

    system, conversation = ExplodingProvider.split_system(request)

    assert system == "Be terse.\n\nAnswer in French."
    assert [message.role for message in conversation] == [Role.USER]


@pytest.mark.parametrize(
    ("text", "expected"),
    [('{"a": 1}', {"a": 1}), ('```json\n{"a": 1}\n```', {"a": 1})],
)
def test_fenced_json_is_still_parsed(configured, text, expected) -> None:
    """Some models wrap schema-constrained replies in a markdown fence."""
    provider = ExplodingProvider(settings=configured)

    data, error = provider.parse_json(text)

    assert error is None
    assert data == expected


@pytest.mark.parametrize("text", ["", "   ", "not json", "[1, 2]"])
def test_unusable_replies_report_an_error(configured, text) -> None:
    provider = ExplodingProvider(settings=configured)

    data, error = provider.parse_json(text)

    assert data is None
    assert error


def test_finalize_does_not_demand_a_body_from_a_tool_turn(configured) -> None:
    """A model asking for a tool returned no prose and no JSON — that is a
    complete, successful turn, not an empty response."""
    from src.stores.llm.protocols import ToolCall

    provider = ExplodingProvider(settings=configured)
    request = LLMRequest.single("hi", json_schema={"type": "object"})

    response = provider.finalize(
        request,
        text="",
        tool_calls=[ToolCall(id="1", name="search", arguments={})],
        finish_reason=FinishReason.TOOL_CALLS,
    )

    assert response.ok
    assert response.wants_tools


def test_temperature_is_dropped_when_unsupported(configured) -> None:
    class NoSampling(ExplodingProvider):
        name = "no-sampling"
        supports_temperature = False

    request = LLMRequest.single("hi", temperature=0.7)

    assert ExplodingProvider(settings=configured).sampling(request) == {
        "temperature": 0.7
    }
    assert NoSampling(settings=configured).sampling(request) == {}
