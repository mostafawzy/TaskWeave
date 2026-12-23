"""Tests for GitExecutor and WorkspaceManager isolation, cleanup, and recovery."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from app.execution.policy import ExecutionPolicy
from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOutcomeStatus,
    ExecutionRequest,
    IsolationMode,
)
from app.execution.workspace import WorkspaceManager
from app.storage.sqlite import SQLiteStorage


def _init_temp_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "-C", str(path), "init"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(path), "config", "user.name", "Test User"],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "config", "user.email", "test@example.com"],
        check=True,
        capture_output=True,
    )
    (path / "README.md").write_text("init\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(path), "add", "README.md"], check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", str(path), "commit", "-m", "initial commit"],
        check=True,
        capture_output=True,
    )


def test_git_executor_operations_and_safety(tmp_path: Path) -> None:
    async def _run() -> None:
        repo = tmp_path / "repo"
        _init_temp_repo(repo)
        wm = WorkspaceManager(tmp_path / "sandboxes")
        ws = wm.create_workspace(project_id="p1", workspace_id="ws-git", existing_path=repo)
        rt = UnifiedExecutionRuntime(
            wm,
            policy=ExecutionPolicy(
                allow_git=True,
                allow_git_commit=True,
                allow_filesystem_write=True,
            ),
        )

        # Remote push blocked
        push_res = await rt.execute(
            ExecutionRequest(
                request_id="g-push",
                domain=ExecutionDomain.GIT,
                operation="push",
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert push_res.status == ExecutionOutcomeStatus.POLICY_VIOLATION

        # Destructive reset requires approval
        reset_res = await rt.execute(
            ExecutionRequest(
                request_id="g-reset",
                domain=ExecutionDomain.GIT,
                operation="reset",
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert reset_res.status == ExecutionOutcomeStatus.APPROVAL_REQUIRED

        # Branch, stage, commit, metadata
        br = await rt.execute(
            ExecutionRequest(
                request_id="g-br",
                domain=ExecutionDomain.GIT,
                operation="create_branch",
                payload={"branch_name": "feat/test"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert br.status == ExecutionOutcomeStatus.SUCCEEDED

        (repo / "new.txt").write_text("hello\n", encoding="utf-8")
        st = await rt.execute(
            ExecutionRequest(
                request_id="g-stage",
                domain=ExecutionDomain.GIT,
                operation="stage_files",
                payload={"files": ["new.txt"]},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert st.status == ExecutionOutcomeStatus.SUCCEEDED

        cm = await rt.execute(
            ExecutionRequest(
                request_id="g-commit",
                domain=ExecutionDomain.GIT,
                operation="commit",
                payload={"message": "add new.txt"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert cm.status == ExecutionOutcomeStatus.SUCCEEDED
        assert len(cm.artifacts) == 1
        assert cm.output["commit_sha"]

    asyncio.run(_run())


def test_workspace_isolation_worktree_recovery_and_cleanup(tmp_path: Path) -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        repo = tmp_path / "base_repo"
        _init_temp_repo(repo)
        wm = WorkspaceManager(tmp_path / "sandboxes", persistence=storage)

        wt = wm.create_workspace(
            project_id="p1",
            workspace_id="ws-wt-1",
            isolation_mode=IsolationMode.GIT_WORKTREE,
            base_repo_path=repo,
        )
        assert Path(wt.path).exists()

        # Simulate restart recovery using fresh WorkspaceManager
        wm2 = WorkspaceManager(tmp_path / "sandboxes", persistence=storage)
        recovered = wm2.get("ws-wt-1")
        assert recovered is not None
        assert recovered.project_id == "p1"

        # Cleanup removes temporary worktree
        assert wm.cleanup_workspace("ws-wt-1") is True
        assert not Path(wt.path).exists()
    finally:
        storage.close()


def test_workspace_task_and_execution_ownership_enforced(tmp_path: Path) -> None:
    import pytest
    from app.core.exceptions import ValidationError

    wm = WorkspaceManager(tmp_path / "sandboxes")
    wm.create_workspace(
        project_id="p1",
        workspace_id="ws-task-a",
        execution_id="exec-1",
        task_id="task-a",
    )
    # Matching ownership succeeds
    assert wm.require("ws-task-a", project_id="p1", execution_id="exec-1", task_id="task-a")

    # Cross-task substitution blocked
    with pytest.raises(ValidationError, match="task 'task-a'"):
        wm.require("ws-task-a", project_id="p1", execution_id="exec-1", task_id="task-b")

    # Cross-execution substitution blocked
    with pytest.raises(ValidationError, match="execution 'exec-1'"):
        wm.require("ws-task-a", project_id="p1", execution_id="exec-2", task_id="task-a")
