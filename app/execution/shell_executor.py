"""Controlled ShellExecutor supporting explicit PowerShell on Windows."""

from __future__ import annotations

import asyncio
import shutil
import time
from pathlib import Path

from app.execution.policy import ExecutionPolicy, build_sanitized_env
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOperationResult,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager


def _truncate(text: str, limit: int) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit], True


class ShellExecutor:
    """Executes policy-approved commands via argument lists inside a workspace."""

    def __init__(self, workspace_manager: WorkspaceManager) -> None:
        self._workspaces = workspace_manager

    def _resolve_powershell(self) -> str:
        for candidate in ("pwsh", "powershell", "powershell.exe"):
            found = shutil.which(candidate)
            if found:
                return found
        return "powershell.exe"

    async def execute(
        self,
        request: ExecutionRequest,
        policy: ExecutionPolicy,
    ) -> ExecutionOperationResult:
        start = time.perf_counter()
        op = request.operation.strip().lower()
        if not policy.allow_shell:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.DENIED,
                error_category="policy_denied",
                error_message="Shell execution is disabled by ExecutionPolicy.",
            )

        ws = self._workspaces.require(request.workspace_id, project_id=request.project_id)
        ws_root = Path(ws.path).resolve()
        timeout = policy.resolve_timeout(request.timeout_seconds)

        raw_args = request.payload.get("args")
        if not isinstance(raw_args, list) or not raw_args:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.FAILED,
                error_category="invalid_command",
                error_message="Shell execution requires a non-empty argument list 'args'.",
            )
        args = [str(a) for a in raw_args]

        verdict, reason = policy.classify_shell_command(args)
        if verdict == "denied":
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.POLICY_VIOLATION,
                error_category="command_denied",
                error_message=reason,
            )
        if verdict == "approval_required" and not request.human_approved:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.APPROVAL_REQUIRED,
                error_category="approval_required",
                error_message=reason,
            )

        shell = str(request.payload.get("shell") or policy.default_shell).lower()
        if shell == "powershell":
            ps_exe = self._resolve_powershell()
            if len(args) == 1:
                exec_cmd = [ps_exe, "-NoProfile", "-NonInteractive", "-Command", args[0]]
            else:
                escaped = " ".join(
                    f"'{a.replace(chr(39), chr(39)*2)}'" if " " in a else a for a in args
                )
                exec_cmd = [ps_exe, "-NoProfile", "-NonInteractive", "-Command", escaped]
        elif shell == "none":
            exec_cmd = args
        else:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.FAILED,
                error_category="unsupported_shell",
                error_message=f"Unsupported shell selection '{shell}'. Use 'powershell' or 'none'.",
            )

        env = build_sanitized_env(request.payload.get("env"))
        try:
            proc = await asyncio.create_subprocess_exec(
                *exec_cmd,
                cwd=str(ws_root),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError as exc:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.FAILED,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category="spawn_failed",
                error_message=str(exc),
            )

        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.SHELL,
                operation=op,
                status=ExecutionOutcomeStatus.TIMEOUT,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category="execution_timeout",
                error_message=f"Shell command timed out after {timeout}s.",
            )
        except asyncio.CancelledError:
            proc.kill()
            await proc.communicate()
            raise

        stdout, trunc_out = _truncate(stdout_b.decode("utf-8", errors="replace"), policy.max_output_chars)
        stderr, trunc_err = _truncate(stderr_b.decode("utf-8", errors="replace"), policy.max_output_chars)
        exit_code = proc.returncode
        return ExecutionOperationResult(
            request_id=request.request_id,
            domain=ExecutionDomain.SHELL,
            operation=op,
            status=(
                ExecutionOutcomeStatus.SUCCEEDED
                if exit_code == 0
                else ExecutionOutcomeStatus.FAILED
            ),
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
            truncated=trunc_out or trunc_err,
            error_category=None if exit_code == 0 else "shell_exit_nonzero",
            error_message=None if exit_code == 0 else f"Command exited with code {exit_code}.",
            metadata={"shell": shell, "command_verdict": verdict},
        )
