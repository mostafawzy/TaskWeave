"""API request/response schemas for projects, plans, executions, tasks, agents, models, validation, recovery, and approvals."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# --- Projects ---
class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str | None = Field(default=None, min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    repository_path: str | None = Field(default=None, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_id: str
    name: str
    description: str
    status: str = "active"
    repository_configured: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


# --- Planning ---
class PlanCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_objective: str = Field(..., min_length=1, max_length=8000)
    project_description: str = Field(default="", max_length=8000)
    repository_path: str | None = Field(default=None, max_length=500)
    technical_constraints: list[str] = Field(default_factory=list)
    functional_requirements: list[str] = Field(default_factory=list)
    non_functional_requirements: list[str] = Field(default_factory=list)
    preferred_technologies: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    options: dict[str, Any] = Field(default_factory=dict)


class PlanSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    project_id: str
    request_id: str
    user_objective: str
    dag_id: str
    dag_version: int
    task_count: int
    is_valid: bool
    unresolved_count: int
    created_at: str


class PlanDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str
    project_id: str
    request_id: str
    user_objective: str
    requirements: dict[str, Any]
    task_contracts: list[dict[str, Any]]
    dag: dict[str, Any]
    parallelizable_groups: list[list[str]]
    quality_result: dict[str, Any]
    unresolved_questions: list[str]
    assumptions: list[str]
    provider: str | None = None
    model: str | None = None
    created_at: str


# --- Executions ---
class ExecutionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(..., min_length=1)
    execution_id: str | None = Field(default=None, min_length=1, max_length=128)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class ExecutionSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    project_id: str
    plan_id: str | None = None
    dag_id: str
    dag_version: int
    status: str
    latest_checkpoint_id: str | None = None
    created_at: str
    updated_at: str


class ExecutionActionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    execution_id: str
    status: str
    action: str
    message: str


# --- Approvals ---
class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decided_by: str = Field(default="local-operator", min_length=1, max_length=128)
    reason: str = Field(default="", max_length=1000)


class ApprovalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str
    execution_id: str
    task_id: str | None = None
    operation: str
    status: Literal["PENDING", "APPROVED", "REJECTED"]
    reason: str = ""
    decided_by: str | None = None
    created_at: str
    decided_at: str | None = None
