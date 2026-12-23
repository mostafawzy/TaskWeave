"""DAG schema with structural and cycle validation."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.task import Task


class DAGEdge(BaseModel):
    """Directed dependency edge from `source` (prerequisite) to `target`."""

    model_config = ConfigDict(extra="forbid")

    source: str = Field(..., min_length=1, description="Prerequisite task ID.")
    target: str = Field(..., min_length=1, description="Dependent task ID.")


class DAGValidationResult(BaseModel):
    """Structured result of DAG validation."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    errors: list[str] = Field(default_factory=list)
    topological_order: list[str] = Field(default_factory=list)


class DAG(BaseModel):
    """Versioned directed acyclic graph of tasks."""

    model_config = ConfigDict(extra="forbid")

    graph_id: str = Field(..., min_length=1, description="Unique identifier of the graph.")
    graph_version: int = Field(default=1, ge=1, description="Monotonically increasing graph version.")
    project_id: str = Field(..., min_length=1, description="Owning project identifier.")
    nodes: list[Task] = Field(default_factory=list, description="Tasks in the graph.")
    edges: list[DAGEdge] = Field(
        default_factory=list,
        description="Explicit dependency edges (supplementing node.dependencies).",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="UTC creation timestamp.",
    )
    metadata: dict[str, Any] = Field(default_factory=dict, description="Arbitrary graph metadata.")

    @field_validator("graph_id", "project_id")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped

    def validate_structure(self) -> DAGValidationResult:
        """Validate uniqueness, references, self-dependencies, and acyclicity."""
        errors: list[str] = []
        seen_ids: set[str] = set()
        duplicate_ids: set[str] = set()

        for node in self.nodes:
            if node.id in seen_ids:
                duplicate_ids.add(node.id)
            seen_ids.add(node.id)

        if duplicate_ids:
            errors.append(f"Duplicate task IDs found: {sorted(duplicate_ids)}")

        adjacency: dict[str, set[str]] = {task_id: set() for task_id in seen_ids}
        in_degree: dict[str, int] = {task_id: 0 for task_id in seen_ids}

        def _add_edge(source: str, target: str) -> None:
            if source == target:
                errors.append(f"Self-dependency detected on task '{source}'.")
                return
            if source not in seen_ids:
                errors.append(
                    f"Missing dependency reference: task '{target}' depends on unknown task '{source}'."
                )
                return
            if target not in seen_ids:
                errors.append(
                    f"Invalid task reference: edge references unknown target task '{target}'."
                )
                return
            if target not in adjacency[source]:
                adjacency[source].add(target)
                in_degree[target] += 1

        for node in self.nodes:
            for dep in node.dependencies:
                _add_edge(dep, node.id)

        for edge in self.edges:
            _add_edge(edge.source, edge.target)

        # Kahn's algorithm for cycle detection & topological sort
        topo_order: list[str] = []
        if not errors:
            queue = deque(sorted(tid for tid, deg in in_degree.items() if deg == 0))
            while queue:
                current = queue.popleft()
                topo_order.append(current)
                for neighbor in sorted(adjacency[current]):
                    in_degree[neighbor] -= 1
                    if in_degree[neighbor] == 0:
                        queue.append(neighbor)

            if len(topo_order) != len(seen_ids):
                cycle_nodes = sorted(seen_ids - set(topo_order))
                errors.append(f"Circular dependency detected involving tasks: {cycle_nodes}")
                topo_order = []

        return DAGValidationResult(
            is_valid=len(errors) == 0,
            errors=errors,
            topological_order=topo_order,
        )

    @model_validator(mode="after")
    def _validate_dag_integrity(self) -> DAG:
        result = self.validate_structure()
        if not result.is_valid:
            raise ValueError("; ".join(result.errors))
        return self

    def get_task(self, task_id: str) -> Task | None:
        """Return a task by ID if present."""
        for node in self.nodes:
            if node.id == task_id:
                return node
        return None
