"""Turning Python functions into tools the model can call.

The registry owns two halves of the same fact — the schema advertised to the
model and the function that runs when it is called — so the two cannot drift
apart. It is deliberately vendor-neutral: it produces `ToolSpec` objects and
consumes `ToolCall` objects, and each provider translates those into its own
envelope.

    tools = ToolRegistry()

    @tools.tool(description="Look up an order by id.")
    def get_order(order_id: str) -> str:
        return repository.find(order_id).as_text()

    request = LLMRequest.single("Where is order A-17?", tools=tools.specs())

Errors raised by a tool are returned to the model as the tool's result rather
than propagated. A model that is told its tool failed can apologise, retry
with different arguments, or route around the failure; an exception thrown
through the agent loop just ends the turn.
"""

from __future__ import annotations

import inspect
import json
from typing import Any, Callable

from src.stores.llm.protocols import Message, ToolCall, ToolSpec

ToolFunction = Callable[..., Any]

_JSON_TYPES: dict[Any, str] = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
}


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, tuple[ToolSpec, ToolFunction]] = {}

    def tool(
        self,
        function: ToolFunction | None = None,
        *,
        name: str | None = None,
        description: str | None = None,
        input_schema: dict[str, Any] | None = None,
    ) -> Any:
        """Register a function. Usable bare or with arguments.

        The schema is derived from the signature when not given explicitly —
        enough for simple tools, while anything with real constraints should
        pass `input_schema` rather than fight the inference.
        """

        def decorate(target: ToolFunction) -> ToolFunction:
            spec = ToolSpec(
                name=name or target.__name__,
                description=description or (target.__doc__ or "").strip(),
                input_schema=input_schema or _schema_from_signature(target),
            )
            self._tools[spec.name] = (spec, target)
            return target

        return decorate(function) if function is not None else decorate

    def register(
        self, spec: ToolSpec, function: ToolFunction
    ) -> None:
        """Add a tool whose schema is already written by hand."""
        self._tools[spec.name] = (spec, function)

    def specs(self) -> list[ToolSpec]:
        return [spec for spec, _ in self._tools.values()]

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    def run(self, call: ToolCall) -> Message:
        """Execute one call and return the message to append to the history."""
        entry = self._tools.get(call.name)
        if entry is None:
            return Message.tool_result(
                call, f"error: no tool named '{call.name}' is available"
            )

        _, function = entry
        try:
            result = function(**call.arguments)
        except Exception as error:  # noqa: BLE001 - reported to the model
            return Message.tool_result(call, f"error: {error}")

        return Message.tool_result(call, _stringify(result))

    def run_all(self, calls: list[ToolCall]) -> list[Message]:
        """Answer every call from one turn.

        All results go back together in the order they were requested —
        dropping one, or splitting them across turns, teaches the model to
        stop asking for tools in parallel.
        """
        return [self.run(call) for call in calls]


def _stringify(result: Any) -> str:
    if isinstance(result, str):
        return result
    try:
        return json.dumps(result, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(result)


def _schema_from_signature(function: ToolFunction) -> dict[str, Any]:
    properties: dict[str, Any] = {}
    required: list[str] = []

    for parameter in inspect.signature(function).parameters.values():
        if parameter.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        properties[parameter.name] = {
            "type": _JSON_TYPES.get(parameter.annotation, "string")
        }
        if parameter.default is inspect.Parameter.empty:
            required.append(parameter.name)

    return {
        "type": "object",
        "properties": properties,
        "required": required,
        # Strict structured-output modes reject a schema without this.
        "additionalProperties": False,
    }
