"""Tests for TaskExecutionStatus state machine."""

from __future__ import annotations

import pytest

from app.core.exceptions import ValidationError
from app.orchestration.state_machine import (
    TaskExecutionRecord,
    TaskExecutionStatus,
    validate_task_transition,
)


def _record() -> TaskExecutionRecord:
    return TaskExecutionRecord(
        execution_id="exec-1",
        dag_id="dag-1",
        dag_version=1,
        task_id="t1",
    )


def test_valid_lifecycle_and_timestamps() -> None:
    rec = _record()
    rec.transition(TaskExecutionStatus.READY)
    rec.transition(TaskExecutionStatus.QUEUED)
    rec.transition(TaskExecutionStatus.RUNNING)
    assert rec.started_at is not None
    rec.transition(TaskExecutionStatus.SUCCEEDED)
    assert rec.completed_at is not None
    assert rec.duration_ms is not None and rec.duration_ms >= 0.0


def test_retry_transition_increments_counter() -> None:
    rec = _record()
    rec.transition(TaskExecutionStatus.READY)
    rec.transition(TaskExecutionStatus.QUEUED)
    rec.transition(TaskExecutionStatus.RUNNING)
    rec.transition(TaskExecutionStatus.FAILED, error_category="provider_timeout")
    rec.transition(TaskExecutionStatus.RETRYING)
    assert rec.retry_count == 1
    rec.transition(TaskExecutionStatus.QUEUED)
    rec.transition(TaskExecutionStatus.RUNNING)
    rec.transition(TaskExecutionStatus.SUCCEEDED)
    assert rec.current_status == TaskExecutionStatus.SUCCEEDED


def test_invalid_duplicate_and_terminal_transitions_rejected() -> None:
    with pytest.raises(ValidationError, match="Duplicate"):
        validate_task_transition(
            TaskExecutionStatus.PENDING,
            TaskExecutionStatus.PENDING,
            task_id="t1",
        )
    with pytest.raises(ValidationError, match="Invalid"):
        validate_task_transition(
            TaskExecutionStatus.PENDING,
            TaskExecutionStatus.SUCCEEDED,
            task_id="t1",
        )
    with pytest.raises(ValidationError, match="Invalid"):
        validate_task_transition(
            TaskExecutionStatus.SUCCEEDED,
            TaskExecutionStatus.RUNNING,
            task_id="t1",
        )
    with pytest.raises(ValidationError, match="Invalid"):
        validate_task_transition(
            TaskExecutionStatus.CANCELLED,
            TaskExecutionStatus.READY,
            task_id="t1",
        )
