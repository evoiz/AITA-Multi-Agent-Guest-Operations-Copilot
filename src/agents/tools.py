"""Database-backed tools for the agents.

Tools are created per agent run via closures binding the case id and the run
id, so:

- the model never chooses which reservation it reads — the case row decides
  (the "no direct trust in model-generated IDs" requirement made concrete);
- every call and its result land in `agent_events`, keyed to both the run and
  the original guest message.

Each tool opens a short session of its own: tool calls happen mid-generation
and must not share a transaction with anything longer-lived.
"""

from __future__ import annotations

from typing import Any, Callable

from src.core.logger import get_logger
from src.stores.database.repositories import CaseRepository, CatalogRepository, TraceRepository
from src.stores.database.session import session_scope

logger = get_logger(__name__)

ALLOWED_TOPICS = {
    "wifi",
    "check_in",
    "early_check_in",
    "check_out",
    "pets",
    "smoking",
    "parking",
    "emergency",
}


def _record(case_id: str, run_id: str, event_type: str, payload: dict) -> None:
    with session_scope() as session:
        TraceRepository(session).add_event(run_id, case_id, event_type, payload)


def make_reservation_tools(case_id: str, run_id: str) -> list[Callable[..., Any]]:
    def get_reservation_context() -> dict:
        """Fetch the reservation, guest and property for the current case.

        Takes no arguments: the case determines the reservation. Returns a
        dict with keys `reservation`, `guest`, `property`, or
        `{"found": false}` when the case's reservation no longer exists.
        """
        _record(case_id, run_id, "tool_call", {"tool": "get_reservation_context", "args": {}})
        with session_scope() as session:
            case = CaseRepository(session).get(case_id)
            bundle = (
                CatalogRepository(session).get_reservation_bundle(case.reservation_id)
                if case
                else None
            )
        result = {"found": False} if bundle is None else {"found": True, **bundle}
        _record(case_id, run_id, "tool_result", {"tool": "get_reservation_context", "result": result})
        return result

    return [get_reservation_context]


def make_policy_tools(case_id: str, run_id: str) -> list[Callable[..., Any]]:
    def get_property_policies(topics: list[str]) -> dict:
        """Fetch the property's policies for the given topics.

        Args:
            topics: policy topics to look up. Allowed values: wifi, check_in,
                early_check_in, check_out, pets, smoking, parking, emergency.

        Returns a dict with `policies` (the matching rules on file, each with
        its id) and `topics_without_policy` (requested topics that have no
        policy — information that is MISSING, not implied).
        """
        requested = [t for t in topics if t in ALLOWED_TOPICS]
        ignored = [t for t in topics if t not in ALLOWED_TOPICS]
        _record(
            case_id,
            run_id,
            "tool_call",
            {"tool": "get_property_policies", "args": {"topics": topics, "ignored": ignored}},
        )
        with session_scope() as session:
            case = CaseRepository(session).get(case_id)
            policies = []
            if case is not None:
                # The property comes from the case's reservation row — a
                # property id supplied by the model would not be trusted.
                bundle = CatalogRepository(session).get_reservation_bundle(case.reservation_id)
                if bundle is not None:
                    policies = CatalogRepository(session).get_policies(
                        bundle["property"]["id"], requested or None
                    )
        covered = {p["topic"] for p in policies}
        result = {
            "policies": policies,
            "topics_without_policy": [t for t in requested if t not in covered],
        }
        _record(case_id, run_id, "tool_result", {"tool": "get_property_policies", "result": result})
        return result

    return [get_property_policies]


TOOL_FACTORIES: dict[str, Callable[[str, str], list[Callable[..., Any]]]] = {
    "reservation_context": make_reservation_tools,
    "policy": make_policy_tools,
}
