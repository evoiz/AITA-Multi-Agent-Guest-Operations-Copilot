"""API-level chat schemas.

Deliberately not the same objects as `stores.llm.protocols.Message`. The wire
format is a public contract that should stay stable; the internal shape has to
follow whatever vendors do next. Converting between them here is a few lines,
and it keeps a vendor change from becoming a breaking API change.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

from src.stores.llm.protocols import LLMResponse, Message, Role

ApiRole = Literal["user", "assistant", "system"]


class ChatMessage(BaseModel):
    role: ApiRole = "user"
    content: str

    def to_domain(self) -> Message:
        return Message(role=Role(self.role), content=self.content)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1)
    system: str | None = None
    max_tokens: int | None = Field(default=None, gt=0)
    temperature: float | None = Field(default=None, ge=0, le=2)


class ChatUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0


class ChatResponse(BaseModel):
    text: str = ""
    data: dict[str, Any] | None = None
    finish_reason: str | None = None
    model: str | None = None
    provider: str | None = None
    usage: ChatUsage = Field(default_factory=ChatUsage)

    @classmethod
    def from_domain(cls, response: LLMResponse) -> "ChatResponse":
        return cls(
            text=response.text or "",
            data=response.data,
            finish_reason=(
                response.finish_reason.value if response.finish_reason else None
            ),
            model=response.model,
            provider=response.provider,
            usage=ChatUsage(
                input_tokens=response.usage.input_tokens if response.usage else 0,
                output_tokens=response.usage.output_tokens if response.usage else 0,
            ),
        )
