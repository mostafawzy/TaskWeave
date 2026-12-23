"""Partial affected-subgraph Replanner preserving valid completed work and provenance."""

from __future__ import annotations

from collections import deque

from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.schemas.dag import DAG, DAGEdge
from app.schemas.task import Task
from app.validation.dag_revision import DAGRevisionManager
from app.validation.provenance import ProvenanceManager
from app.validation.schemas import ReplanResult


def compute_affected_subgraph(
    dag: DAG,
    failed_task_id: str,
    *,
    invalidated_artifact_ids: set[str] | None = None,
    provenance_manager: ProvenanceManager | None = None,
) -> set[str]:
    """Return `failed_task_id` plus all transitive edge and artifact dependents."""
    dependents: dict[str, set[str]] = {n.id: set() for n in dag.nodes}
    for n in dag.nodes:
        for dep in n.dependencies:
            if dep in dependents:
                dependents[dep].add(n.id)
    for e in dag.edges:
        if e.source in dependents:
            dependents[e.source].add(e.target)

    seeds: set[str] = {failed_task_id} if failed_task_id in dependents else set()
    if invalidated_artifact_ids and provenance_manager is not None:
        art_tasks = provenance_manager.tasks_depending_on_artifacts(invalidated_artifact_ids)
        seeds.update(t for t in art_tasks if t in dependents)

    affected: set[str] = set()
    queue = deque(sorted(seeds))
    while queue:
        tid = queue.popleft()
        if tid in affected:
            continue
        affected.add(tid)
        for child in sorted(dependents.get(tid, set())):
            if child not in affected:
                queue.append(child)
    return affected


class Replanner:
    """Applies validated partial DAG revisions without discarding unrelated valid branches."""

    def __init__(
        self,
        revision_manager: DAGRevisionManager,
        provenance_manager: ProvenanceManager | None = None,
    ) -> None:
        self._revisions = revision_manager
        self._provenance = provenance_manager

    def replan_subgraph(
        self,
        *,
        project_id: str,
        execution_id: str,
        current_dag: DAG,
        failed_task_id: str,
        completed_task_ids: set[str],
        replacement_tasks: list[Task],
        reason: str,
        source_failure_ids: list[str] | None = None,
        invalidated_artifact_ids: set[str] | None = None,
    ) -> ReplanResult:
        """Replace only the affected subgraph while preserving completed independent tasks."""
        affected = compute_affected_subgraph(
            current_dag,
            failed_task_id,
            invalidated_artifact_ids=invalidated_artifact_ids,
            provenance_manager=self._provenance,
        )
        retained_nodes = [n.model_copy(deep=True) for n in current_dag.nodes if n.id not in affected]
        retained_ids = sorted(n.id for n in retained_nodes)
        preserved_completed = sorted(t for t in completed_task_ids if t not in affected)

        # Reject duplicate task IDs between retained and replacement tasks
        retained_id_set = set(retained_ids)
        rep_id_set: set[str] = set()
        for t in replacement_tasks:
            if t.id in retained_id_set:
                return ReplanResult(
                    accepted=False,
                    reason=f"Replacement task ID '{t.id}' collides with a retained task.",
                    errors=[f"Duplicate task ID: '{t.id}'"],
                    preserved_task_ids=preserved_completed,
                    invalidated_task_ids=sorted(affected),
                )
            if t.id in rep_id_set:
                return ReplanResult(
                    accepted=False,
                    reason=f"Duplicate replacement task ID '{t.id}'.",
                    errors=[f"Duplicate task ID: '{t.id}'"],
                    preserved_task_ids=preserved_completed,
                    invalidated_task_ids=sorted(affected),
                )
            rep_id_set.add(t.id)

        merged_nodes = retained_nodes + [t.model_copy(deep=True) for t in replacement_tasks]
        merged_edges: list[DAGEdge] = []
        for node in merged_nodes:
            for dep in node.dependencies:
                merged_edges.append(DAGEdge(source=dep, target=node.id))

        try:
            revised_dag = DAG(
                graph_id=current_dag.graph_id,
                graph_version=current_dag.graph_version + 1,
                project_id=project_id,
                nodes=merged_nodes,
                edges=merged_edges,
                metadata={**current_dag.metadata, "replanned_from_version": current_dag.graph_version},
            )
            revision = self._revisions.create_revision(
                project_id=project_id,
                execution_id=execution_id,
                dag=revised_dag,
                reason=reason,
                source_failure_ids=source_failure_ids,
                added_tasks=sorted(rep_id_set),
                removed_or_superseded_tasks=sorted(affected),
                retained_tasks=retained_ids,
                invalidated_tasks=sorted(affected),
            )
        except (PydanticValidationError, ValidationError) as exc:
            return ReplanResult(
                accepted=False,
                reason=f"Proposed DAG revision rejected by validation: {exc}",
                errors=[str(exc)],
                preserved_task_ids=preserved_completed,
                invalidated_task_ids=sorted(affected),
            )

        return ReplanResult(
            accepted=True,
            revision=revision,
            reason=f"Created validated DAG revision v{revised_dag.graph_version} ({len(preserved_completed)} preserved).",
            preserved_task_ids=preserved_completed,
            invalidated_task_ids=sorted(affected),
        )
