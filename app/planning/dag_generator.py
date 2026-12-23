"""DAG generator reusing the existing Phase 1 `DAG` schema and validator."""

from __future__ import annotations

from collections import deque
from typing import Any

from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.schemas.dag import DAG, DAGEdge, DAGValidationResult
from app.schemas.task import Task


class DAGGenerator:
    """Converts decomposed tasks into a validated versioned `DAG`."""

    def generate(
        self,
        *,
        graph_id: str,
        project_id: str,
        tasks: list[Task],
        graph_version: int = 1,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[DAG, DAGValidationResult]:
        edges: list[DAGEdge] = []
        for task in tasks:
            for dep in task.dependencies:
                edges.append(DAGEdge(source=dep, target=task.id))

        try:
            dag = DAG(
                graph_id=graph_id,
                graph_version=graph_version,
                project_id=project_id,
                nodes=tasks,
                edges=edges,
                metadata=metadata or {},
            )
        except PydanticValidationError as exc:
            raise ValidationError(f"Generated DAG failed structural validation: {exc}") from exc

        validation = dag.validate_structure()
        if not validation.is_valid:
            raise ValidationError(
                f"Generated DAG failed structural validation: {'; '.join(validation.errors)}"
            )
        return dag, validation

    @staticmethod
    def compute_parallel_groups(dag: DAG) -> list[list[str]]:
        """Return topological execution levels where tasks in each level are independent."""
        in_degree: dict[str, int] = {node.id: 0 for node in dag.nodes}
        children: dict[str, set[str]] = {node.id: set() for node in dag.nodes}

        for node in dag.nodes:
            for dep in node.dependencies:
                if dep in children and node.id not in children[dep]:
                    children[dep].add(node.id)
                    in_degree[node.id] += 1

        current_level = sorted(tid for tid, deg in in_degree.items() if deg == 0)
        groups: list[list[str]] = []
        queue = deque(current_level)
        while queue:
            level = sorted(queue)
            queue.clear()
            groups.append(level)
            next_level: set[str] = set()
            for tid in level:
                for child in children[tid]:
                    in_degree[child] -= 1
                    if in_degree[child] == 0:
                        next_level.add(child)
            queue.extend(sorted(next_level))
        return groups
