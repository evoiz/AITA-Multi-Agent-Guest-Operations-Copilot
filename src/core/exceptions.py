"""Expected failures, named so call sites can react without string matching.

The split that matters at every vendor boundary is `ProviderTransientError`
vs everything else. A transient error means the same request may succeed
later, so it propagates to whatever owns the retry policy. Everything else is
a permanent outcome for that request and is reported, not retried.

The names are provider-neutral rather than LLM-specific because more than one
boundary raises them — generation, embeddings, and any vendor-backed store
added later all share the contract.
"""

from src.enums.response_signal import ResponseSignal


class ApplicationError(Exception):
    """Base class for expected application errors."""

    signal: ResponseSignal = ResponseSignal.INTERNAL_ERROR


# --------------------------------------------------------- vendor providers


class ProviderError(ApplicationError):
    """Base class for failures at a vendor boundary."""

    signal = ResponseSignal.PROVIDER_ERROR


class ProviderConfigurationError(ProviderError):
    """Misconfiguration. Retrying will not help; fix the environment."""

    signal = ResponseSignal.PROVIDER_NOT_CONFIGURED


class UnknownProviderError(ProviderConfigurationError):
    """The configured provider name is not registered."""


class ProviderNotInstalledError(ProviderConfigurationError):
    """The selected provider's optional SDK is not installed."""


class ProviderAPIKeyMissingError(ProviderConfigurationError):
    """No API key is available for the selected provider."""


class ModelIdMissingError(ProviderConfigurationError):
    """The selected provider has no default model and none was configured."""


class ProviderClientError(ProviderError):
    """The vendor SDK client could not be constructed."""


class ProviderCapabilityError(ProviderError):
    """The request asked for something this provider cannot do — streaming,
    tool calling, or image input. Raised rather than silently dropped, so a
    caller never believes it got what it asked for."""

    signal = ResponseSignal.PROVIDER_CAPABILITY_UNSUPPORTED


class ProviderTransientError(ProviderError):
    """Worth retrying. Raised rather than returned, so it reaches the retry
    policy instead of being recorded as a result."""

    signal = ResponseSignal.PROVIDER_UNAVAILABLE


class ProviderConnectionError(ProviderTransientError):
    """The provider could not be reached, or returned a server error."""


class ProviderRateLimitError(ProviderTransientError):
    """The provider's rate limit was reached."""
