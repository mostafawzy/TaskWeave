"""Deterministic, dependency-aware DAGScheduler for Phase 5.

Independent of LLM providers, agents, and execution tools.
"""

from __future__ import annotations

from collections import deque

from app.core.exceptions import ValidationError
from app.orchestration.state_machine import TaskExecutionStatus
from app.schemas.dag import DAG


class DAGScheduler:
    """Computes ready tasks, tracks states, blocks failed dependents, and enforces concurrency."""

    def __init__(self, dag: DAG, *, max_concurrent_tasks: int = 4) -> None:
        validation = dag.validate_structure()
        if not validation.is_valid:
            raise ValidationError(
                f"Cannot schedule invalid DAG '{dag.graph_id}': {'; '.join(validation.errors)}"
            )
        if max_concurrent_tasks < 1:
            raise ValidationError("max_concurrent_tasks must be >= 1.")

        self._dag = dag
        self._max_concurrent = max_concurrent_tasks
        self._task_ids: list[str] = [node.id for node in dag.nodes]
        self._prerequisites: dict[str, set[str]] = {tid: set() for tid in self._task_ids}
        self._dependents: dict[str, set[str]] = {tid: set() for tid in self._task_ids}

        # Normalize dependencies from BOTH node.dependencies and explicit dag.edges
        for node in dag.nodes:
            for dep in node.dependencies:
                self._prerequisites[node.id].add(dep)
                self._dependents[dep].add(node.id)
        for edge in dag.edges:
            self._prerequisites[edge.target].add(edge.source)
            self._dependents[edge.source].add(edge.target)

        self._states: dict[str, TaskExecutionStatus] = {
            tid: TaskExecutionStatus.PENDING for tid in self._task_ids
        }
        self._dispatched: set[str] = set()

    @property
    def max_concurrent_tasks(self) -> int:
        return self._max_concurrent

    @property
    def states(self) -> dict[str, TaskExecutionStatus]:
        return dict(self._states)

    def prerequisites_of(self, task_id: str) -> set[str]:
        return set(self._prerequisites[task_id])

    def dependents_of(self, task_id: str) -> set[str]:
        return set(self._dependents[task_id])

    def restore_states(self, saved_states: dict[str, TaskExecutionStatus]) -> None:
        """Restore persisted task states on resume (never re-dispatches SUCCEEDED tasks)."""
        for tid in self._task_ids:
            if tid in saved_states:
                self._states[tid] = saved_states[tid]
                if saved_states[tid] == TaskExecutionStatus.SUCCEEDED:
                    self._dispatched.add(tid)

    def update_state(self, task_id: str, status: TaskExecutionStatus) -> None:
        if task_id not in self._states:
            raise ValidationError(f"Unknown task '{task_id}' in DAG '{self._dag.graph_id}'.")
        self._states[task_id] = status
        if status == TaskExecutionStatus.QUEUED:
            self._dispatched.add(task_id)
        elif status == TaskExecutionStatus.RETRYING:
            # Explicit retry allows the same task to be queued for a new attempt.
            self._dispatched.discard(task_id)

    def running_count(self) -> int:
        return sum(
            1
            for s in self._states.values()
            if s in (TaskExecutionStatus.QUEUED, TaskExecutionStatus.RUNNING)
        )

    def available_slots(self) -> int:
        return max(0, self._max_concurrent - self.running_count())

    def get_ready_tasks(self) -> list[str]:
        """Return tasks whose prerequisites have ALL SUCCEEDED and that are not yet dispatched."""
        ready: list[str] = []
        for tid in sorted(self._task_ids):
            state = self._states[tid]
            if state not in (
                TaskExecutionStatus.PENDING,
                TaskExecutionStatus.READY,
                TaskExecutionStatus.RETRYING,
            ):
                continue
            if state != TaskExecutionStatus.RETRYING and tid in self._dispatched:
                continue
            prereqs = self._prerequisites[tid]
            if all(self._states[p] == TaskExecutionStatus.SUCCEEDED for p in prereqs):
                ready.append(tid)
        return ready

    def next_dispatchable_tasks(self) -> list[str]:
        """Return ready tasks bounded by remaining concurrency slots (deterministic order)."""
        slots = self.available_slots()
        if slots <= 0:
            return []
        return self.get_ready_tasks()[:slots]

    def propagate_failure(self, failed_task_id: str) -> list[str]:
        """Mark all transitive PENDING/READY dependents of a failed task as BLOCKED."""
        blocked: list[str] = []
        queue: deque[str] = deque(sorted(self._dependents.get(failed_task_id, set())))
        visited: set[str] = set()
        while queue:
            dep_id = queue.popleft()
            if dep_id in visited:
                continue
            visited.add(dep_id)
            if self._states[dep_id] in (TaskExecutionStatus.PENDING, TaskExecutionStatus.READY):
                self._states[dep_id] = TaskExecutionStatus.BLOCKED
                blocked.append(dep_id)
            for child in sorted(self._dependents.get(dep_id, set())):
                if child not in visited:
                    queue.append(child)
        return blocked

    def is_complete(self) -> bool:
        """Return True when no tasks remain PENDING, READY, QUEUED, RUNNING, or RETRYING."""
        active_states = {
            TaskExecutionStatus.PENDING,
            TaskExecutionStatus.READY,
            TaskExecutionStatus.QUEUED,
            TaskExecutionStatus.RUNNING,
            TaskExecutionStatus.RETRYING,
        }
        return all(s not in active_states for s in self._states.values())

    def tasks_in_state(self, status: TaskExecutionStatus) -> list[str]:
        return sorted(tid for tid, s in self._states.items() if s == status)
