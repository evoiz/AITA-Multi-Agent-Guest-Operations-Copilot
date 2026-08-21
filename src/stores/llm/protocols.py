"""The boundary between this system and any LLM vendor.

The shapes here are the union of what mainstream vendors expose, not the
subset one project happens to need: a conversation of messages, optional
images, optional tool (function) calling, optional schema-constrained output,
and optional token streaming. A project that only ever sends one prompt uses
`LLMRequest.single(...)` and ignores the rest.

`LLMClient` is a Protocol, not a base class, so anything with `complete()`
satisfies it: a provider, a caching decorator, a retry wrapper, a router that
picks a model per request, or a fake in tests. Streaming is a second, narrower
Protocol — a client that cannot stream is still a perfectly good client.

No vendor SDK is imported here. This module stays importable with zero
optional packages installed, which is what lets controllers, tasks, and tests
reference these shapes without pulling `anthropic`, `openai`, or
`google-genai` into the import graph.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Iterator, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class Role(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"
    """A tool's result, fed back so the model can continue."""


class ImagePart(BaseModel):
    """Bytes, not a path — the caller decides where pixels come from (a page
    render, an upload, an object-store fetch)."""

    model_config = ConfigDict(frozen=True)

    data: bytes
    mime_type: str = "image/png"


class ToolCall(BaseModel):
    """A tool invocation the model asked for."""

    model_config = ConfigDict(frozen=True)

    id: str
    """Vendor-assigned. Providers that key results by name instead of id
    synthesise one, so this is always usable as a correlation key."""

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class Message(BaseModel):
    """One turn of a conversation."""

    role: Role
    content: str = ""
    images: list[ImagePart] = Field(default_factory=list)

    tool_calls: list[ToolCall] = Field(default_factory=list)
    """Set on assistant turns that requested tools."""

    tool_call_id: str | None = None
    tool_name: str | None = None
    """Set on `Role.TOOL` turns. Both are carried because vendors disagree on
    which one identifies the result."""

    @classmethod
    def user(cls, content: str, images: list[ImagePart] | None = None) -> Message:
        return cls(role=Role.USER, content=content, images=images or [])

    @classmethod
    def assistant(cls, content: str = "", **kwargs: Any) -> Message:
        return cls(role=Role.ASSISTANT, content=content, **kwargs)

    @classmethod
    def tool_result(cls, call: ToolCall, content: str) -> Message:
        """Answer a `ToolCall`. Append to the history and call again."""
        return cls(
            role=Role.TOOL,
            content=content,
            tool_call_id=call.id,
            tool_name=call.name,
        )


class ToolSpec(BaseModel):
    """A tool offered to the model. `input_schema` is plain JSON Schema;
    providers translate it into their own envelope."""

    name: str
    description: str = ""
    input_schema: dict[str, Any] = Field(
        default_factory=lambda: {"type": "object", "properties": {}}
    )


class LLMRequest(BaseModel):
    """A provider-agnostic request.

    `json_schema` is the structured-output contract: when set, providers ask
    the vendor to constrain the reply to that schema instead of asking for
    JSON in prose. That removes every "output format" paragraph from prompts
    and removes ```json fence scraping from parsing.
    """

    messages: list[Message] = Field(default_factory=list)
    system: str | None = None
    """Kept out of `messages` because most vendors treat it as a separate
    channel with different caching and precedence rules."""

    tools: list[ToolSpec] = Field(default_factory=list)
    tool_choice: str = "auto"
    """`auto`, `required`, `none`, or a tool name to force."""

    json_schema: dict[str, Any] | None = None
    max_tokens: int = 4096
    temperature: float | None = None
    """Left unset by default on purpose. Some current models reject sampling
    parameters outright, so a provider that does not support temperature
    ignores this field instead of failing the request — see
    `BaseLLMProvider.supports_temperature`."""

    @classmethod
    def single(
        cls,
        prompt: str,
        *,
        system: str | None = None,
        images: list[ImagePart] | None = None,
        **kwargs: Any,
    ) -> LLMRequest:
        """One-shot convenience for the many call sites that are not chats."""
        return cls(
            messages=[Message.user(prompt, images=images)],
            system=system,
            **kwargs,
        )

    def with_messages(self, *messages: Message) -> LLMRequest:
        """Copy with turns appended — the agent loop's step."""
        return self.model_copy(update={"messages": [*self.messages, *messages]})


class FinishReason(str, Enum):
    STOP = "stop"
    LENGTH = "length"
    """Hit `max_tokens`; the reply is truncated."""

    TOOL_CALLS = "tool_calls"
    REFUSAL = "refusal"
    ERROR = "error"


class TokenUsage(BaseModel):
    model_config = ConfigDict(frozen=True)

    input_tokens: int = 0
    output_tokens: int = 0


class LLMResponse(BaseModel):
    """A provider-agnostic reply.

    `error` carries the failures the caller should record and continue past
    (a rejected request, an empty reply, malformed JSON, a refusal). Failures
    worth a retry are raised as `LLMTransientError` instead of being returned
    here — see `src/core/exceptions.py`.
    """

    text: str | None = None
    data: dict[str, Any] | None = None
    """Parsed object, populated when the request carried a `json_schema`."""

    tool_calls: list[ToolCall] = Field(default_factory=list)
    finish_reason: FinishReason | None = None

    model: str | None = None
    provider: str | None = None
    usage: TokenUsage | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def wants_tools(self) -> bool:
        """True when the caller should run tools and send the results back."""
        return bool(self.tool_calls)

    def as_message(self) -> Message:
        """The assistant turn to append before the next call."""
        return Message(
            role=Role.ASSISTANT,
            content=self.text or "",
            tool_calls=self.tool_calls,
        )


class StreamChunk(BaseModel):
    """One piece of a streamed reply.

    Every stream ends with exactly one `done=True` chunk carrying the
    assembled `LLMResponse`, so a consumer that only wants the final result
    can ignore the deltas and a consumer that renders tokens does not have to
    reassemble usage, tool calls, or errors itself.
    """

    text: str = ""
    done: bool = False
    response: LLMResponse | None = None


@runtime_checkable
class LLMClient(Protocol):
    """What the rest of the system is allowed to know about an LLM."""

    name: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...


@runtime_checkable
class StreamingLLMClient(LLMClient, Protocol):
    """Clients that can also emit tokens as they arrive.

    Separate from `LLMClient` so a call site that needs streaming can require
    it (`isinstance(client, StreamingLLMClient)`) rather than discovering at
    runtime that this provider cannot.
    """

    def stream(self, request: LLMRequest) -> Iterator[StreamChunk]: ...
