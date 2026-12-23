"""Artifact provenance tracking with SHA-256 content hashes and append-only history."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from app.core.exceptions import ValidationError
from app.execution.workspace import WorkspaceManager
from app.validation.schemas import ArtifactProvenanceRecord, ValidationStatus


def compute_file_sha256(path: Path) -> str:
    """Compute a stable SHA-256 hex digest of a file's contents."""
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65_536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


class ProvenanceManager:
    """Tracks immutable artifact versions, content hashes, and source lineage."""

    def __init__(self, persistence: Any | None = None) -> None:
        self._persistence = persistence
        self._history: list[ArtifactProvenanceRecord] = []

    def register_artifact(
        self,
        *,
        artifact_id: str,
        project_id: str,
        execution_id: str,
        task_id: str,
        workspace_id: str,
        workspace_manager: WorkspaceManager,
        file_path: str,
        agent_id: str | None = None,
        dag_revision: int = 1,
        artifact_type: str = "file",
        producing_operation: str = "task_execution",
        source_artifacts: list[str] | None = None,
        validation_status: ValidationStatus = ValidationStatus.PENDING,
    ) -> ArtifactProvenanceRecord:
        resolved = workspace_manager.resolve_path(workspace_id, file_path)
        if not resolved.exists() or not resolved.is_file():
            raise ValidationError(f"Cannot register missing artifact file: '{file_path}'.")

        content_hash = compute_file_sha256(resolved)
        prior_versions = [r.version for r in self._history if r.artifact_id == artifact_id]
        next_version = max(prior_versions, default=0) + 1

        record = ArtifactProvenanceRecord(
            artifact_id=artifact_id,
            version=next_version,
            project_id=project_id,
            execution_id=execution_id,
            task_id=task_id,
            agent_id=agent_id,
            workspace_id=workspace_id,
            dag_revision=dag_revision,
            file_path=file_path,
            artifact_type=artifact_type,
            content_hash=content_hash,
            producing_operation=producing_operation,
            source_artifacts=list(source_artifacts or []),
            validation_status=validation_status,
        )
        self._history.append(record)
        if self._persistence is not None and hasattr(self._persistence, "save_artifact_provenance"):
            self._persistence.save_artifact_provenance(record)
        return record

    def latest(self, artifact_id: str) -> ArtifactProvenanceRecord | None:
        matches = [r for r in self._history if r.artifact_id == artifact_id]
        if not matches:
            return None
        return max(matches, key=lambda r: r.version)

    def history(self, artifact_id: str | None = None) -> list[ArtifactProvenanceRecord]:
        if artifact_id is None:
            return list(self._history)
        return [r for r in self._history if r.artifact_id == artifact_id]

    def verify_artifact(
        self,
        artifact_id: str,
        workspace_manager: WorkspaceManager,
    ) -> tuple[bool, str]:
        """Verify file exists inside workspace and matches its recorded SHA-256 hash."""
        rec = self.latest(artifact_id)
        if rec is None:
            return False, f"Artifact '{artifact_id}' has no provenance record."
        if rec.invalidated:
            return False, f"Artifact '{artifact_id}' is marked invalidated."
        try:
            resolved = workspace_manager.resolve_path(rec.workspace_id, rec.file_path)
        except ValidationError as exc:
            return False, str(exc)
        if not resolved.exists() or not resolved.is_file():
            return False, f"Artifact file missing: '{rec.file_path}'."
        actual_hash = compute_file_sha256(resolved)
        if actual_hash != rec.content_hash:
            return (
                False,
                f"Artifact hash mismatch for '{artifact_id}': "
                f"expected {rec.content_hash[:12]}, got {actual_hash[:12]}.",
            )
        return True, "verified"

    def invalidate_artifact(self, artifact_id: str) -> set[str]:
        """Mark an artifact and all transitive downstream derived artifacts invalidated."""
        invalidated: set[str] = set()
        queue = [artifact_id]
        while queue:
            current = queue.pop(0)
            if current in invalidated:
                continue
            invalidated.add(current)
            for rec in self._history:
                if rec.artifact_id == current:
                    rec.invalidated = True
                    rec.validation_status = ValidationStatus.FAILED
                elif current in rec.source_artifacts and rec.artifact_id not in invalidated:
                    queue.append(rec.artifact_id)
        return invalidated

    def tasks_depending_on_artifacts(self, artifact_ids: set[str]) -> set[str]:
        """Return task IDs that consumed any of `artifact_ids`."""
        affected: set[str] = set()
        for rec in self._history:
            if any(src in artifact_ids for src in rec.source_artifacts):
                affected.add(rec.task_id)
        return affected
