"""Tests for isolated PythonExecutor and policy-checked ShellExecutor."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.execution.policy import ExecutionPolicy
from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager


def test_python_executor_success_error_artifact_and_timeout(tmp_path: Path) -> None:
    async def _run() -> None:
        wm = WorkspaceManager(tmp_path / "sandboxes")
        ws = wm.create_workspace(project_id="p1", workspace_id="ws-py")
        rt = UnifiedExecutionRuntime(
            wm,
            policy=ExecutionPolicy(allow_python=True, default_timeout_seconds=5.0),
        )

        # Success + artifact detection
        res = await rt.execute(
            ExecutionRequest(
                request_id="py-1",
                domain=ExecutionDomain.PYTHON,
                operation="run_code",
                payload={
                    "code": "open('out.txt', 'w').write('ok'); print('done')"
                },
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert res.status == ExecutionOutcomeStatus.SUCCEEDED
        assert "done" in res.stdout
        assert any(a.name == "out.txt" for a in res.artifacts)

        # Runtime error captured cleanly
        err = await rt.execute(
            ExecutionRequest(
                request_id="py-2",
                domain=ExecutionDomain.PYTHON,
                operation="run_code",
                payload={"code": "raise ValueError('boom')"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert err.status == ExecutionOutcomeStatus.FAILED
        assert err.exit_code != 0
        assert "ValueError" in err.stderr

        # Timeout
        to = await rt.execute(
            ExecutionRequest(
                request_id="py-3",
                domain=ExecutionDomain.PYTHON,
                operation="run_code",
                payload={"code": "import time; time.sleep(10)"},
                workspace_id=ws.workspace_id,
                project_id="p1",
                timeout_seconds=0.3,
            )
        )
        assert to.status == ExecutionOutcomeStatus.TIMEOUT

    asyncio.run(_run())


def test_shell_executor_powershell_and_command_policy(tmp_path: Path) -> None:
    async def _run() -> None:
        wm = WorkspaceManager(tmp_path / "sandboxes")
        ws = wm.create_workspace(project_id="p1", workspace_id="ws-sh")
        rt = UnifiedExecutionRuntime(
            wm,
            policy=ExecutionPolicy(allow_shell=True, default_timeout_seconds=15.0),
        )

        # Allowed command
        ok = await rt.execute(
            ExecutionRequest(
                request_id="sh-1",
                domain=ExecutionDomain.SHELL,
                operation="run",
                payload={"args": ["Write-Output", "hello-ps"], "shell": "powershell"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert ok.status == ExecutionOutcomeStatus.SUCCEEDED
        assert "hello-ps" in ok.stdout

        # Destructive command denied
        denied = await rt.execute(
            ExecutionRequest(
                request_id="sh-2",
                domain=ExecutionDomain.SHELL,
                operation="run",
                payload={"args": ["Remove-Item", "-Recurse", "foo"]},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert denied.status == ExecutionOutcomeStatus.POLICY_VIOLATION

        # Package install requires approval
        approval = await rt.execute(
            ExecutionRequest(
                request_id="sh-3",
                domain=ExecutionDomain.SHELL,
                operation="run",
                payload={"args": ["pip", "install", "something"]},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
        assert approval.status == ExecutionOutcomeStatus.APPROVAL_REQUIRED

    asyncio.run(_run())
