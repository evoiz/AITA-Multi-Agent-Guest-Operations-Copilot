"""Anthropic provider — the reference implementation for this layer.

Structured output goes through `output_config.format`, so a request carrying a
`json_schema` gets a schema-constrained reply instead of a prose request for
JSON.

Sampling parameters are deliberately not sent: current Claude models reject
`temperature` / `top_p` / `top_k` with a 400, so `supports_temperature` is
False and `LLMRequest.temperature` is ignored here. Steer behaviour with the
prompt instead.
"""

from __future__ import annotations

import base64
from typing import Any, Iterator

from src.stores.llm.base import StreamingProvider
from src.stores.llm.protocols import (
    FinishReason,
    LLMRequest,
    LLMResponse,
    Message,
    Role,
    StreamChunk,
    ToolCall,
    TokenUsage,
)

_FINISH_REASONS = {
    "end_turn": FinishReason.STOP,
    "stop_sequence": FinishReason.STOP,
    "max_tokens": FinishReason.LENGTH,
    "tool_use": FinishReason.TOOL_CALLS,
    "refusal": FinishReason.REFUSAL,
}


class AnthropicProvider(StreamingProvider):
    name = "anthropic"
    package_name = "anthropic"
    api_key_setting = "anthropic_api_key"
    default_model_id = "claude-opus-5"
    supports_temperature = False

    def _build_client(self) -> Any:
        anthropic = self.import_sdk()
        return anthropic.Anthropic(
            api_key=self.api_key,
            timeout=self.settings.llm_timeout_seconds,
        )

    # ------------------------------------------------------------- calling

    def _complete(self, request: LLMRequest) -> LLMResponse:
        message = self.client.messages.create(**self._parameters(request))
        return self._to_response(request, message)

    def _stream(self, request: LLMRequest) -> Iterator[StreamChunk]:
        with self.client.messages.stream(**self._parameters(request)) as stream:
            for text in stream.text_stream:
                yield StreamChunk(text=text)
            message = stream.get_final_message()
        yield StreamChunk(done=True, response=self._to_response(request, message))

    # ------------------------------------------------------------- request

    def _parameters(self, request: LLMRequest) -> dict[str, Any]:
        system, conversation = self.split_system(request)

        parameters: dict[str, Any] = {
            "model": self.model_id,
            "max_tokens": request.max_tokens,
            "messages": self._messages(conversation),
        }
        if system:
            parameters["system"] = system
        if request.json_schema is not None:
            parameters["output_config"] = {
                "format": {"type": "json_schema", "schema": request.json_schema}
            }
        if request.tools:
            parameters["tools"] = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                }
                for tool in request.tools
            ]
            parameters["tool_choice"] = self._tool_choice(request.tool_choice)
        return parameters

    @staticmethod
    def _tool_choice(choice: str) -> dict[str, Any]:
        if choice == "auto":
            return {"type": "auto"}
        if choice == "required":
            return {"type": "any"}
        if choice == "none":
            return {"type": "none"}
        return {"type": "tool", "name": choice}

    def _messages(self, conversation: list[Message]) -> list[dict[str, Any]]:
        """Translate the neutral history into Anthropic's message list.

        Tool results are user-role `tool_result` blocks here, and consecutive
        results must be merged into one turn — sending them as separate user
        messages trains the model out of making parallel tool calls.
        """
        messages: list[dict[str, Any]] = []

        for message in conversation:
            if message.role is Role.TOOL:
                block = {
                    "type": "tool_result",
                    "tool_use_id": message.tool_call_id or message.tool_name or "",
                    "content": message.content,
                }
                if messages and messages[-1]["role"] == "user" and all(
                    part.get("type") == "tool_result" for part in messages[-1]["content"]
                ):
                    messages[-1]["content"].append(block)
                else:
                    messages.append({"role": "user", "content": [block]})
                continue

            if message.role is Role.ASSISTANT:
                messages.append(
                    {"role": "assistant", "content": self._assistant_blocks(message)}
                )
                continue

            messages.append({"role": "user", "content": self._user_blocks(message)})

        return messages

    @staticmethod
    def _user_blocks(message: Message) -> list[dict[str, Any]]:
        """Images before text — the order the vision guidance recommends."""
        blocks: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": image.mime_type,
                    "data": base64.standard_b64encode(image.data).decode("ascii"),
                },
            }
            for image in message.images
        ]
        blocks.append({"type": "text", "text": message.content})
        return blocks

    @staticmethod
    def _assistant_blocks(message: Message) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        if message.content:
            blocks.append({"type": "text", "text": message.content})
        blocks.extend(
            {
                "type": "tool_use",
                "id": call.id,
                "name": call.name,
                "input": call.arguments,
            }
            for call in message.tool_calls
        )
        return blocks or [{"type": "text", "text": ""}]

    # ------------------------------------------------------------ response

    def _to_response(self, request: LLMRequest, message: Any) -> LLMResponse:
        usage = TokenUsage(
            input_tokens=getattr(message.usage, "input_tokens", 0),
            output_tokens=getattr(message.usage, "output_tokens", 0),
        )
        finish_reason = _FINISH_REASONS.get(message.stop_reason, FinishReason.STOP)

        # A safety decline is a successful HTTP response with an empty or
        # partial body — check it before reading content blocks.
        if message.stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None) or "unspecified"
            return self.failure(
                f"the model declined the request ({category})",
                model=message.model,
                usage=usage,
                finish_reason=FinishReason.REFUSAL,
            )

        text = "".join(
            block.text for block in message.content if block.type == "text"
        )
        tool_calls = [
            ToolCall(id=block.id, name=block.name, arguments=dict(block.input or {}))
            for block in message.content
            if block.type == "tool_use"
        ]

        return self.finalize(
            request,
            text=text,
            model=message.model,
            usage=usage,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
        )
