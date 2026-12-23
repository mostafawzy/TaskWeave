"""Task execution state machine and metadata records for Phase 5.

Kept strictly separate from `AgentLifecycleState` and Phase 1 `TaskStatus`.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ValidationError


class TaskExecutionStatus(str, Enum):
    """Lifecycle states of a scheduled task execution attempt."""

    PENDING = "PENDING"
    READY = "READY"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"
    RETRYING = "RETRYING"


TERMINAL_TASK_STATES: frozenset[TaskExecutionStatus] = frozenset(
    {
        TaskExecutionStatus.SUCCEEDED,
        TaskExecutionStatus.BLOCKED,
        TaskExecutionStatus.SKIPPED,
        TaskExecutionStatus.CANCELLED,
    }
)

VALID_TASK_TRANSITIONS: dict[TaskExecutionStatus, frozenset[TaskExecutionStatus]] = {
    TaskExecutionStatus.PENDING: frozenset(
        {
            TaskExecutionStatus.READY,
            TaskExecutionStatus.BLOCKED,
            TaskExecutionStatus.SKIPPED,
            TaskExecutionStatus.CANCELLED,
        }
    ),
    TaskExecutionStatus.READY: frozenset(
        {
            TaskExecutionStatus.QUEUED,
            TaskExecutionStatus.BLOCKED,
            TaskExecutionStatus.SKIPPED,
            TaskExecutionStatus.CANCELLED,
        }
    ),
    TaskExecutionStatus.QUEUED: frozenset(
        {
            TaskExecutionStatus.RUNNING,
            TaskExecutionStatus.FAILED,
            TaskExecutionStatus.CANCELLED,
        }
    ),
    TaskExecutionStatus.RUNNING: frozenset(
        {
            TaskExecutionStatus.SUCCEEDED,
            TaskExecutionStatus.FAILED,
            TaskExecutionStatus.CANCELLED,
        }
    ),
    TaskExecutionStatus.FAILED: frozenset(
        {
            TaskExecutionStatus.RETRYING,
            TaskExecutionStatus.CANCELLED,
        }
    ),
    TaskExecutionStatus.RETRYING: frozenset(
        {
            TaskExecutionStatus.QUEUED,
            TaskExecutionStatus.FAILED,
            TaskExecutionStatus.CANCELLED,
        }
    ),
    TaskExecutionStatus.SUCCEEDED: frozenset(),
    TaskExecutionStatus.BLOCKED: frozenset(),
    TaskExecutionStatus.SKIPPED: frozenset(),
    TaskExecutionStatus.CANCELLED: frozenset(),
}


def validate_task_transition(
    current: TaskExecutionStatus,
    target: TaskExecutionStatus,
    *,
    task_id: str = "",
) -> None:
    """Raise ValidationError if `current -> target` is not allowed."""
    if current == target:
        raise ValidationError(
            f"Duplicate task state transition rejected for '{task_id}': already {target.value}."
        )
    allowed = VALID_TASK_TRANSITIONS[current]
    if target not in allowed:
        raise ValidationError(
            f"Invalid task state transition for '{task_id}': {current.value} -> {target.value}."
        )


class TaskExecutionRecord(BaseModel):
    """Persisted metadata for a single task inside a DAG execution."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str = Field(..., min_length=1)
    dag_id: str = Field(..., min_length=1)
    dag_version: int = Field(ge=1)
    task_id: str = Field(..., min_length=1)
    agent_id: str | None = None
    attempt_number: int = Field(default=0, ge=0)
    current_status: TaskExecutionStatus = Field(default=TaskExecutionStatus.PENDING)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = Field(default=None, ge=0.0)
    error_category: str | None = None
    error_message: str | None = None
    retry_count: int = Field(default=0, ge=0)
    result_ref: str | None = None
    provider: str | None = None
    model: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def transition(
        self,
        target: TaskExecutionStatus,
        *,
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> None:
        """Apply a validated state transition and update UTC timestamps."""
        validate_task_transition(self.current_status, target, task_id=self.task_id)
        now = datetime.now(timezone.utc)
        self.current_status = target

        if target == TaskExecutionStatus.RUNNING:
            self.started_at = now
        elif target in (
            TaskExecutionStatus.SUCCEEDED,
            TaskExecutionStatus.FAILED,
            TaskExecutionStatus.BLOCKED,
            TaskExecutionStatus.SKIPPED,
            TaskExecutionStatus.CANCELLED,
        ):
            self.completed_at = now
            if self.started_at is not None:
                self.duration_ms = round((now - self.started_at).total_seconds() * 1000.0, 2)

        if target == TaskExecutionStatus.RETRYING:
            self.retry_count += 1

        if error_category is not None:
            self.error_category = error_category
        if error_message is not None:
            self.error_message = error_message
