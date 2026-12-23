"""Task schema and status enumerations."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TaskStatus(str, Enum):
    """Lifecycle states of a task."""

    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    RETRYING = "RETRYING"
    CANCELLED = "CANCELLED"


class TaskPriority(str, Enum):
    """Relative execution priority of a task."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class Task(BaseModel):
    """Validated data contract describing a unit of work in a DAG."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    id: str = Field(..., min_length=1, description="Unique task identifier within a DAG.")
    title: str = Field(..., min_length=1, description="Short human-readable task title.")
    objective: str = Field(..., min_length=1, description="Clear goal the task must achieve.")
    description: str = Field(default="", description="Detailed task instructions or context.")
    acceptance_criteria: list[str] = Field(
        default_factory=list,
        description="Measurable criteria used to verify completion.",
    )
    dependencies: list[str] = Field(
        default_factory=list,
        description="IDs of prerequisite tasks that must complete before this task.",
    )
    required_capabilities: list[str] = Field(
        default_factory=list,
        description="Capabilities required to execute this task (e.g., python, testing).",
    )
    required_artifacts: list[str] = Field(
        default_factory=list,
        description="Identifiers or paths of input artifacts required by the task.",
    )
    priority: TaskPriority = Field(default=TaskPriority.MEDIUM, description="Task priority.")
    complexity_estimate: str | None = Field(
        default=None,
        description="Optional complexity estimate (e.g., S, M, L, or narrative).",
    )
    execution_constraints: dict[str, Any] = Field(
        default_factory=dict,
        description="Constraints such as timeout, sandbox policy, or cost limits.",
    )
    status: TaskStatus = Field(default=TaskStatus.PENDING, description="Current task status.")

    @field_validator("id", "title", "objective")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped
