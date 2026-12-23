"""Pydantic schemas for Phase 7 — Validation, Failure Analysis, Recovery, Provenance & Replanning."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.dag import DAG
from app.schemas.execution import ArtifactReference
from app.schemas.planning import TaskContract


class ValidationStatus(str, Enum):
    """Explicit validation statuses kept distinct from Task/Agent lifecycles."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PASSED = "PASSED"
    FAILED = "FAILED"
    WARNING = "WARNING"
    BLOCKED = "BLOCKED"
    SKIPPED = "SKIPPED"


class FailureCategory(str, Enum):
    """Structured failure categories for diagnostics and recovery routing."""

    CODE_ERROR = "CODE_ERROR"
    TEST_FAILURE = "TEST_FAILURE"
    IMPORT_ERROR = "IMPORT_ERROR"
    DEPENDENCY_FAILURE = "DEPENDENCY_FAILURE"
    MISSING_ARTIFACT = "MISSING_ARTIFACT"
    INVALID_ARTIFACT = "INVALID_ARTIFACT"
    ACCEPTANCE_CRITERIA_FAILURE = "ACCEPTANCE_CRITERIA_FAILURE"
    EXECUTION_TIMEOUT = "EXECUTION_TIMEOUT"
    RESOURCE_LIMIT = "RESOURCE_LIMIT"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    ENVIRONMENT_FAILURE = "ENVIRONMENT_FAILURE"
    WORKSPACE_CONFLICT = "WORKSPACE_CONFLICT"
    INTEGRATION_CONFLICT = "INTEGRATION_CONFLICT"
    LLM_PROVIDER_FAILURE = "LLM_PROVIDER_FAILURE"
    UNKNOWN_FAILURE = "UNKNOWN_FAILURE"


class FailureSeverity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class RecoveryAction(str, Enum):
    """Policy-driven recovery actions chosen after a failure."""

    RETRY_TASK = "RETRY_TASK"
    REPAIR_TASK = "REPAIR_TASK"
    RERUN_DEPENDENTS = "RERUN_DEPENDENTS"
    REPLAN = "REPLAN"
    ESCALATE_HUMAN = "ESCALATE_HUMAN"
    ABORT_FAILED = "ABORT_FAILED"


class ValidationCheck(BaseModel):
    """Single deterministic or optional LLM-assisted validation check."""

    model_config = ConfigDict(extra="forbid")

    check_id: str = Field(..., min_length=1)
    check_type: Literal["structural", "code", "test", "acceptance", "regression", "provenance"]
    description: str = ""
    status: ValidationStatus
    validator_id: str = ""
    expected_result: str | None = None
    actual_result: str | None = None
    output_ref: str | None = None
    error_details: str | None = None
    is_llm_assisted: bool = False
    duration_ms: float = Field(default=0.0, ge=0.0)


class ValidationRequest(BaseModel):
    """Structured request submitted to ValidationEngine."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(..., min_length=1)
    execution_id: str = Field(..., min_length=1)
    task_id: str = Field(..., min_length=1)
    agent_id: str | None = None
    workspace_id: str = Field(..., min_length=1)
    dag_revision: int = Field(default=1, ge=1)
    task_contract: TaskContract
    expected_artifacts: list[str] = Field(default_factory=list)
    test_command_args: list[str] | None = None
    check_python_syntax: bool = True
    baseline_failed_tests: list[str] = Field(default_factory=list)
    validation_profile: str = "standard"


class ArtifactProvenanceRecord(BaseModel):
    """Immutable append-only provenance entry for a produced artifact."""

    model_config = ConfigDict(extra="forbid")

    artifact_id: str = Field(..., min_length=1)
    version: int = Field(default=1, ge=1)
    project_id: str
    execution_id: str
    task_id: str
    agent_id: str | None = None
    workspace_id: str
    dag_revision: int = Field(default=1, ge=1)
    file_path: str
    artifact_type: str = "file"
    content_hash: str
    producing_operation: str = "unknown"
    source_artifacts: list[str] = Field(default_factory=list)
    validation_status: ValidationStatus = ValidationStatus.PENDING
    invalidated: bool = False
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ValidationResult(BaseModel):
    """Complete outcome of validating a single task's actual workspace state."""

    model_config = ConfigDict(extra="forbid")

    validation_id: str = Field(..., min_length=1)
    task_id: str
    execution_id: str
    project_id: str
    dag_revision: int = Field(default=1, ge=1)
    status: ValidationStatus
    checks: list[ValidationCheck] = Field(default_factory=list)
    passed_checks: list[str] = Field(default_factory=list)
    failed_checks: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    artifacts: list[ArtifactReference] = Field(default_factory=list)
    provenance_records: list[ArtifactProvenanceRecord] = Field(default_factory=list)
    duration_ms: float = Field(default=0.0, ge=0.0)
    started_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class FailureRecord(BaseModel):
    """Structured failure diagnosis preserving evidence and separating hypothesis from fact."""

    model_config = ConfigDict(extra="forbid")

    failure_id: str = Field(..., min_length=1)
    task_id: str
    execution_id: str
    category: FailureCategory
    severity: FailureSeverity
    retryable: bool
    affected_artifacts: list[str] = Field(default_factory=list)
    affected_tasks: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    root_cause_hypothesis: str
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    recommended_action: RecoveryAction
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RecoveryAttempt(BaseModel):
    """Audit record for a single bounded recovery action."""

    model_config = ConfigDict(extra="forbid")

    attempt_id: str
    execution_id: str
    task_id: str
    failure_id: str
    action: RecoveryAction
    attempt_number: int = Field(ge=1)
    reason: str
    backoff_seconds: float = Field(default=0.0, ge=0.0)
    requires_human_approval: bool = False
    repair_context: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DAGRevision(BaseModel):
    """Immutable versioned DAG revision record."""

    model_config = ConfigDict(extra="forbid")

    project_id: str
    execution_id: str
    revision_id: str
    parent_revision_id: str | None = None
    revision_number: int = Field(ge=1)
    reason: str
    source_failure_ids: list[str] = Field(default_factory=list)
    added_tasks: list[str] = Field(default_factory=list)
    removed_or_superseded_tasks: list[str] = Field(default_factory=list)
    retained_tasks: list[str] = Field(default_factory=list)
    invalidated_tasks: list[str] = Field(default_factory=list)
    dag: DAG
    dag_checksum: str
    validation_status: ValidationStatus = ValidationStatus.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ReplanResult(BaseModel):
    """Outcome of a partial DAG replanning attempt."""

    model_config = ConfigDict(extra="forbid")

    accepted: bool
    revision: DAGRevision | None = None
    reason: str
    errors: list[str] = Field(default_factory=list)
    preserved_task_ids: list[str] = Field(default_factory=list)
    invalidated_task_ids: list[str] = Field(default_factory=list)


class ValidationEvent(BaseModel):
    """Correlation-tagged structured event for Phase 7 observability."""

    model_config = ConfigDict(extra="forbid")

    event_type: str
    project_id: str
    execution_id: str
    task_id: str | None = None
    agent_id: str | None = None
    dag_revision: int | None = None
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
