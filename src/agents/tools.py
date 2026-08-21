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

def available_topics(reservation_id: str) -> list[str]:
    """The policy topics the reservation's property actually has on file.

    This replaced a hardcoded allowlist, and that is the point: adding a
    policy on a brand-new topic through the admin API makes it usable by the
    agents immediately, with no code change and no deploy. The agent's
    vocabulary is data because the policies are data.
    """
    with session_scope() as session:
        bundle = CatalogRepository(session).get_reservation_bundle(reservation_id)
        if bundle is None:
            return []
        return CatalogRepository(session).list_topics(bundle["property"]["id"])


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
            topics: the policy topics to look up. Use the values listed in
                `available_policy_topics` in your input — those are the topics
                this property actually has on file. Anything else returns no
                policy, which means the information is MISSING.

        Returns a dict with `policies` (the matching rules on file, each with
        its id) and `topics_without_policy` (requested topics that have no
        policy — information that is MISSING, not implied).
        """
        _record(
            case_id,
            run_id,
            "tool_call",
            {"tool": "get_property_policies", "args": {"topics": topics}},
        )
        requested = [t for t in dict.fromkeys(topics) if t]
        policies: list[dict] = []
        with session_scope() as session:
            case = CaseRepository(session).get(case_id)
            if case is not None and requested:
                # The property comes from the case's reservation row — a
                # property id supplied by the model would not be trusted.
                catalog = CatalogRepository(session)
                bundle = catalog.get_reservation_bundle(case.reservation_id)
                if bundle is not None:
                    # `requested` is passed as-is and never falls back to None.
                    # Falling back would turn "no topic matched" into "return
                    # every policy this property has", which is the opposite of
                    # what the caller asked and would ground a reply on rules
                    # nobody looked up.
                    policies = catalog.get_policies(bundle["property"]["id"], requested)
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
