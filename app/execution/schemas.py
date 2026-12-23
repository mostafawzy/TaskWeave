"""Pydantic request, result, workspace, and audit schemas for Phase 6."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.execution import ArtifactReference


class ExecutionDomain(str, Enum):
    """Supported execution domains behind UnifiedExecutionRuntime."""

    FILESYSTEM = "filesystem"
    PYTHON = "python"
    SHELL = "shell"
    GIT = "git"


class ExecutionOutcomeStatus(str, Enum):
    """Normalized outcome statuses for a single execution operation."""

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    DENIED = "DENIED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    POLICY_VIOLATION = "POLICY_VIOLATION"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"


class IsolationMode(str, Enum):
    """Workspace isolation strategy for concurrent DAG tasks."""

    SHARED = "shared"
    ISOLATED_DIR = "isolated_dir"
    GIT_WORKTREE = "git_worktree"


class WorkspaceRecord(BaseModel):
    """Persisted metadata describing a project or task workspace."""

    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    execution_id: str | None = None
    task_id: str | None = None
    path: str = Field(..., min_length=1)
    isolation_mode: IsolationMode = IsolationMode.ISOLATED_DIR
    base_repo_path: str | None = None
    branch_name: str | None = None
    is_temporary: bool = False
    active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExecutionRequest(BaseModel):
    """Unified structured request accepted by UnifiedExecutionRuntime."""

    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(..., min_length=1)
    domain: ExecutionDomain
    operation: str = Field(..., min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)
    workspace_id: str = Field(..., min_length=1)
    project_id: str = Field(..., min_length=1)
    execution_id: str | None = None
    task_id: str | None = None
    agent_id: str | None = None
    timeout_seconds: float | None = Field(default=None, gt=0.0)
    human_approved: bool = False


class ExecutionOperationResult(BaseModel):
    """Normalized result returned by UnifiedExecutionRuntime.

    Named distinctly from `app.orchestration.schemas.ExecutionResult` to keep
    Phase 5 DAG results and Phase 6 operation results unambiguous.
    """

    model_config = ConfigDict(extra="forbid")

    request_id: str
    domain: ExecutionDomain
    operation: str
    status: ExecutionOutcomeStatus
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    output: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[ArtifactReference] = Field(default_factory=list)
    duration_ms: float = Field(default=0.0, ge=0.0)
    truncated: bool = False
    error_category: str | None = None
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExecutionAuditEvent(BaseModel):
    """UTC correlation-tagged audit record emitted for every execution attempt."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    project_id: str
    execution_id: str | None = None
    task_id: str | None = None
    agent_id: str | None = None
    workspace_id: str
    domain: ExecutionDomain
    operation: str
    status: ExecutionOutcomeStatus
    decision: Literal["allowed", "denied", "approval_required", "policy_violation"] = "allowed"
    duration_ms: float = Field(default=0.0, ge=0.0)
    error_category: str | None = None
    message: str = ""
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
