"""WorkspaceManager providing isolated project/task workspaces and safe path resolution."""

from __future__ import annotations

import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from app.core.exceptions import ValidationError
from app.execution.schemas import IsolationMode, WorkspaceRecord


class WorkspaceManager:
    """Manages workspace lifecycle, ownership, task-level isolation, and safe paths."""

    def __init__(
        self,
        base_dir: str | Path = "./workspace/sandboxes",
        *,
        persistence: Any | None = None,
    ) -> None:
        self._base_dir = Path(base_dir).resolve()
        self._base_dir.mkdir(parents=True, exist_ok=True)
        self._persistence = persistence
        self._workspaces: dict[str, WorkspaceRecord] = {}

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def create_workspace(
        self,
        *,
        project_id: str,
        workspace_id: str | None = None,
        execution_id: str | None = None,
        task_id: str | None = None,
        existing_path: str | Path | None = None,
        isolation_mode: IsolationMode = IsolationMode.ISOLATED_DIR,
        base_repo_path: str | Path | None = None,
        branch_name: str | None = None,
        is_temporary: bool = True,
    ) -> WorkspaceRecord:
        wid = workspace_id or f"ws-{uuid.uuid4().hex[:12]}"
        if wid in self._workspaces:
            raise ValidationError(f"Workspace ID '{wid}' already exists.")

        resolved_base_repo: str | None = None
        if base_repo_path is not None:
            resolved_base_repo = str(Path(base_repo_path).resolve())

        if existing_path is not None:
            target = Path(existing_path).resolve()
            if not target.exists() or not target.is_dir():
                raise ValidationError(
                    f"Existing workspace path does not exist or is not a directory: '{existing_path}'."
                )
            ws_path = target
            is_temporary = False
        elif isolation_mode == IsolationMode.GIT_WORKTREE:
            if not resolved_base_repo:
                raise ValidationError("base_repo_path is required for GIT_WORKTREE isolation.")
            repo = Path(resolved_base_repo)
            if not (repo / ".git").exists():
                raise ValidationError(
                    f"base_repo_path is not a Git repository: '{resolved_base_repo}'."
                )
            ws_path = (self._base_dir / wid).resolve()
            wt_branch = branch_name or f"orqestra/{wid}"
            proc = subprocess.run(
                ["git", "-C", str(repo), "worktree", "add", "-b", wt_branch, str(ws_path)],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode != 0:
                raise ValidationError(
                    f"Failed to create Git worktree for workspace '{wid}': {proc.stderr.strip()}"
                )
            branch_name = wt_branch
        else:
            ws_path = (self._base_dir / wid).resolve()
            ws_path.mkdir(parents=True, exist_ok=True)

        record = WorkspaceRecord(
            workspace_id=wid,
            project_id=project_id,
            execution_id=execution_id,
            task_id=task_id,
            path=str(ws_path),
            isolation_mode=isolation_mode,
            base_repo_path=resolved_base_repo,
            branch_name=branch_name,
            is_temporary=is_temporary,
            active=True,
        )
        self._workspaces[wid] = record
        if self._persistence is not None and hasattr(self._persistence, "save_workspace"):
            self._persistence.save_workspace(record)
        return record

    def get(self, workspace_id: str) -> WorkspaceRecord | None:
        if workspace_id in self._workspaces:
            return self._workspaces[workspace_id]
        if self._persistence is not None and hasattr(self._persistence, "get_workspace"):
            raw = self._persistence.get_workspace(workspace_id)
            if raw is not None:
                rec = WorkspaceRecord.model_validate(raw)
                self._workspaces[workspace_id] = rec
                return rec
        return None

    def require(
        self,
        workspace_id: str,
        *,
        project_id: str | None = None,
        execution_id: str | None = None,
        task_id: str | None = None,
    ) -> WorkspaceRecord:
        rec = self.get(workspace_id)
        if rec is None:
            raise ValidationError(f"Unknown workspace ID '{workspace_id}'.")
        if not rec.active:
            raise ValidationError(f"Workspace '{workspace_id}' is inactive or cleaned up.")
        if project_id is not None and rec.project_id != project_id:
            raise ValidationError(
                f"Workspace ownership mismatch: workspace '{workspace_id}' belongs to "
                f"project '{rec.project_id}', not '{project_id}'."
            )
        if execution_id is not None and rec.execution_id is not None and rec.execution_id != execution_id:
            raise ValidationError(
                f"Workspace ownership mismatch: workspace '{workspace_id}' belongs to "
                f"execution '{rec.execution_id}', not '{execution_id}'."
            )
        if task_id is not None and rec.task_id is not None and rec.task_id != task_id:
            raise ValidationError(
                f"Workspace ownership mismatch: workspace '{workspace_id}' belongs to "
                f"task '{rec.task_id}', not '{task_id}'."
            )
        return rec

    def resolve_path(self, workspace_id: str, rel_path: str) -> Path:
        """Resolve `rel_path` strictly inside the workspace root (blocks traversal & symlink escapes)."""
        record = self.require(workspace_id)
        root = Path(record.path).resolve()

        raw = rel_path.strip()
        if not raw:
            return root
        candidate_input = Path(raw)
        if candidate_input.is_absolute():
            raise ValidationError(f"Absolute paths are not allowed: '{rel_path}'.")
        if ".." in candidate_input.parts:
            raise ValidationError(f"Path traversal ('..') is not allowed: '{rel_path}'.")

        resolved = (root / candidate_input).resolve()
        if not resolved.is_relative_to(root):
            raise ValidationError(
                f"Resolved path escapes workspace '{workspace_id}' (possible symlink escape): '{rel_path}'."
            )
        return resolved

    def cleanup_workspace(self, workspace_id: str, *, force: bool = False) -> bool:
        """Clean up a temporary workspace (or Git worktree) and mark it inactive."""
        rec = self.get(workspace_id)
        if rec is None:
            return False
        ws_path = Path(rec.path)

        if rec.is_temporary or force:
            if rec.isolation_mode == IsolationMode.GIT_WORKTREE and rec.base_repo_path:
                subprocess.run(
                    ["git", "-C", rec.base_repo_path, "worktree", "remove", "--force", str(ws_path)],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            if ws_path.exists() and ws_path.resolve().is_relative_to(self._base_dir):
                shutil.rmtree(ws_path, ignore_errors=True)

        rec.active = False
        if self._persistence is not None and hasattr(self._persistence, "save_workspace"):
            self._persistence.save_workspace(rec)
        return True

    def list_workspaces(self, *, project_id: str | None = None) -> list[WorkspaceRecord]:
        items = list(self._workspaces.values())
        if project_id is not None:
            items = [w for w in items if w.project_id == project_id]
        return items
