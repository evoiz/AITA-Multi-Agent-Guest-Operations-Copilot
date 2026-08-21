"""Lazy, open provider registries — the mechanism behind every factory here.

Two properties matter, and both come from storing built-ins as
`"module:Class"` strings rather than as imported classes:

**Lazy imports.** A provider module is imported only when it is asked for. An
uninstalled `openai` package therefore cannot break a process running
Anthropic, and importing a factory never drags a vendor SDK into the graph.

**An open set.** `register()` adds a provider from anywhere — another package,
a plugin, a test — and registered classes take precedence over built-ins, so a
provider can also be replaced without editing this project.
"""

from __future__ import annotations

import importlib
from typing import Any


class ProviderRegistry:
    def __init__(self, kind: str, builtins: dict[str, str]) -> None:
        self.kind = kind
        """Human-readable boundary name, used in error messages."""

        self._builtins = dict(builtins)
        self._registered: dict[str, type] = {}

    def register(self, provider_class: type) -> type:
        """Register a provider under its `name`. Usable as a decorator."""
        name = getattr(provider_class, "name", "")
        if not name:
            raise ValueError(
                f"{provider_class.__name__} must set a non-empty `name` "
                f"to be registered"
            )
        self._registered[name] = provider_class
        return provider_class

    def unregister(self, name: str) -> None:
        """Drop a registration. Mainly for test teardown."""
        self._registered.pop(name, None)

    def resolve(self, name: str) -> type:
        """Look up a provider class, importing its module on demand."""
        if name in self._registered:
            return self._registered[name]

        target = self._builtins.get(name)
        if target is None:
            from src.core.exceptions import UnknownProviderError

            raise UnknownProviderError(
                f"unknown {self.kind} provider '{name}' — available: "
                f"{', '.join(self.available())}"
            )

        module_path, _, class_name = target.partition(":")
        module = importlib.import_module(module_path)
        return getattr(module, class_name)

    def available(self) -> list[str]:
        return sorted(set(self._builtins) | set(self._registered))

    def __contains__(self, name: Any) -> bool:
        return name in self._builtins or name in self._registered
