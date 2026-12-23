"""Immutable versioned DAGRevisionManager preserving history and validating updates."""

from __future__ import annotations

import uuid
from typing import Any

from app.core.exceptions import ValidationError
from app.orchestration.checkpoints import compute_dag_checksum
from app.schemas.dag import DAG
from app.validation.schemas import DAGRevision, ValidationStatus


class DAGRevisionManager:
    """Maintains an append-only chain of validated DAG revisions."""

    def __init__(self, persistence: Any | None = None) -> None:
        self._persistence = persistence
        self._revisions: dict[str, list[DAGRevision]] = {}

    def create_revision(
        self,
        *,
        project_id: str,
        execution_id: str,
        dag: DAG,
        reason: str,
        parent_revision_id: str | None = None,
        source_failure_ids: list[str] | None = None,
        added_tasks: list[str] | None = None,
        removed_or_superseded_tasks: list[str] | None = None,
        retained_tasks: list[str] | None = None,
        invalidated_tasks: list[str] | None = None,
    ) -> DAGRevision:
        validation = dag.validate_structure()
        if not validation.is_valid:
            raise ValidationError(
                f"Cannot activate invalid DAG revision: {'; '.join(validation.errors)}"
            )

        existing = self._revisions.setdefault(execution_id, [])
        next_num = (existing[-1].revision_number + 1) if existing else 1
        resolved_parent = parent_revision_id or (existing[-1].revision_id if existing else None)

        revision = DAGRevision(
            project_id=project_id,
            execution_id=execution_id,
            revision_id=f"rev-{uuid.uuid4().hex[:12]}",
            parent_revision_id=resolved_parent,
            revision_number=next_num,
            reason=reason,
            source_failure_ids=list(source_failure_ids or []),
            added_tasks=list(added_tasks or []),
            removed_or_superseded_tasks=list(removed_or_superseded_tasks or []),
            retained_tasks=list(retained_tasks or []),
            invalidated_tasks=list(invalidated_tasks or []),
            dag=dag.model_copy(deep=True),
            dag_checksum=compute_dag_checksum(dag),
            validation_status=ValidationStatus.PASSED,
        )
        existing.append(revision)
        if self._persistence is not None and hasattr(self._persistence, "save_dag_revision"):
            self._persistence.save_dag_revision(revision)
        return revision

    def latest(self, execution_id: str) -> DAGRevision | None:
        items = self._revisions.get(execution_id)
        return items[-1] if items else None

    def list_revisions(self, execution_id: str) -> list[DAGRevision]:
        return list(self._revisions.get(execution_id, []))
