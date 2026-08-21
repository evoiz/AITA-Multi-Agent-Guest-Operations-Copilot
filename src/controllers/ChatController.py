"""Conversation use cases: a reply, a streamed reply, and a tool loop.

These three cover most of what an AI service does with a chat model. They take
a client rather than fetching one, so a test passes `FakeLLMProvider` and a
router can pass a cheaper model for cheap turns.
"""

from __future__ import annotations

from typing import Iterator

from src.controllers.BaseController import BaseController
from src.core.exceptions import ProviderCapabilityError
from src.stores.llm.factory import get_llm_client
from src.stores.llm.protocols import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    Message,
    StreamChunk,
    StreamingLLMClient,
)
from src.stores.llm.tools import ToolRegistry

MAX_TOOL_ITERATIONS = 8
"""A hard ceiling on the agent loop. Without one, a model that keeps asking
for tools bills forever; with one, the worst case is bounded and visible."""


class ChatController(BaseController):
    def __init__(self, client: LLMClient | None = None) -> None:
        super().__init__()
        self.client = client or get_llm_client()

    def reply(self, request: LLMRequest) -> LLMResponse:
        response = self.client.complete(request)
        if not response.ok:
            self.logger.warning(
                "Model call failed",
                extra={"provider": response.provider, "error": response.error},
            )
        return response

    def stream_reply(self, request: LLMRequest) -> Iterator[StreamChunk]:
        """Stream tokens, or say plainly that this provider cannot.

        The check is explicit rather than a `getattr(client, "stream", None)`
        probe, so the failure is a clear configuration error instead of a
        missing-attribute crash deep in a response body.
        """
        if not isinstance(self.client, StreamingLLMClient):
            raise ProviderCapabilityError(
                f"the '{self.client.name}' provider does not support streaming"
            )
        return self.client.stream(request)

    def run_with_tools(
        self,
        request: LLMRequest,
        tools: ToolRegistry,
        max_iterations: int = MAX_TOOL_ITERATIONS,
    ) -> tuple[LLMResponse, list[Message]]:
        """The agent loop: call, run whatever tools were asked for, repeat.

        Returns the final response and the full transcript, so a caller can
        persist the conversation or show what the model did on the way to its
        answer.
        """
        request = request.model_copy(update={"tools": tools.specs()})

        for iteration in range(max_iterations):
            response = self.client.complete(request)

            if not response.ok or not response.wants_tools:
                return response, request.messages

            self.logger.info(
                "Running tools",
                extra={
                    "iteration": iteration + 1,
                    "tools": [call.name for call in response.tool_calls],
                },
            )
            request = request.with_messages(
                response.as_message(), *tools.run_all(response.tool_calls)
            )

        # Out of iterations: return what the last turn produced rather than
        # pretending the loop finished cleanly.
        return (
            response.model_copy(
                update={
                    "error": (
                        f"stopped after {max_iterations} tool iterations "
                        f"without a final answer"
                    )
                }
            ),
            request.messages,
        )
