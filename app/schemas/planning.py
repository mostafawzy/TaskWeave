"""Pydantic schemas for Phase 2 — Planning Engine."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.llm.base import TokenUsage
from app.schemas.dag import DAG, DAGValidationResult
from app.schemas.task import TaskPriority


class ProjectRequest(BaseModel):
    """Generic representation of an incoming software development request."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(..., min_length=1)
    request_id: str = Field(..., min_length=1)
    user_objective: str = Field(..., min_length=1)
    project_description: str = Field(default="")
    target_repository_path: str | None = Field(default=None)
    technical_constraints: list[str] = Field(default_factory=list)
    functional_requirements: list[str] = Field(default_factory=list)
    non_functional_requirements: list[str] = Field(default_factory=list)
    preferred_technologies: list[str] = Field(default_factory=list)
    existing_project_context: str = Field(default="")
    acceptance_criteria: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("project_id", "request_id", "user_objective")
    @classmethod
    def _strip_required(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped


class RepositoryContext(BaseModel):
    """Read-only snapshot of a target repository gathered for planning."""

    model_config = ConfigDict(extra="forbid")

    root_path: str
    is_empty: bool = True
    directory_tree: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    frameworks: list[str] = Field(default_factory=list)
    dependency_manifests: list[str] = Field(default_factory=list)
    config_files: list[str] = Field(default_factory=list)
    entry_points: list[str] = Field(default_factory=list)
    test_files: list[str] = Field(default_factory=list)
    doc_files: list[str] = Field(default_factory=list)
    git_status: str | None = None
    file_snippets: dict[str, str] = Field(default_factory=dict)
    architectural_patterns: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    skipped_files: list[str] = Field(default_factory=list)
    inspected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RequirementItem(BaseModel):
    """A single structured requirement with provenance."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    category: Literal["functional", "non_functional", "constraint"] = "functional"
    source: Literal["request", "repository", "inferred"] = "request"
    priority: TaskPriority = TaskPriority.MEDIUM


class RequirementAnalysis(BaseModel):
    """Structured analysis of a project request combined with repository facts."""

    model_config = ConfigDict(extra="forbid")

    functional_requirements: list[RequirementItem] = Field(default_factory=list)
    non_functional_requirements: list[RequirementItem] = Field(default_factory=list)
    technical_constraints: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    existing_functionality_to_preserve: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    ambiguities: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class TaskContract(BaseModel):
    """Contract describing what a future dynamically instantiated agent must achieve.

    Compatible with `AgentSpec` and a future Dynamic Agent Factory, without
    implementing agent execution or fixed specialist classes.
    """

    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=1)
    scope: str = Field(default="")
    inputs: list[str] = Field(default_factory=list)
    context_refs: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    required_specialization: str | None = Field(
        default=None,
        description="Optional suggested specialization label (not a hardcoded agent class).",
    )
    constraints: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    completion_conditions: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    requires_human_approval: bool = False


class PlanningQualityIssue(BaseModel):
    """A deterministic quality or completeness finding on a generated plan."""

    model_config = ConfigDict(extra="forbid")

    severity: Literal["error", "warning"]
    code: str
    message: str
    task_id: str | None = None
    requirement_id: str | None = None


class PlanningQualityResult(BaseModel):
    """Result of deterministic semantic validation of a plan."""

    model_config = ConfigDict(extra="forbid")

    is_valid: bool
    issues: list[PlanningQualityIssue] = Field(default_factory=list)
    requirement_coverage_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    parallelizable_groups: list[list[str]] = Field(default_factory=list)
    summary: str = ""


class PlanningResult(BaseModel):
    """Serializable output of the Planning Engine."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    project_id: str
    repository_context: RepositoryContext
    requirements: RequirementAnalysis
    task_contracts: list[TaskContract] = Field(default_factory=list)
    dag: DAG
    dag_validation: DAGValidationResult
    quality_result: PlanningQualityResult
    unresolved_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    token_usage: TokenUsage | None = None
    latency_ms: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
