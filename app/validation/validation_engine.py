"""ValidationEngine coordinating structural, syntax, test, provenance, and acceptance checks."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.logging import get_logger
from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.workspace import WorkspaceManager
from app.validation.acceptance_evaluator import AcceptanceEvaluator
from app.validation.provenance import ProvenanceManager
from app.validation.schemas import (
    ArtifactProvenanceRecord,
    ValidationCheck,
    ValidationEvent,
    ValidationRequest,
    ValidationResult,
    ValidationStatus,
)
from app.validation.test_runner import RuntimeTestRunner
from app.validation.validators import (
    validate_expected_artifacts,
    validate_python_syntax,
)

logger = get_logger("validation.engine")


class ValidationEngine:
    """Validates actual workspace state; never trusts agent self-reported success."""

    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        *,
        execution_runtime: UnifiedExecutionRuntime | None = None,
        provenance_manager: ProvenanceManager | None = None,
        acceptance_evaluator: AcceptanceEvaluator | None = None,
        persistence: Any | None = None,
    ) -> None:
        self._workspaces = workspace_manager
        self._test_runner = RuntimeTestRunner(execution_runtime) if execution_runtime else None
        self._provenance = provenance_manager or ProvenanceManager(persistence=persistence)
        self._acceptance = acceptance_evaluator or AcceptanceEvaluator()
        self._persistence = persistence

    @property
    def provenance(self) -> ProvenanceManager:
        return self._provenance

    def _emit_event(
        self,
        req: ValidationRequest,
        event_type: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        event = ValidationEvent(
            event_type=event_type,
            project_id=req.project_id,
            execution_id=req.execution_id,
            task_id=req.task_id,
            agent_id=req.agent_id,
            dag_revision=req.dag_revision,
            message=message,
            details=details or {},
        )
        logger.info(
            message,
            extra={"event": event_type, "execution_id": req.execution_id},
        )
        if self._persistence is not None and hasattr(self._persistence, "save_execution_event"):
            pass  # Dedicated validation records are persisted via save_validation_result

    async def validate(self, request: ValidationRequest) -> ValidationResult:
        started_at = datetime.now(timezone.utc)
        t0 = time.perf_counter()
        validation_id = f"val-{uuid.uuid4().hex[:12]}"
        self._emit_event(
            request,
            "validation_started",
            f"Validating task '{request.task_id}' (rev {request.dag_revision})",
        )

        expected = list(
            dict.fromkeys(
                list(request.expected_artifacts)
                + list(request.task_contract.expected_outputs)
            )
        )
        structural_checks = validate_expected_artifacts(
            self._workspaces, request.workspace_id, expected
        )

        # Register provenance for every existing expected artifact
        provenance_records: list[ArtifactProvenanceRecord] = []
        for check in structural_checks:
            if check.status == ValidationStatus.PASSED and check.check_id.startswith("struct:"):
                rel = check.check_id[len("struct:") :]
                rec = self._provenance.register_artifact(
                    artifact_id=f"art:{request.project_id}:{rel}",
                    project_id=request.project_id,
                    execution_id=request.execution_id,
                    task_id=request.task_id,
                    agent_id=request.agent_id,
                    workspace_id=request.workspace_id,
                    workspace_manager=self._workspaces,
                    file_path=rel,
                    dag_revision=request.dag_revision,
                    source_artifacts=list(request.task_contract.inputs),
                    validation_status=ValidationStatus.PASSED,
                )
                provenance_records.append(rec)

        code_checks: list[ValidationCheck] = []
        if request.check_python_syntax:
            py_targets = [p for p in expected if p.lower().endswith(".py")] or None
            code_checks = validate_python_syntax(
                self._workspaces, request.workspace_id, file_paths=py_targets
            )

        test_checks: list[ValidationCheck] = []
        if request.test_command_args:
            if self._test_runner is None:
                test_checks.append(
                    ValidationCheck(
                        check_id="test:configured",
                        check_type="test",
                        description="Run configured test command via UnifiedExecutionRuntime.",
                        status=ValidationStatus.SKIPPED,
                        validator_id="runtime_test_runner",
                        error_details="No UnifiedExecutionRuntime configured on ValidationEngine.",
                    )
                )
            else:
                test_check = await self._test_runner.run_command_check(
                    check_id="test:configured",
                    command_args=request.test_command_args,
                    project_id=request.project_id,
                    execution_id=request.execution_id,
                    task_id=request.task_id,
                    workspace_id=request.workspace_id,
                    agent_id=request.agent_id,
                )
                test_checks.append(test_check)

        acceptance_checks = self._acceptance.evaluate(
            request.task_contract,
            structural_checks=structural_checks,
            code_checks=code_checks,
            test_checks=test_checks,
        )

        all_checks = structural_checks + code_checks + test_checks + acceptance_checks
        passed = [c.check_id for c in all_checks if c.status == ValidationStatus.PASSED]
        failed = [c.check_id for c in all_checks if c.status == ValidationStatus.FAILED]
        warnings = [
            c.description or c.check_id
            for c in all_checks
            if c.status == ValidationStatus.WARNING
        ]
        errors = [
            c.error_details or f"Check '{c.check_id}' failed."
            for c in all_checks
            if c.status in (ValidationStatus.FAILED, ValidationStatus.BLOCKED)
        ]

        if failed:
            overall = ValidationStatus.FAILED
            event_type = "validation_failed"
        elif any(c.status == ValidationStatus.BLOCKED for c in all_checks):
            overall = ValidationStatus.BLOCKED
            event_type = "validation_failed"
        elif warnings:
            overall = ValidationStatus.WARNING
            event_type = "validation_completed"
        else:
            overall = ValidationStatus.PASSED
            event_type = "validation_completed"

        result = ValidationResult(
            validation_id=validation_id,
            task_id=request.task_id,
            execution_id=request.execution_id,
            project_id=request.project_id,
            dag_revision=request.dag_revision,
            status=overall,
            checks=all_checks,
            passed_checks=passed,
            failed_checks=failed,
            warnings=warnings,
            errors=errors,
            provenance_records=provenance_records,
            duration_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            started_at=started_at,
            completed_at=datetime.now(timezone.utc),
        )
        if self._persistence is not None and hasattr(self._persistence, "save_validation_result"):
            self._persistence.save_validation_result(result)
        self._emit_event(
            request,
            event_type,
            f"Validation for '{request.task_id}' finished with status {overall.value}",
        )
        return result
