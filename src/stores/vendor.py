"""What every vendor-backed store shares, regardless of what it does.

Generation and embeddings are different capabilities with different request
shapes, but they authenticate the same way, import their SDK the same way, and
fail the same way. That common part lives here so neither boundary inherits
the other's surface — an embeddings provider has no business owning a
`complete()` method, and an LLM provider has no business owning `embed()`.

The error contract defined here is the one both boundaries obey:

  - Rate limits and connection failures are *raised* as
    `ProviderTransientError` subclasses. They mean "try again later", so they
    must reach the retry policy instead of being downgraded into a result.
  - Every other failure becomes a message the caller records and continues
    past. A rejected request is data about one call, not a reason to fail the
    whole job.
"""

from __future__ import annotations

import importlib
from abc import ABC, abstractmethod
from typing import Any, ClassVar

from pydantic import SecretStr

from src.core.config import Settings, get_settings
from src.core.exceptions import (
    ProviderAPIKeyMissingError,
    ProviderClientError,
    ProviderConnectionError,
    ProviderError,
    ProviderNotInstalledError,
    ProviderRateLimitError,
)

_RETRYABLE_STATUS = {408, 409, 425, 502, 503, 504}


class VendorClient(ABC):
    name: ClassVar[str] = ""
    """Registry key. Also the value used in the environment, e.g.
    `LLM_PROVIDER=anthropic`."""

    package_name: ClassVar[str] = ""
    """Import name of the vendor SDK, used to produce an actionable error
    when the optional dependency is not installed."""

    pip_name: ClassVar[str] = ""
    """Distribution name on PyPI, when it differs from the import name —
    `google.genai` is installed as `google-genai`. Defaults to
    `package_name`."""

    api_key_setting: ClassVar[str] = ""
    """Provider-specific settings field, e.g. `anthropic_api_key`. Falls back
    to the generic `llm_api_key` when unset, which is enough for a
    single-vendor deployment."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.api_key = self._resolve_api_key()
        self._client: Any = None

    @property
    def client(self) -> Any:
        """The vendor client, built on first use.

        Lazy so that constructing a provider is cheap and side-effect free —
        which is what lets a factory validate configuration at startup without
        credentials or a connection.
        """
        if self._client is None:
            try:
                self._client = self._build_client()
            except ProviderError:
                # Already a precise diagnosis — a missing SDK or an unusable
                # key. Re-wrapping it as a client error would replace
                # PROVIDER_NOT_CONFIGURED with PROVIDER_ERROR and send the
                # caller looking for a network fault.
                raise
            except Exception as error:
                raise ProviderClientError(
                    f"{self.name} client initialization failed"
                ) from error
        return self._client

    @abstractmethod
    def _build_client(self) -> Any:
        """Construct the vendor SDK client."""

    # -------------------------------------------------------------- errors

    def triage(self, error: Exception) -> str:
        """Raise if the failure is worth retrying; otherwise describe it.

        Override in a provider whose SDK reports failures some other way than
        an HTTP status code.
        """
        status_code = self.extract_status_code(error)

        if status_code == 429:
            raise ProviderRateLimitError(
                f"{self.name} rate limit reached"
            ) from error

        transient = (
            status_code is None
            or status_code in _RETRYABLE_STATUS
            or 500 <= status_code <= 599
        )
        if transient:
            raise ProviderConnectionError(f"{self.name} request failed") from error

        return f"{self.name} rejected the request (HTTP {status_code})"

    @staticmethod
    def extract_status_code(error: Exception) -> int | None:
        """Best-effort HTTP status extraction across SDK exception shapes.

        Named with a verb so a subclass can still keep a `status_code`
        attribute of its own without shadowing this helper.
        """
        for attribute in ("status_code", "code", "status"):
            value = getattr(error, attribute, None)
            if isinstance(value, int):
                return value
        response = getattr(error, "response", None)
        value = getattr(response, "status_code", None)
        return value if isinstance(value, int) else None

    # ------------------------------------------------------------- helpers

    def import_sdk(self) -> Any:
        """Import the vendor SDK, or say exactly how to install it."""
        try:
            return importlib.import_module(self.package_name)
        except ImportError as error:
            distribution = self.pip_name or self.package_name
            raise ProviderNotInstalledError(
                f"the '{distribution}' package is required for the "
                f"'{self.name}' provider — uncomment it in requirements.txt "
                f"and run `pip install -r requirements.txt` "
                f"(or `pip install {distribution}`)"
            ) from error

    def _resolve_api_key(self) -> str:
        configured = getattr(self.settings, self.api_key_setting, None)
        configured = configured or self.settings.llm_api_key
        if not configured:
            raise ProviderAPIKeyMissingError(
                f"{self.api_key_setting.upper()} (or LLM_API_KEY) is required "
                f"for the '{self.name}' provider"
            )
        api_key = (
            configured.get_secret_value()
            if isinstance(configured, SecretStr)
            else str(configured)
        )
        if not api_key.strip():
            raise ProviderAPIKeyMissingError(
                f"{self.api_key_setting.upper()} is set but empty"
            )
        return api_key.strip()
