"""Test and tool runner executing strictly through Phase 6 UnifiedExecutionRuntime."""

from __future__ import annotations

import shutil
import uuid

from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.validation.schemas import ValidationCheck, ValidationStatus


class RuntimeTestRunner:
    """Runs configured test/check commands exclusively inside UnifiedExecutionRuntime."""

    def __init__(self, execution_runtime: UnifiedExecutionRuntime) -> None:
        self._runtime = execution_runtime

    async def run_command_check(
        self,
        *,
        check_id: str,
        command_args: list[str],
        project_id: str,
        execution_id: str,
        task_id: str,
        workspace_id: str,
        agent_id: str | None = None,
        check_type: str = "test",
        description: str = "",
        timeout_seconds: float | None = None,
    ) -> ValidationCheck:
        if not command_args:
            return ValidationCheck(
                check_id=check_id,
                check_type=check_type,  # type: ignore[arg-type]
                description=description,
                status=ValidationStatus.SKIPPED,
                validator_id="runtime_test_runner",
                error_details="Empty command_args.",
            )

        exe = command_args[0]
        if shutil.which(exe) is None:
            return ValidationCheck(
                check_id=check_id,
                check_type=check_type,  # type: ignore[arg-type]
                description=description or f"Run {exe}",
                status=ValidationStatus.SKIPPED,
                validator_id=f"tool:{exe}",
                actual_result="tool_unavailable",
                error_details=f"Optional tool '{exe}' is not installed/available on PATH.",
            )

        req = ExecutionRequest(
            request_id=f"val-{uuid.uuid4().hex[:10]}",
            domain=ExecutionDomain.SHELL,
            operation="run",
            payload={"args": command_args, "shell": "none"},
            workspace_id=workspace_id,
            project_id=project_id,
            execution_id=execution_id,
            task_id=task_id,
            agent_id=agent_id,
            timeout_seconds=timeout_seconds,
        )
        res = await self._runtime.execute(req)
        if res.status == ExecutionOutcomeStatus.SUCCEEDED:
            status = ValidationStatus.PASSED
        elif res.status in (
            ExecutionOutcomeStatus.DENIED,
            ExecutionOutcomeStatus.APPROVAL_REQUIRED,
        ):
            status = ValidationStatus.BLOCKED
        else:
            status = ValidationStatus.FAILED

        return ValidationCheck(
            check_id=check_id,
            check_type=check_type,  # type: ignore[arg-type]
            description=description or f"Run {' '.join(command_args)}",
            status=status,
            validator_id=f"runtime:{exe}",
            expected_result="exit_code==0",
            actual_result=f"exit_code={res.exit_code}, status={res.status.value}",
            output_ref=res.request_id,
            error_details=(res.stderr or res.error_message or "")[:500] or None,
            duration_ms=res.duration_ms,
        )
