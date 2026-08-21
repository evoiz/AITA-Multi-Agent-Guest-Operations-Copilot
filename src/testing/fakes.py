"""Test doubles for every vendor boundary, with no SDK and no network.

Shipped in `src/` rather than `tests/` on purpose: downstream packages and
integration suites should be able to import the same fakes this project's own
tests use, instead of writing slightly different ones.
"""

from __future__ import annotations

from collections import deque
from typing import Iterable, Iterator

from src.stores.llm.protocols import (
    FinishReason,
    LLMRequest,
    LLMResponse,
    StreamChunk,
)


class FakeLLMProvider:
    """Returns queued responses and records every request it was given.

    Satisfies `LLMClient` and `StreamingLLMClient` structurally, so it can be
    handed to any call site that accepts one — and registered with
    `register_provider` when a test needs the factory to produce it.

        provider = FakeLLMProvider(responses=[LLMResponse(data={"ok": True})])
        result = provider.complete(LLMRequest.single("hi"))
        assert provider.requests[0].messages[0].content == "hi"

    Queue an exception instance to simulate a transient failure:

        FakeLLMProvider(responses=[ProviderRateLimitError("slow down")])
    """

    name = "fake"
    supports_streaming = True

    def __init__(
        self,
        settings: object | None = None,
        responses: Iterable[LLMResponse | Exception] | None = None,
    ) -> None:
        self.settings = settings
        self.requests: list[LLMRequest] = []
        self._responses: deque[LLMResponse | Exception] = deque(responses or ())

    def queue(self, *responses: LLMResponse | Exception) -> None:
        self._responses.extend(responses)

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)

        if not self._responses:
            return LLMResponse(
                data={} if request.json_schema is not None else None,
                text="fake response",
                provider=self.name,
                model="fake-model",
                finish_reason=FinishReason.STOP,
            )

        nxt = self._responses.popleft()
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    def stream(self, request: LLMRequest) -> Iterator[StreamChunk]:
        """Emit the response one word at a time, then the final chunk — the
        same contract a real provider's stream obeys."""
        response = self.complete(request)
        for word in (response.text or "").split():
            yield StreamChunk(text=word + " ")
        yield StreamChunk(done=True, response=response)
