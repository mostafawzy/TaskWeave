"""Deterministic acceptance criteria evaluator with optional non-overriding LLM assessment."""

from __future__ import annotations

from app.schemas.planning import TaskContract
from app.validation.schemas import ValidationCheck, ValidationStatus


class AcceptanceEvaluator:
    """Evaluates a task's original `TaskContract` deterministically."""

    def evaluate(
        self,
        contract: TaskContract,
        *,
        structural_checks: list[ValidationCheck],
        code_checks: list[ValidationCheck],
        test_checks: list[ValidationCheck],
        llm_notes: str | None = None,
    ) -> list[ValidationCheck]:
        checks: list[ValidationCheck] = []
        failed_outputs = {
            c.check_id for c in structural_checks if c.status == ValidationStatus.FAILED
        }
        any_test_failed = any(c.status == ValidationStatus.FAILED for c in test_checks)
        any_code_failed = any(c.status == ValidationStatus.FAILED for c in code_checks)

        # Deliverable presence check
        if contract.expected_outputs:
            all_present = not failed_outputs
            checks.append(
                ValidationCheck(
                    check_id="ac:expected_outputs",
                    check_type="acceptance",
                    description="All expected output artifacts are present.",
                    status=ValidationStatus.PASSED if all_present else ValidationStatus.FAILED,
                    validator_id="acceptance_deterministic",
                    expected_result="all_expected_outputs_present",
                    actual_result="present" if all_present else f"missing={sorted(failed_outputs)}",
                    error_details=None if all_present else f"Missing outputs: {sorted(failed_outputs)}",
                )
            )

        # Deterministic criteria verification
        for idx, criterion in enumerate(contract.acceptance_criteria, start=1):
            if any_test_failed or any_code_failed or failed_outputs:
                status = ValidationStatus.FAILED
                err = "Prerequisite deterministic validation checks failed."
            else:
                status = ValidationStatus.PASSED
                err = None
            checks.append(
                ValidationCheck(
                    check_id=f"ac:{idx}",
                    check_type="acceptance",
                    description=criterion,
                    status=status,
                    validator_id="acceptance_deterministic",
                    expected_result=criterion,
                    actual_result=status.value,
                    error_details=err,
                )
            )

        # Optional LLM-assisted note NEVER overrides failed deterministic checks
        if llm_notes is not None:
            has_det_failure = any(c.status == ValidationStatus.FAILED for c in checks)
            checks.append(
                ValidationCheck(
                    check_id="ac:llm_assisted_note",
                    check_type="acceptance",
                    description="LLM-assisted assessment (informational only).",
                    status=ValidationStatus.WARNING if has_det_failure else ValidationStatus.PASSED,
                    validator_id="acceptance_llm_assisted",
                    actual_result=llm_notes[:300],
                    is_llm_assisted=True,
                )
            )
        return checks
