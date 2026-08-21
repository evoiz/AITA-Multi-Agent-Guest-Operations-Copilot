"""Google Gemini provider (google-genai SDK).

Structured output uses `response_json_schema` with a JSON response MIME type.

Two shape differences worth knowing when reading this file: Gemini names the
assistant role `model`, and it identifies a function result by *name* rather
than by a call id — so `ToolCall.id` is synthesised from the name here, and
`Message.tool_name` is what gets sent back.

`default_model_id` is intentionally None: Gemini model names change often
enough that a hardcoded default would silently go stale, so `LLM_MODEL_ID` is
required. Verify request options against the SDK version you pin before
extending this file.
"""

from __future__ import annotations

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
    "STOP": FinishReason.STOP,
    "MAX_TOKENS": FinishReason.LENGTH,
    "SAFETY": FinishReason.REFUSAL,
    "PROHIBITED_CONTENT": FinishReason.REFUSAL,
    "BLOCKLIST": FinishReason.REFUSAL,
}


class GeminiProvider(StreamingProvider):
    name = "gemini"
    package_name = "google.genai"
    pip_name = "google-genai"
    api_key_setting = "gemini_api_key"
    default_model_id = None

    def _build_client(self) -> Any:
        genai = self.import_sdk()
        return genai.Client(api_key=self.api_key)

    # ------------------------------------------------------------- calling

    def _complete(self, request: LLMRequest) -> LLMResponse:
        response = self.client.models.generate_content(**self._parameters(request))
        return self._to_response(request, response)

    def _stream(self, request: LLMRequest) -> Iterator[StreamChunk]:
        last: Any = None
        text_parts: list[str] = []

        for piece in self.client.models.generate_content_stream(
            **self._parameters(request)
        ):
            last = piece
            delta = self._text(piece)
            if delta:
                text_parts.append(delta)
                yield StreamChunk(text=delta)

        # The stream carries no aggregate object, so the final response is
        # rebuilt from the accumulated text plus the last piece's metadata.
        response = self.finalize(
            request,
            text="".join(text_parts),
            usage=self._usage(last),
            tool_calls=self._tool_calls(last),
            finish_reason=self._finish_reason(last),
        )
        yield StreamChunk(done=True, response=response)

    # ------------------------------------------------------------- request

    def _parameters(self, request: LLMRequest) -> dict[str, Any]:
        from google.genai import types

        system, conversation = self.split_system(request)

        options: dict[str, Any] = {
            "max_output_tokens": request.max_tokens,
            **self.sampling(request),
        }
        if system:
            options["system_instruction"] = system
        if request.json_schema is not None:
            options["response_mime_type"] = "application/json"
            options["response_json_schema"] = request.json_schema
        if request.tools:
            options["tools"] = [
                types.Tool(
                    function_declarations=[
                        types.FunctionDeclaration(
                            name=tool.name,
                            description=tool.description,
                            parameters_json_schema=tool.input_schema,
                        )
                        for tool in request.tools
                    ]
                )
            ]
            mode = self._tool_mode(request.tool_choice)
            if mode is not None:
                options["tool_config"] = types.ToolConfig(
                    function_calling_config=mode
                )

        return {
            "model": self.model_id,
            "contents": [self._content(message) for message in conversation],
            "config": types.GenerateContentConfig(**options),
        }

    @staticmethod
    def _tool_mode(choice: str) -> Any:
        from google.genai import types

        if choice == "auto":
            return None
        if choice == "none":
            return types.FunctionCallingConfig(mode="NONE")
        if choice == "required":
            return types.FunctionCallingConfig(mode="ANY")
        return types.FunctionCallingConfig(mode="ANY", allowed_function_names=[choice])

    def _content(self, message: Message) -> Any:
        from google.genai import types

        if message.role is Role.TOOL:
            return types.Content(
                role="user",
                parts=[
                    types.Part.from_function_response(
                        name=message.tool_name or message.tool_call_id or "",
                        response={"result": message.content},
                    )
                ],
            )

        parts: list[Any] = []
        if message.role is Role.ASSISTANT and message.tool_calls:
            parts.extend(
                types.Part.from_function_call(name=call.name, args=call.arguments)
                for call in message.tool_calls
            )
        if message.content:
            parts.append(types.Part.from_text(text=message.content))
        parts.extend(
            types.Part.from_bytes(data=image.data, mime_type=image.mime_type)
            for image in message.images
        )

        role = "model" if message.role is Role.ASSISTANT else "user"
        return types.Content(role=role, parts=parts or [types.Part.from_text(text="")])

    # ------------------------------------------------------------ response

    def _to_response(self, request: LLMRequest, response: Any) -> LLMResponse:
        finish_reason = self._finish_reason(response)

        if finish_reason is FinishReason.REFUSAL:
            return self.failure(
                "the model declined the request",
                usage=self._usage(response),
                finish_reason=FinishReason.REFUSAL,
            )

        return self.finalize(
            request,
            text=self._text(response),
            usage=self._usage(response),
            tool_calls=self._tool_calls(response),
            finish_reason=finish_reason,
        )

    @staticmethod
    def _text(response: Any) -> str:
        """Concatenate text parts directly.

        The SDK's `.text` accessor emits a warning whenever the reply also
        contains a non-text part — which is every tool call — so reading the
        parts is both quieter and more explicit about what is being taken.
        """
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return ""
        content = getattr(candidates[0], "content", None)
        parts = getattr(content, "parts", None) or []
        return "".join(part.text for part in parts if getattr(part, "text", None))

    @staticmethod
    def _tool_calls(response: Any) -> list[ToolCall]:
        calls = getattr(response, "function_calls", None) or []
        return [
            # Gemini keys results by function name, so the name doubles as the
            # correlation id that `Message.tool_result` sends back.
            ToolCall(
                id=getattr(call, "id", None) or call.name,
                name=call.name,
                arguments=dict(call.args or {}),
            )
            for call in calls
        ]

    @staticmethod
    def _finish_reason(response: Any) -> FinishReason:
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return FinishReason.STOP
        raw = getattr(candidates[0], "finish_reason", None)
        name = getattr(raw, "name", None) or str(raw or "")
        if getattr(response, "function_calls", None):
            return FinishReason.TOOL_CALLS
        return _FINISH_REASONS.get(name.upper(), FinishReason.STOP)

    @staticmethod
    def _usage(response: Any) -> TokenUsage:
        metadata = getattr(response, "usage_metadata", None)
        return TokenUsage(
            input_tokens=getattr(metadata, "prompt_token_count", 0) or 0,
            output_tokens=getattr(metadata, "candidates_token_count", 0) or 0,
        )
