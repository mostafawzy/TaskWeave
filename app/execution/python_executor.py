"""Isolated subprocess Python executor confined to a workspace directory.

Security note: A subprocess with sanitized env and timeout is a process
isolation boundary, NOT a hardened OS/container sandbox.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

from app.core.exceptions import ValidationError
from app.execution.policy import ExecutionPolicy, build_sanitized_env
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOperationResult,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager
from app.schemas.execution import ArtifactReference


def _snapshot_files(root: Path) -> set[str]:
    files: set[str] = set()
    for p in root.rglob("*"):
        if p.is_file():
            files.add(p.relative_to(root).as_posix())
    return files


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit], True


class PythonExecutor:
    """Runs Python scripts or inline code inside a separate subprocess."""

    def __init__(self, workspace_manager: WorkspaceManager, python_executable: str | None = None) -> None:
        self._workspaces = workspace_manager
        self._python = python_executable or sys.executable

    async def execute(
        self,
        request: ExecutionRequest,
        policy: ExecutionPolicy,
    ) -> ExecutionOperationResult:
        start = time.perf_counter()
        op = request.operation.strip().lower()
        if not policy.allow_python:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.PYTHON,
                operation=op,
                status=ExecutionOutcomeStatus.DENIED,
                error_category="policy_denied",
                error_message="Python execution is disabled by ExecutionPolicy.",
            )

        ws = self._workspaces.require(request.workspace_id, project_id=request.project_id)
        ws_root = Path(ws.path).resolve()
        timeout = policy.resolve_timeout(request.timeout_seconds)

        if op == "run_script":
            script_rel = str(request.payload.get("script_path", ""))
            try:
                script_path = self._workspaces.resolve_path(request.workspace_id, script_rel)
            except ValidationError as exc:
                return ExecutionOperationResult(
                    request_id=request.request_id,
                    domain=ExecutionDomain.PYTHON,
                    operation=op,
                    status=ExecutionOutcomeStatus.POLICY_VIOLATION,
                    error_category="path_violation",
                    error_message=str(exc),
                )
            if not script_path.exists() or not script_path.is_file():
                return ExecutionOperationResult(
                    request_id=request.request_id,
                    domain=ExecutionDomain.PYTHON,
                    operation=op,
                    status=ExecutionOutcomeStatus.FAILED,
                    error_category="not_found",
                    error_message=f"Python script not found: '{script_rel}'.",
                )
            extra_args = [str(a) for a in request.payload.get("args", [])]
            cmd = [self._python, "-I", str(script_path), *extra_args]
        elif op == "run_code":
            code = str(request.payload.get("code", ""))
            if not code.strip():
                return ExecutionOperationResult(
                    request_id=request.request_id,
                    domain=ExecutionDomain.PYTHON,
                    operation=op,
                    status=ExecutionOutcomeStatus.FAILED,
                    error_category="empty_code",
                    error_message="run_code requires non-empty 'code'.",
                )
            cmd = [self._python, "-I", "-c", code]
        else:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.PYTHON,
                operation=op,
                status=ExecutionOutcomeStatus.FAILED,
                error_category="unsupported_operation",
                error_message=f"Unsupported Python operation '{op}'.",
            )

        before_files = _snapshot_files(ws_root)
        env = build_sanitized_env(request.payload.get("env"))
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(ws_root),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.PYTHON,
                operation=op,
                status=ExecutionOutcomeStatus.TIMEOUT,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category="execution_timeout",
                error_message=f"Python execution timed out after {timeout}s.",
            )
        except asyncio.CancelledError:
            proc.kill()
            await proc.communicate()
            raise

        stdout_raw = stdout_b.decode("utf-8", errors="replace")
        stderr_raw = stderr_b.decode("utf-8", errors="replace")
        stdout, trunc_out = _truncate(stdout_raw, policy.max_output_chars)
        stderr, trunc_err = _truncate(stderr_raw, policy.max_output_chars)

        after_files = _snapshot_files(ws_root)
        new_files = sorted(after_files - before_files)
        artifacts = [
            ArtifactReference(
                artifact_id=f"py:{request.workspace_id}:{rel}",
                name=Path(rel).name,
                artifact_type="file_created",
                path_or_uri=rel,
                metadata={"generated_by": request.request_id},
            )
            for rel in new_files
        ]

        exit_code = proc.returncode
        status = (
            ExecutionOutcomeStatus.SUCCEEDED
            if exit_code == 0
            else ExecutionOutcomeStatus.FAILED
        )
        return ExecutionOperationResult(
            request_id=request.request_id,
            domain=ExecutionDomain.PYTHON,
            operation=op,
            status=status,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            artifacts=artifacts,
            duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
            truncated=trunc_out or trunc_err,
            error_category=None if exit_code == 0 else "python_exit_nonzero",
            error_message=None if exit_code == 0 else f"Python exited with code {exit_code}.",
        )
