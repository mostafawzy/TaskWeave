"""Pydantic schemas for orchestration executions, events, checkpoints, and results."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.agents.results import AgentResult
from app.orchestration.state_machine import TaskExecutionRecord, TaskExecutionStatus


class OrchestrationStatus(str, Enum):
    """Top-level execution lifecycle status for a DAG run."""

    CREATED = "CREATED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    PARTIAL_FAILURE = "PARTIAL_FAILURE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ExecutionEvent(BaseModel):
    """Structured correlation-tagged orchestration event."""

    model_config = ConfigDict(extra="forbid")

    event_type: str = Field(..., min_length=1)
    project_id: str
    execution_id: str
    dag_id: str
    dag_version: int = Field(ge=1)
    task_id: str | None = None
    agent_id: str | None = None
    attempt_number: int | None = None
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExecutionCheckpoint(BaseModel):
    """Serializable checkpoint supporting safe resume of an interrupted execution."""

    model_config = ConfigDict(extra="forbid")

    checkpoint_id: str = Field(..., min_length=1)
    execution_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    dag_id: str = Field(..., min_length=1)
    dag_version: int = Field(ge=1)
    dag_checksum: str = Field(..., min_length=1)
    status: OrchestrationStatus
    reason: str = ""
    task_states: dict[str, TaskExecutionStatus] = Field(default_factory=dict)
    completed_task_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExecutionSnapshot(BaseModel):
    """Read-only view of an execution's current status."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str
    project_id: str
    dag_id: str
    dag_version: int
    status: OrchestrationStatus
    task_records: dict[str, TaskExecutionRecord] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
    latest_checkpoint_id: str | None = None


class CancellationResult(BaseModel):
    """Outcome of a cancellation request."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str
    cancelled: bool
    status: OrchestrationStatus
    cancelled_task_ids: list[str] = Field(default_factory=list)
    message: str = ""


class ExecutionResult(BaseModel):
    """Normalized final outcome returned by `OrchestrationEngine`."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str
    project_id: str
    dag_id: str
    dag_version: int
    status: OrchestrationStatus
    task_records: dict[str, TaskExecutionRecord] = Field(default_factory=dict)
    task_results: dict[str, AgentResult] = Field(default_factory=dict)
    succeeded_task_ids: list[str] = Field(default_factory=list)
    failed_task_ids: list[str] = Field(default_factory=list)
    blocked_task_ids: list[str] = Field(default_factory=list)
    cancelled_task_ids: list[str] = Field(default_factory=list)
    skipped_task_ids: list[str] = Field(default_factory=list)
    started_at: datetime | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    duration_ms: float | None = Field(default=None, ge=0.0)
    resumed_from_checkpoint: str | None = None
    error_message: str | None = None
