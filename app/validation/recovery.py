"""Policy-driven, bounded RecoveryManager."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.planning import TaskContract
from app.validation.schemas import (
    FailureCategory,
    FailureRecord,
    RecoveryAction,
    RecoveryAttempt,
)


class RecoveryPolicy(BaseModel):
    """Configurable per-task and execution-wide recovery budgets."""

    model_config = ConfigDict(extra="forbid")

    max_attempts_per_task: int = Field(default=2, ge=0, le=10)
    max_total_execution_retries: int = Field(default=5, ge=0, le=50)
    base_backoff_seconds: float = Field(default=0.0, ge=0.0, le=60.0)
    allow_repair: bool = True
    allow_replan: bool = True
    retryable_categories: frozenset[FailureCategory] = Field(
        default_factory=lambda: frozenset(
            {
                FailureCategory.EXECUTION_TIMEOUT,
                FailureCategory.LLM_PROVIDER_FAILURE,
                FailureCategory.ENVIRONMENT_FAILURE,
            }
        )
    )
    repairable_categories: frozenset[FailureCategory] = Field(
        default_factory=lambda: frozenset(
            {
                FailureCategory.CODE_ERROR,
                FailureCategory.TEST_FAILURE,
                FailureCategory.IMPORT_ERROR,
                FailureCategory.MISSING_ARTIFACT,
                FailureCategory.INVALID_ARTIFACT,
            }
        )
    )
    human_approval_categories: frozenset[FailureCategory] = Field(
        default_factory=lambda: frozenset(
            {
                FailureCategory.PERMISSION_DENIED,
                FailureCategory.WORKSPACE_CONFLICT,
                FailureCategory.INTEGRATION_CONFLICT,
            }
        )
    )


class RecoveryManager:
    """Chooses bounded, auditable recovery actions without hardcoded agent roles."""

    def __init__(
        self,
        policy: RecoveryPolicy | None = None,
        *,
        persistence: Any | None = None,
    ) -> None:
        self._policy = policy or RecoveryPolicy()
        self._persistence = persistence
        self._task_attempts: dict[tuple[str, str], int] = {}
        self._execution_retries: dict[str, int] = {}
        self._history: list[RecoveryAttempt] = []

    @property
    def history(self) -> list[RecoveryAttempt]:
        return list(self._history)

    def _record(
        self,
        *,
        failure: FailureRecord,
        action: RecoveryAction,
        attempt_number: int,
        reason: str,
        backoff: float = 0.0,
        requires_approval: bool = False,
        repair_context: dict[str, Any] | None = None,
    ) -> RecoveryAttempt:
        attempt = RecoveryAttempt(
            attempt_id=f"rec-{uuid.uuid4().hex[:12]}",
            execution_id=failure.execution_id,
            task_id=failure.task_id,
            failure_id=failure.failure_id,
            action=action,
            attempt_number=attempt_number,
            reason=reason,
            backoff_seconds=backoff,
            requires_human_approval=requires_approval,
            repair_context=repair_context or {},
        )
        self._history.append(attempt)
        if self._persistence is not None and hasattr(self._persistence, "save_recovery_attempt"):
            self._persistence.save_recovery_attempt(attempt)
        return attempt

    def decide(
        self,
        failure: FailureRecord,
        *,
        task_contract: TaskContract | None = None,
        prior_output_excerpt: str = "",
    ) -> RecoveryAttempt:
        key = (failure.execution_id, failure.task_id)
        used_for_task = self._task_attempts.get(key, 0)
        used_for_exec = self._execution_retries.get(failure.execution_id, 0)
        next_attempt = used_for_task + 1

        if failure.category in self._policy.human_approval_categories:
            return self._record(
                failure=failure,
                action=RecoveryAction.ESCALATE_HUMAN,
                attempt_number=next_attempt,
                reason=f"Category '{failure.category.value}' requires human approval.",
                requires_approval=True,
            )

        budget_remaining = (
            used_for_task < self._policy.max_attempts_per_task
            and used_for_exec < self._policy.max_total_execution_retries
        )

        if budget_remaining and failure.category in self._policy.retryable_categories:
            self._task_attempts[key] = next_attempt
            self._execution_retries[failure.execution_id] = used_for_exec + 1
            backoff = self._policy.base_backoff_seconds * (2 ** used_for_task)
            return self._record(
                failure=failure,
                action=RecoveryAction.RETRY_TASK,
                attempt_number=next_attempt,
                reason=f"Transient failure '{failure.category.value}' eligible for bounded retry.",
                backoff=backoff,
            )

        if (
            budget_remaining
            and self._policy.allow_repair
            and failure.category in self._policy.repairable_categories
        ):
            self._task_attempts[key] = next_attempt
            self._execution_retries[failure.execution_id] = used_for_exec + 1
            repair_ctx = {
                "objective": task_contract.objective if task_contract else "",
                "acceptance_criteria": (
                    list(task_contract.acceptance_criteria) if task_contract else []
                ),
                "evidence": failure.evidence[:10],
                "hypothesis": failure.root_cause_hypothesis,
                "prior_output_excerpt": prior_output_excerpt[:1000],
                "affected_artifacts": failure.affected_artifacts,
            }
            return self._record(
                failure=failure,
                action=RecoveryAction.REPAIR_TASK,
                attempt_number=next_attempt,
                reason=f"Repairable failure '{failure.category.value}' scheduled for bounded repair.",
                repair_context=repair_ctx,
            )

        if self._policy.allow_replan:
            return self._record(
                failure=failure,
                action=RecoveryAction.REPLAN,
                attempt_number=next_attempt,
                reason=(
                    f"Retries exhausted or non-retryable failure '{failure.category.value}'; "
                    "requesting partial DAG replanning."
                ),
            )

        return self._record(
            failure=failure,
            action=RecoveryAction.ABORT_FAILED,
            attempt_number=next_attempt,
            reason=f"Recovery exhausted for failure '{failure.category.value}'.",
        )
