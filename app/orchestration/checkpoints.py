"""Checkpoint creation, integrity checks, and safe resume reconstruction."""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from app.core.exceptions import PersistenceError, ValidationError
from app.orchestration.schemas import ExecutionCheckpoint, OrchestrationStatus
from app.orchestration.state_machine import TaskExecutionRecord, TaskExecutionStatus
from app.schemas.dag import DAG


def compute_dag_checksum(dag: DAG) -> str:
    """Compute a deterministic SHA-256 checksum over DAG identity, nodes, and edges."""
    canonical = {
        "graph_id": dag.graph_id,
        "graph_version": dag.graph_version,
        "project_id": dag.project_id,
        "nodes": sorted(
            [
                {
                    "id": n.id,
                    "dependencies": sorted(n.dependencies),
                }
                for n in dag.nodes
            ],
            key=lambda item: item["id"],
        ),
        "edges": sorted(
            [{"source": e.source, "target": e.target} for e in dag.edges],
            key=lambda item: (item["source"], item["target"]),
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class CheckpointManager:
    """Persists and validates orchestration checkpoints via repository protocol."""

    def __init__(self, repository: Any) -> None:
        self._repo = repository

    def create_checkpoint(
        self,
        *,
        execution_id: str,
        project_id: str,
        dag: DAG,
        status: OrchestrationStatus,
        task_records: dict[str, TaskExecutionRecord],
        reason: str = "",
    ) -> ExecutionCheckpoint:
        completed_ids = sorted(
            tid
            for tid, rec in task_records.items()
            if rec.current_status == TaskExecutionStatus.SUCCEEDED
        )
        checkpoint = ExecutionCheckpoint(
            checkpoint_id=f"ckpt-{uuid.uuid4().hex[:12]}",
            execution_id=execution_id,
            project_id=project_id,
            dag_id=dag.graph_id,
            dag_version=dag.graph_version,
            dag_checksum=compute_dag_checksum(dag),
            status=status,
            reason=reason,
            task_states={tid: rec.current_status for tid, rec in task_records.items()},
            completed_task_ids=completed_ids,
        )
        self._repo.save_execution_checkpoint(checkpoint)
        return checkpoint

    def load_latest(self, execution_id: str) -> ExecutionCheckpoint | None:
        raw = self._repo.get_latest_execution_checkpoint(execution_id)
        if raw is None:
            return None
        if isinstance(raw, ExecutionCheckpoint):
            return raw
        try:
            return ExecutionCheckpoint.model_validate(raw)
        except Exception as exc:
            raise PersistenceError(
                f"Corrupted checkpoint for execution '{execution_id}': {exc}"
            ) from exc

    def validate_for_resume(
        self,
        checkpoint: ExecutionCheckpoint,
        dag: DAG,
    ) -> None:
        """Verify DAG identity, version, and checksum before resuming execution."""
        if checkpoint.dag_id != dag.graph_id:
            raise ValidationError(
                f"DAG ID mismatch on resume: checkpoint has '{checkpoint.dag_id}', "
                f"current DAG is '{dag.graph_id}'."
            )
        if checkpoint.dag_version != dag.graph_version:
            raise ValidationError(
                f"DAG version mismatch on resume: checkpoint has v{checkpoint.dag_version}, "
                f"current DAG is v{dag.graph_version}."
            )
        expected_checksum = compute_dag_checksum(dag)
        if checkpoint.dag_checksum != expected_checksum:
            raise ValidationError(
                f"DAG checksum mismatch on resume for execution '{checkpoint.execution_id}'."
            )
        dag_task_ids = {n.id for n in dag.nodes}
        unknown_tasks = set(checkpoint.task_states.keys()) - dag_task_ids
        if unknown_tasks:
            raise ValidationError(
                f"Checkpoint references unknown tasks not in DAG: {sorted(unknown_tasks)}."
            )
