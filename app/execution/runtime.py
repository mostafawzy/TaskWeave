"""Central UnifiedExecutionRuntime dispatcher enforcing permissions, workspace, and policy."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from app.agents.permissions import AgentCapability, PermissionsManager
from app.core.exceptions import ValidationError
from app.core.logging import get_logger, redact_secrets
from app.execution.filesystem import FilesystemExecutor
from app.execution.git_executor import GitExecutor
from app.execution.policy import ExecutionPolicy
from app.execution.python_executor import PythonExecutor
from app.execution.schemas import (
    ExecutionAuditEvent,
    ExecutionDomain,
    ExecutionOperationResult,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.shell_executor import ShellExecutor
from app.execution.workspace import WorkspaceManager

logger = get_logger("execution.runtime")

_READ_FS_OPS = frozenset({"list_dir", "read_file", "search_files", "search_contents", "stat"})


def _required_capability(request: ExecutionRequest) -> AgentCapability:
    if request.domain == ExecutionDomain.FILESYSTEM:
        if request.operation.strip().lower() in _READ_FS_OPS:
            return AgentCapability.ARTIFACT_READ
        return AgentCapability.FILESYSTEM_WRITE
    if request.domain == ExecutionDomain.PYTHON:
        return AgentCapability.SHELL_EXECUTION
    if request.domain == ExecutionDomain.SHELL:
        return AgentCapability.SHELL_EXECUTION
    return AgentCapability.GIT_OPERATIONS


class UnifiedExecutionRuntime:
    """Single execution entry point for Filesystem, Python, Shell, and Git operations."""

    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        *,
        policy: ExecutionPolicy | None = None,
        persistence: Any | None = None,
    ) -> None:
        self._workspaces = workspace_manager
        self._policy = policy or ExecutionPolicy()
        self._persistence = persistence
        self._fs = FilesystemExecutor(workspace_manager)
        self._python = PythonExecutor(workspace_manager)
        self._shell = ShellExecutor(workspace_manager)
        self._git = GitExecutor(workspace_manager)

    @property
    def policy(self) -> ExecutionPolicy:
        return self._policy

    @property
    def workspace_manager(self) -> WorkspaceManager:
        return self._workspaces

    def _emit_audit(
        self,
        request: ExecutionRequest,
        result: ExecutionOperationResult,
        decision: str,
    ) -> None:
        event = ExecutionAuditEvent(
            request_id=request.request_id,
            project_id=request.project_id,
            execution_id=request.execution_id,
            task_id=request.task_id,
            agent_id=request.agent_id,
            workspace_id=request.workspace_id,
            domain=request.domain,
            operation=request.operation,
            status=result.status,
            decision=decision,  # type: ignore[arg-type]
            duration_ms=result.duration_ms,
            error_category=result.error_category,
            message=redact_secrets(result.error_message or f"{request.domain.value}.{request.operation} -> {result.status.value}"),
        )
        logger.info(
            event.message,
            extra={
                "event": f"execution_{request.domain.value}_{request.operation}",
                "request_id": request.request_id,
                "execution_id": request.execution_id,
                "error_category": result.error_category,
            },
        )
        if self._persistence is not None:
            if hasattr(self._persistence, "save_execution_operation"):
                self._persistence.save_execution_operation(request, result)
            if hasattr(self._persistence, "save_execution_audit_event"):
                self._persistence.save_execution_audit_event(event)

    async def execute(
        self,
        request: ExecutionRequest,
        *,
        permissions: PermissionsManager | None = None,
        policy_override: ExecutionPolicy | None = None,
    ) -> ExecutionOperationResult:
        start = time.perf_counter()
        active_policy = policy_override or self._policy

        # 1. Agent capability authorization at execution time (default-deny)
        if permissions is not None:
            cap = _required_capability(request)
            perm = permissions.check(cap)
            if not perm.allowed:
                # Allow human-approved ops when the only blocker is approval_required
                if not (perm.status == "approval_required" and request.human_approved):
                    status = (
                        ExecutionOutcomeStatus.APPROVAL_REQUIRED
                        if perm.status == "approval_required"
                        else ExecutionOutcomeStatus.DENIED
                    )
                    res = ExecutionOperationResult(
                        request_id=request.request_id,
                        domain=request.domain,
                        operation=request.operation,
                        status=status,
                        duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                        error_category=perm.status,
                        error_message=perm.reason,
                    )
                    self._emit_audit(
                        request,
                        res,
                        "approval_required" if status == ExecutionOutcomeStatus.APPROVAL_REQUIRED else "denied",
                    )
                    return res

        # 2. Workspace existence & project/execution/task ownership verification
        try:
            self._workspaces.require(
                request.workspace_id,
                project_id=request.project_id,
                execution_id=request.execution_id,
                task_id=request.task_id,
            )
        except ValidationError as exc:
            res = ExecutionOperationResult(
                request_id=request.request_id,
                domain=request.domain,
                operation=request.operation,
                status=ExecutionOutcomeStatus.POLICY_VIOLATION,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category="workspace_violation",
                error_message=str(exc),
            )
            self._emit_audit(request, res, "policy_violation")
            return res

        # 3. Dispatch to internal executor
        try:
            if request.domain == ExecutionDomain.FILESYSTEM:
                res = await asyncio.to_thread(self._fs.execute, request, active_policy)
            elif request.domain == ExecutionDomain.PYTHON:
                res = await self._python.execute(request, active_policy)
            elif request.domain == ExecutionDomain.SHELL:
                res = await self._shell.execute(request, active_policy)
            elif request.domain == ExecutionDomain.GIT:
                res = await asyncio.to_thread(self._git.execute, request, active_policy)
            else:
                res = ExecutionOperationResult(
                    request_id=request.request_id,
                    domain=request.domain,
                    operation=request.operation,
                    status=ExecutionOutcomeStatus.FAILED,
                    error_category="unsupported_domain",
                    error_message=f"Unsupported execution domain '{request.domain}'.",
                )
        except asyncio.CancelledError:
            res = ExecutionOperationResult(
                request_id=request.request_id,
                domain=request.domain,
                operation=request.operation,
                status=ExecutionOutcomeStatus.CANCELLED,
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category="cancelled",
                error_message="Execution cancelled.",
            )
            self._emit_audit(request, res, "allowed")
            raise

        # Redact any accidental secret patterns from captured output
        if res.stdout:
            res.stdout = redact_secrets(res.stdout)
        if res.stderr:
            res.stderr = redact_secrets(res.stderr)

        decision_label = (
            "policy_violation"
            if res.status == ExecutionOutcomeStatus.POLICY_VIOLATION
            else "approval_required"
            if res.status == ExecutionOutcomeStatus.APPROVAL_REQUIRED
            else "denied"
            if res.status == ExecutionOutcomeStatus.DENIED
            else "allowed"
        )
        self._emit_audit(request, res, decision_label)
        return res
