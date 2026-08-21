"""OpenAI provider (chat completions).

Structured output uses `response_format` with a strict JSON schema. Strict
mode requires every object in the schema to set `additionalProperties: false`
and list all of its properties in `required` — a schema that works with the
other providers may need those additions here.

`default_model_id` is intentionally None, so `LLM_MODEL_ID` is required.
Verify request options against the SDK version you pin before extending this
file: `max_completion_tokens` supersedes `max_tokens`, and some models reject
`temperature` the same way Claude models do (set `supports_temperature = False`
if you hit that).
"""

from __future__ import annotations

import base64
import json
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
    "stop": FinishReason.STOP,
    "length": FinishReason.LENGTH,
    "tool_calls": FinishReason.TOOL_CALLS,
    "content_filter": FinishReason.REFUSAL,
}


class OpenAIProvider(StreamingProvider):
    name = "openai"
    package_name = "openai"
    api_key_setting = "openai_api_key"
    default_model_id = None

    def _build_client(self) -> Any:
        openai = self.import_sdk()
        return openai.OpenAI(
            api_key=self.api_key,
            timeout=self.settings.llm_timeout_seconds,
        )

    # ------------------------------------------------------------- calling

    def _complete(self, request: LLMRequest) -> LLMResponse:
        completion = self.client.chat.completions.create(
            **self._parameters(request)
        )
        return self._to_response(request, completion)

    def _stream(self, request: LLMRequest) -> Iterator[StreamChunk]:
        parameters = self._parameters(request)
        parameters["stream"] = True
        parameters["stream_options"] = {"include_usage": True}

        text_parts: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        finish_reason: str | None = None
        usage = TokenUsage()
        model = self.model_id

        for chunk in self.client.chat.completions.create(**parameters):
            if chunk.usage is not None:
                usage = TokenUsage(
                    input_tokens=chunk.usage.prompt_tokens or 0,
                    output_tokens=chunk.usage.completion_tokens or 0,
                )
            model = chunk.model or model
            if not chunk.choices:
                continue

            choice = chunk.choices[0]
            finish_reason = choice.finish_reason or finish_reason

            if choice.delta.content:
                text_parts.append(choice.delta.content)
                yield StreamChunk(text=choice.delta.content)

            # Tool calls arrive in fragments keyed by index; the name comes
            # once and the arguments accumulate across chunks.
            for fragment in choice.delta.tool_calls or []:
                call = calls.setdefault(
                    fragment.index, {"id": "", "name": "", "arguments": ""}
                )
                if fragment.id:
                    call["id"] = fragment.id
                if fragment.function and fragment.function.name:
                    call["name"] = fragment.function.name
                if fragment.function and fragment.function.arguments:
                    call["arguments"] += fragment.function.arguments

        response = self.finalize(
            request,
            text="".join(text_parts),
            model=model,
            usage=usage,
            tool_calls=[
                self._tool_call(call["id"], call["name"], call["arguments"])
                for call in calls.values()
            ],
            finish_reason=_FINISH_REASONS.get(finish_reason or "", FinishReason.STOP),
        )
        yield StreamChunk(done=True, response=response)

    # ------------------------------------------------------------- request

    def _parameters(self, request: LLMRequest) -> dict[str, Any]:
        system, conversation = self.split_system(request)

        messages: list[dict[str, Any]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.extend(self._message(message) for message in conversation)

        parameters: dict[str, Any] = {
            "model": self.model_id,
            "messages": messages,
            "max_completion_tokens": request.max_tokens,
            **self.sampling(request),
        }
        if request.json_schema is not None:
            parameters["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "response",
                    "strict": True,
                    "schema": request.json_schema,
                },
            }
        if request.tools:
            parameters["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in request.tools
            ]
            parameters["tool_choice"] = self._tool_choice(request.tool_choice)
        return parameters

    @staticmethod
    def _tool_choice(choice: str) -> Any:
        if choice in {"auto", "required", "none"}:
            return choice
        return {"type": "function", "function": {"name": choice}}

    def _message(self, message: Message) -> dict[str, Any]:
        if message.role is Role.TOOL:
            return {
                "role": "tool",
                "tool_call_id": message.tool_call_id or message.tool_name or "",
                "content": message.content,
            }

        if message.role is Role.ASSISTANT:
            payload: dict[str, Any] = {
                "role": "assistant",
                "content": message.content or None,
            }
            if message.tool_calls:
                payload["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(call.arguments),
                        },
                    }
                    for call in message.tool_calls
                ]
            return payload

        if not message.images:
            return {"role": "user", "content": message.content}

        parts: list[dict[str, Any]] = [{"type": "text", "text": message.content}]
        parts.extend(
            {
                "type": "image_url",
                "image_url": {
                    "url": (
                        f"data:{image.mime_type};base64,"
                        + base64.standard_b64encode(image.data).decode("ascii")
                    )
                },
            }
            for image in message.images
        )
        return {"role": "user", "content": parts}

    # ------------------------------------------------------------ response

    def _to_response(self, request: LLMRequest, completion: Any) -> LLMResponse:
        choice = completion.choices[0]
        usage = self._usage(completion)

        if getattr(choice.message, "refusal", None):
            return self.failure(
                f"the model declined the request: {choice.message.refusal}",
                model=completion.model,
                usage=usage,
                finish_reason=FinishReason.REFUSAL,
            )

        tool_calls = [
            self._tool_call(call.id, call.function.name, call.function.arguments)
            for call in (choice.message.tool_calls or [])
        ]

        return self.finalize(
            request,
            text=choice.message.content or "",
            model=completion.model,
            usage=usage,
            tool_calls=tool_calls,
            finish_reason=_FINISH_REASONS.get(
                choice.finish_reason or "", FinishReason.STOP
            ),
        )

    @staticmethod
    def _tool_call(call_id: str, name: str, arguments: str | None) -> ToolCall:
        """Arguments arrive as a JSON string; a malformed one becomes an empty
        object rather than taking down the whole turn."""
        try:
            parsed = json.loads(arguments) if arguments else {}
        except (TypeError, ValueError):
            parsed = {}
        return ToolCall(
            id=call_id or name,
            name=name,
            arguments=parsed if isinstance(parsed, dict) else {},
        )

    @staticmethod
    def _usage(completion: Any) -> TokenUsage:
        usage = getattr(completion, "usage", None)
        return TokenUsage(
            input_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            output_tokens=getattr(usage, "completion_tokens", 0) or 0,
        )
