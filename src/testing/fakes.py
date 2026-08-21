"""Test doubles that stand in for external systems.

`FakeTemporalClient` mimics the two Temporal client calls the API makes —
start_workflow and signalling a handle — and records them, so API tests can
assert idempotent ingestion (one workflow start for two identical POSTs)
without a Temporal server.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FakeWorkflowHandle:
    workflow_id: str
    client: "FakeTemporalClient"

    async def signal(self, name: Any, arg: Any = None) -> None:
        self.client.signals.append((self.workflow_id, getattr(name, "__name__", str(name)), arg))


@dataclass
class FakeTemporalClient:
    started: list[dict[str, Any]] = field(default_factory=list)
    signals: list[tuple[str, str, Any]] = field(default_factory=list)
    known_workflow_ids: set[str] = field(default_factory=set)

    async def start_workflow(self, workflow: Any, arg: Any = None, *, id: str, task_queue: str, **kwargs: Any) -> FakeWorkflowHandle:
        # Mirrors id_conflict_policy=USE_EXISTING: a second start with the
        # same id attaches instead of erroring, and is not counted as new.
        if id not in self.known_workflow_ids:
            self.known_workflow_ids.add(id)
            self.started.append({"id": id, "task_queue": task_queue, "arg": arg})
        return FakeWorkflowHandle(workflow_id=id, client=self)

    def get_workflow_handle(self, workflow_id: str) -> FakeWorkflowHandle:
        return FakeWorkflowHandle(workflow_id=workflow_id, client=self)
