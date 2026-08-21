"""Chat, streaming, and the agent loop — all against fakes."""

import json

import pytest
from fastapi.testclient import TestClient

from src.controllers.ChatController import ChatController
from src.core.exceptions import ProviderCapabilityError
from src.main import app
from src.stores.llm.protocols import (
    FinishReason,
    LLMRequest,
    LLMResponse,
    Role,
    ToolCall,
)
from src.stores.llm.tools import ToolRegistry
from src.testing.fakes import FakeLLMProvider


def test_reply_passes_the_conversation_through() -> None:
    provider = FakeLLMProvider(responses=[LLMResponse(text="hello there")])
    controller = ChatController(client=provider)

    response = controller.reply(LLMRequest.single("hi", system="Be terse."))

    assert response.text == "hello there"
    assert provider.requests[0].system == "Be terse."


def test_stream_ends_with_exactly_one_final_chunk() -> None:
    provider = FakeLLMProvider(responses=[LLMResponse(text="one two three")])
    controller = ChatController(client=provider)

    chunks = list(controller.stream_reply(LLMRequest.single("hi")))

    assert "".join(c.text for c in chunks).strip() == "one two three"
    assert [c.done for c in chunks].count(True) == 1
    assert chunks[-1].done and chunks[-1].response is not None


def test_streaming_is_refused_by_a_non_streaming_client() -> None:
    class Buffered:
        name = "buffered"

        def complete(self, request):
            return LLMResponse(text="x")

    with pytest.raises(ProviderCapabilityError):
        ChatController(client=Buffered()).stream_reply(LLMRequest.single("hi"))


# ------------------------------------------------------------- agent loop


def test_tool_loop_runs_tools_and_feeds_results_back() -> None:
    tools = ToolRegistry()

    @tools.tool
    def add(left: int, right: int) -> int:
        return left + right

    provider = FakeLLMProvider(
        responses=[
            LLMResponse(
                tool_calls=[
                    ToolCall(id="c1", name="add", arguments={"left": 2, "right": 3})
                ],
                finish_reason=FinishReason.TOOL_CALLS,
            ),
            LLMResponse(text="The answer is 5.", finish_reason=FinishReason.STOP),
        ]
    )

    response, transcript = ChatController(client=provider).run_with_tools(
        LLMRequest.single("what is 2 + 3?"), tools
    )

    assert response.text == "The answer is 5."
    # The second call saw the assistant's tool request and the tool's answer.
    second_call = provider.requests[1].messages
    assert [m.role for m in second_call] == [Role.USER, Role.ASSISTANT, Role.TOOL]
    assert second_call[-1].content == "5"
    assert transcript[-1].content == "5"


def test_tool_loop_is_bounded() -> None:
    """A model that never stops asking for tools must not bill forever."""
    tools = ToolRegistry()

    @tools.tool
    def ping() -> str:
        return "pong"

    forever = LLMResponse(
        tool_calls=[ToolCall(id="c", name="ping")],
        finish_reason=FinishReason.TOOL_CALLS,
    )
    provider = FakeLLMProvider(responses=[forever.model_copy() for _ in range(10)])

    response, _ = ChatController(client=provider).run_with_tools(
        LLMRequest.single("go"), tools, max_iterations=3
    )

    assert len(provider.requests) == 3
    assert "3 tool iterations" in (response.error or "")


# ---------------------------------------------------------------- endpoints


def test_chat_endpoint_returns_the_wire_shape(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.controllers.ChatController.get_llm_client",
        lambda *args, **kwargs: FakeLLMProvider(
            responses=[LLMResponse(text="hi", model="fake-model", provider="fake")]
        ),
    )

    with TestClient(app) as client:
        response = client.post(
            "/chat", json={"messages": [{"role": "user", "content": "hello"}]}
        )

    assert response.status_code == 200
    assert response.json()["text"] == "hi"


def test_chat_stream_endpoint_emits_sse_frames(monkeypatch) -> None:
    monkeypatch.setattr(
        "src.controllers.ChatController.get_llm_client",
        lambda *args, **kwargs: FakeLLMProvider(
            responses=[LLMResponse(text="alpha beta", provider="fake")]
        ),
    )

    with TestClient(app) as client:
        response = client.post(
            "/chat/stream", json={"messages": [{"role": "user", "content": "hi"}]}
        )

    assert response.status_code == 200
    frames = [
        json.loads(line.removeprefix("data: "))
        for line in response.text.splitlines()
        if line.startswith("data: ")
    ]
    assert "".join(f.get("text", "") for f in frames).strip() == "alpha beta"
    assert frames[-1]["done"] is True
    assert frames[-1]["response"]["provider"] == "fake"
