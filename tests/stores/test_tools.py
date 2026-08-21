"""Tool registration, schema inference, and the failure-as-result contract."""

import json

from src.stores.llm.protocols import Role, ToolCall
from src.stores.llm.tools import ToolRegistry


def build_registry() -> ToolRegistry:
    tools = ToolRegistry()

    @tools.tool(description="Add two numbers.")
    def add(left: int, right: int = 0) -> int:
        return left + right

    @tools.tool
    def explode() -> str:
        """Always fails."""
        raise RuntimeError("disk on fire")

    return tools


def test_schema_is_inferred_from_the_signature() -> None:
    spec = next(s for s in build_registry().specs() if s.name == "add")

    assert spec.description == "Add two numbers."
    assert spec.input_schema["properties"]["left"] == {"type": "integer"}
    # Defaulted parameters are optional; strict mode needs the closed object.
    assert spec.input_schema["required"] == ["left"]
    assert spec.input_schema["additionalProperties"] is False


def test_docstring_is_the_default_description() -> None:
    spec = next(s for s in build_registry().specs() if s.name == "explode")

    assert spec.description == "Always fails."


def test_result_comes_back_as_a_tool_message() -> None:
    call = ToolCall(id="call_1", name="add", arguments={"left": 2, "right": 3})

    message = build_registry().run(call)

    assert message.role is Role.TOOL
    assert message.content == "5"
    assert message.tool_call_id == "call_1"
    assert message.tool_name == "add"


def test_a_failing_tool_reports_to_the_model_rather_than_raising() -> None:
    """The model can apologise or route around a failure; an exception thrown
    through the agent loop just ends the turn."""
    message = build_registry().run(ToolCall(id="c", name="explode"))

    assert "disk on fire" in message.content
    assert message.role is Role.TOOL


def test_an_unknown_tool_is_reported_the_same_way() -> None:
    message = build_registry().run(ToolCall(id="c", name="nope"))

    assert "no tool named 'nope'" in message.content


def test_non_string_results_are_serialized() -> None:
    tools = ToolRegistry()

    @tools.tool
    def lookup() -> dict:
        return {"status": "shipped"}

    message = tools.run(ToolCall(id="c", name="lookup"))

    assert json.loads(message.content) == {"status": "shipped"}


def test_all_calls_from_one_turn_are_answered_in_order() -> None:
    tools = build_registry()
    calls = [
        ToolCall(id="a", name="add", arguments={"left": 1}),
        ToolCall(id="b", name="add", arguments={"left": 10, "right": 5}),
    ]

    messages = tools.run_all(calls)

    assert [m.content for m in messages] == ["1", "15"]
    assert [m.tool_call_id for m in messages] == ["a", "b"]
