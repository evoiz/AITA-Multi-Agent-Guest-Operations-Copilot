"""Shared generation-provider behaviour, on top of `stores/vendor.py`.

A provider subclass supplies how to build its SDK client and how to make one
call — plus, optionally, how to stream. Everything else a provider would
re-implement lives here, so adding a vendor is a small file rather than a copy
of an existing one.

Capabilities are declared, not assumed. `supports_tools`,
`supports_streaming`, `supports_images`, and `supports_temperature` let the
shared request model stay general while each provider rejects what its vendor
genuinely cannot do — instead of every call site guarding for the weakest
provider, or a request silently losing half of what it asked for.
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any, ClassVar, Iterator

from src.core.config import Settings
from src.core.exceptions import ModelIdMissingError, ProviderCapabilityError
from src.stores.llm.protocols import (
    FinishReason,
    LLMRequest,
    LLMResponse,
    Message,
    Role,
    StreamChunk,
)
from src.stores.vendor import VendorClient

_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")
"""Some models mimic JSON mode and wrap the reply in a markdown fence even
when a schema was requested. Stripped before parsing rather than trusted."""


class BaseLLMProvider(VendorClient, ABC):
    default_model_id: ClassVar[str | None] = None
    """Used when `LLM_MODEL_ID` is empty. `None` means the model id is
    required — preferable to guessing a vendor's current model name."""

    # ------------------------------------------------------- capabilities
    supports_temperature: ClassVar[bool] = True
    """False for vendors whose current models reject sampling parameters."""

    supports_tools: ClassVar[bool] = True
    supports_images: ClassVar[bool] = True
    supports_streaming: ClassVar[bool] = False
    """Set by `StreamingProvider`; do not flip it by hand. A provider that
    claimed to stream without inheriting the method would pass an
    `isinstance(client, StreamingLLMClient)` check and then fail at the call."""

    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__(settings=settings)
        self.model_id = self._resolve_model_id()

    # ----------------------------------------------------------- public API

    def complete(self, request: LLMRequest) -> LLMResponse:
        """Run one call. Never raises vendor exceptions at the caller."""
        self._check_capabilities(request)
        try:
            return self._complete(request)
        except Exception as error:  # noqa: BLE001 - triaged below
            return self.failure(self.triage(error))

    # ------------------------------------------------------------- subclass

    @abstractmethod
    def _complete(self, request: LLMRequest) -> LLMResponse:
        """Perform one call and map the reply onto `LLMResponse`."""

    def _check_capabilities(self, request: LLMRequest) -> None:
        """Fail loudly rather than silently dropping what the caller asked for."""
        if request.tools and not self.supports_tools:
            raise ProviderCapabilityError(
                f"the '{self.name}' provider does not support tool calling"
            )
        if not self.supports_images and any(m.images for m in request.messages):
            raise ProviderCapabilityError(
                f"the '{self.name}' provider does not support image input"
            )

    # ------------------------------------------------------------- helpers

    def failure(
        self, message: str, text: str | None = None, **fields: Any
    ) -> LLMResponse:
        """A failed response. Any field can be overridden — a refusal, for
        instance, carries its own `finish_reason` and real usage numbers."""
        payload: dict[str, Any] = {
            "provider": self.name,
            "model": self.model_id,
            "text": text,
            "error": message,
            "finish_reason": FinishReason.ERROR,
        }
        payload.update(fields)
        return LLMResponse(**payload)

    def finalize(
        self,
        request: LLMRequest,
        *,
        text: str,
        model: str | None = None,
        **fields: Any,
    ) -> LLMResponse:
        """Build the response, applying the schema contract uniformly.

        Every provider ends the same way: with a schema, the text must parse
        into an object; without one, empty text is the only failure. Keeping
        that here means the rule cannot drift between vendors.
        """
        response = LLMResponse(
            text=text, provider=self.name, model=model or self.model_id, **fields
        )
        if response.tool_calls:
            # A tool request is a complete, successful turn — there is no
            # prose or JSON body to validate.
            return response

        if request.json_schema is None:
            if not text.strip():
                response.error = "empty model response"
                response.finish_reason = FinishReason.ERROR
            return response

        response.data, response.error = self.parse_json(text)
        if response.error:
            response.finish_reason = FinishReason.ERROR
        return response

    def parse_json(self, text: str | None) -> tuple[dict[str, Any] | None, str | None]:
        """Return `(data, error)`. Only one is ever populated."""
        if not text or not text.strip():
            return None, "empty model response"
        try:
            data = json.loads(_FENCE_RE.sub("", text))
        except (TypeError, ValueError):
            return None, "model response is not valid JSON"
        if not isinstance(data, dict):
            return None, "model response is not a JSON object"
        return data, None

    def sampling(self, request: LLMRequest) -> dict[str, Any]:
        """Sampling parameters this provider actually accepts."""
        if not self.supports_temperature or request.temperature is None:
            return {}
        return {"temperature": request.temperature}

    @staticmethod
    def split_system(request: LLMRequest) -> tuple[str | None, list[Message]]:
        """Pull any `Role.SYSTEM` turns out of the conversation.

        Callers building history generically may append a system message
        rather than setting `request.system`; vendors want it separated.
        """
        system_parts = [
            message.content
            for message in request.messages
            if message.role is Role.SYSTEM and message.content
        ]
        if request.system:
            system_parts.insert(0, request.system)

        conversation = [
            message for message in request.messages if message.role is not Role.SYSTEM
        ]
        return ("\n\n".join(system_parts) or None), conversation

    # -------------------------------------------------------------- config

    def _resolve_model_id(self) -> str:
        model_id = self.settings.llm_model_id or self.default_model_id
        if not model_id or not str(model_id).strip():
            raise ModelIdMissingError(
                f"LLM_MODEL_ID is required for the '{self.name}' provider"
            )
        return str(model_id).strip()


class StreamingProvider(BaseLLMProvider, ABC):
    """Adds token streaming. Inherit this instead of setting a flag.

    `StreamingLLMClient` is a runtime-checkable Protocol, and those check
    whether an attribute *exists*, not what it does. A `stream()` on
    `BaseLLMProvider` that raised "unsupported" would therefore make every
    provider pass `isinstance(client, StreamingLLMClient)` and fail at the
    call — so the method exists only where it actually works, and the
    isinstance check means what it says.
    """

    supports_streaming = True

    def stream(self, request: LLMRequest) -> Iterator[StreamChunk]:
        """Yield text deltas, then exactly one `done=True` chunk.

        Transient failures still propagate as exceptions so a retry policy
        sees them; anything else arrives as the final chunk's response with
        `error` set, matching `complete()`.
        """
        self._check_capabilities(request)
        try:
            yield from self._stream(request)
        except Exception as error:  # noqa: BLE001 - triaged below
            yield StreamChunk(done=True, response=self.failure(self.triage(error)))

    @abstractmethod
    def _stream(self, request: LLMRequest) -> Iterator[StreamChunk]:
        """Perform one streaming call, yielding text deltas then the final
        `done=True` chunk."""
