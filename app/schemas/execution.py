"""ExecutionState schema representing a project execution snapshot."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.task import TaskStatus


class ExecutionStatus(str, Enum):
    """Lifecycle status of an overall project execution."""

    CREATED = "CREATED"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ArtifactReference(BaseModel):
    """Reference to an artifact produced or consumed during execution."""

    model_config = ConfigDict(extra="forbid")

    artifact_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    artifact_type: str = Field(default="generic")
    path_or_uri: str | None = Field(default=None)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ExecutionState(BaseModel):
    """Snapshot of a project's execution state."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    execution_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    current_graph_version: int = Field(default=1, ge=1)
    task_states: dict[str, TaskStatus] = Field(
        default_factory=dict,
        description="Mapping of task_id -> TaskStatus.",
    )
    agent_refs: dict[str, str] = Field(
        default_factory=dict,
        description="Mapping of task_id -> agent_spec_id.",
    )
    artifacts: list[ArtifactReference] = Field(default_factory=list)
    status: ExecutionStatus = Field(default=ExecutionStatus.CREATED)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    error_info: dict[str, Any] | None = Field(default=None)

    @field_validator("execution_id", "project_id")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped
