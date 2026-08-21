"""The five agents, as separately defined ADK LlmAgents.

Two shapes:
- Tool agents (reservation_context, policy) carry DB-backed FunctionTools
  bound to the case; their JSON output is validated in `runner.py` (ADK's
  output_schema-with-tools mode would insert a synthetic response tool, which
  buys nothing here since outputs are Pydantic-validated in code anyway).
- Schema agents (orchestrator, response, review) carry `output_schema` *when
  the configured model can enforce one* — see
  `model.supports_native_output_schema`. When it cannot (Cohere via LiteLLM),
  the instruction text asks for the JSON and `runner.py` enforces it. Either
  way the runner validates, as the single trust boundary.

Agents are built per run: their tools close over (case_id, run_id) so every
tool call is recorded against the right trace row.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent

from src.agents import instructions
from src.agents.model import build_model, supports_native_output_schema
from src.agents.tools import TOOL_FACTORIES
from src.models.agent_outputs import (
    DraftResponse,
    OrchestratorPlan,
    ReviewVerdict,
)

_SCHEMAS = {
    "orchestrator": OrchestratorPlan,
    "response": DraftResponse,
    "review": ReviewVerdict,
}

_INSTRUCTIONS = {
    "orchestrator": instructions.ORCHESTRATOR,
    "reservation_context": instructions.RESERVATION_CONTEXT,
    "policy": instructions.POLICY,
    "response": instructions.RESPONSE,
    "review": instructions.REVIEW,
}


def build_agent(agent_name: str, case_id: str, run_id: str) -> LlmAgent:
    if agent_name not in _INSTRUCTIONS:
        raise ValueError(f"unknown agent: {agent_name}")

    kwargs: dict = {
        "name": agent_name,
        "model": build_model(agent_name),
        "instruction": _INSTRUCTIONS[agent_name],
        "disallow_transfer_to_parent": True,
        "disallow_transfer_to_peers": True,
    }
    if agent_name in TOOL_FACTORIES:
        kwargs["tools"] = TOOL_FACTORIES[agent_name](case_id, run_id)
    elif supports_native_output_schema():
        kwargs["output_schema"] = _SCHEMAS[agent_name]
        kwargs["output_key"] = f"{agent_name}_output"
    return LlmAgent(**kwargs)
