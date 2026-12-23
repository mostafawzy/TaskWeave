"""Failure classification preserving evidence and separating hypotheses from fact."""

from __future__ import annotations

import uuid
from typing import Any

from app.validation.schemas import (
    FailureCategory,
    FailureRecord,
    FailureSeverity,
    RecoveryAction,
    ValidationResult,
    ValidationStatus,
)


class FailureAnalyzer:
    """Classifies execution or validation failures with evidence and retryability."""

    def __init__(self, persistence: Any | None = None) -> None:
        self._persistence = persistence

    def analyze_validation_failure(
        self,
        validation_result: ValidationResult,
        *,
        affected_tasks: list[str] | None = None,
    ) -> FailureRecord:
        failed_checks = [
            c
            for c in validation_result.checks
            if c.status in (ValidationStatus.FAILED, ValidationStatus.BLOCKED)
        ]
        evidence = [
            f"{c.check_id} ({c.check_type}): {c.error_details or c.actual_result}"
            for c in failed_checks
        ]
        affected_artifacts = [
            c.check_id[len("struct:") :]
            for c in failed_checks
            if c.check_id.startswith("struct:")
        ]

        joined = " ".join(evidence).lower()
        category = FailureCategory.UNKNOWN_FAILURE
        severity = FailureSeverity.MEDIUM
        retryable = False
        hypothesis = "Insufficient evidence to isolate a specific root cause."
        confidence = 0.4
        recommended = RecoveryAction.REPLAN

        if any(c.status == ValidationStatus.BLOCKED for c in failed_checks):
            category = FailureCategory.PERMISSION_DENIED
            severity = FailureSeverity.HIGH
            retryable = False
            hypothesis = "Validation check was blocked by execution policy or missing approval."
            confidence = 0.9
            recommended = RecoveryAction.ESCALATE_HUMAN
        elif any(c.check_id.startswith("struct:") for c in failed_checks):
            category = FailureCategory.MISSING_ARTIFACT
            severity = FailureSeverity.HIGH
            retryable = True
            hypothesis = "One or more expected output artifacts were not created inside the workspace."
            confidence = 0.85
            recommended = RecoveryAction.REPAIR_TASK
        elif "syntaxerror" in joined:
            category = FailureCategory.CODE_ERROR
            severity = FailureSeverity.HIGH
            retryable = True
            hypothesis = "Generated Python code contains a syntax error."
            confidence = 0.9
            recommended = RecoveryAction.REPAIR_TASK
        elif "modulenotfounderror" in joined or "importerror" in joined:
            category = FailureCategory.IMPORT_ERROR
            severity = FailureSeverity.HIGH
            retryable = True
            hypothesis = "Code references a missing module or invalid import path."
            confidence = 0.8
            recommended = RecoveryAction.REPAIR_TASK
        elif "timeout" in joined:
            category = FailureCategory.EXECUTION_TIMEOUT
            severity = FailureSeverity.MEDIUM
            retryable = True
            hypothesis = "Validation or test command exceeded its configured timeout."
            confidence = 0.85
            recommended = RecoveryAction.RETRY_TASK
        elif any(c.check_type == "test" for c in failed_checks):
            category = FailureCategory.TEST_FAILURE
            severity = FailureSeverity.HIGH
            retryable = True
            hypothesis = "Automated tests failed against the produced workspace state."
            confidence = 0.8
            recommended = RecoveryAction.REPAIR_TASK
        elif any(c.check_type == "acceptance" for c in failed_checks):
            category = FailureCategory.ACCEPTANCE_CRITERIA_FAILURE
            severity = FailureSeverity.HIGH
            retryable = False
            hypothesis = "One or more TaskContract acceptance criteria were not satisfied."
            confidence = 0.75
            recommended = RecoveryAction.REPLAN

        record = FailureRecord(
            failure_id=f"fail-{uuid.uuid4().hex[:12]}",
            task_id=validation_result.task_id,
            execution_id=validation_result.execution_id,
            category=category,
            severity=severity,
            retryable=retryable,
            affected_artifacts=affected_artifacts,
            affected_tasks=list(affected_tasks or []),
            evidence=evidence,
            root_cause_hypothesis=hypothesis,
            confidence=confidence,
            recommended_action=recommended,
        )
        if self._persistence is not None and hasattr(self._persistence, "save_failure_record"):
            self._persistence.save_failure_record(record)
        return record
