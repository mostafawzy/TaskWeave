# Data Models

All domain contracts use Pydantic v2 with `extra="forbid"` to prevent silent schema drift.

## Phase 1 Core Schemas
- **Task (`app/schemas/task.py`)**: Unit of work with status enum (`TaskStatus`) and priority (`TaskPriority`).
- **AgentSpec (`app/schemas/agent.py`)**: Declarative runtime agent specification (model config with optional `ModelRequirements`, tool allowlist, extended `ExecutionLimits`, retry policy, and backward-compatible Phase 3 traceability fields: `task_id`, `project_id`, `required_capabilities`, `acceptance_criteria`, `requirement_ids`, `requires_human_approval`).
- **DAG (`app/schemas/dag.py`)**: Versioned directed acyclic graph with Kahn's-algorithm cycle detection and integrity validation.
- **ModelProfile (`app/schemas/model.py`)**: Provider-independent model metadata; extended in Phase 4 with `ModelCategory`, `AvailabilityStatus`, `CapabilityStatus`, `capabilities`, `input_modalities`/`output_modalities`, `max_output_tokens`, `internal_id`, `metadata_source`, and optional pricing/rate-limit fields. Unknown fields remain `None` or `UNKNOWN`.
- **ExecutionState (`app/schemas/execution.py`)**: Execution snapshot with task statuses, agent refs, and artifact references.

## Phase 2 Planning Schemas (`app/schemas/planning.py`)
- **ProjectRequest**: Generic development request (`project_id`, `request_id`, `user_objective`, requirements, constraints, acceptance criteria).
- **RepositoryContext**: Read-only repository snapshot (structure, languages, frameworks, manifests, entry points, tests, docs, git status, skipped files).
- **RequirementAnalysis** & **RequirementItem**: Structured functional/non-functional requirements with source provenance (`request` | `repository` | `inferred`), conflicts, ambiguities, missing info, and assumptions.
- **TaskContract**: Agent-ready task contract compatible with `AgentSpec` and a future Dynamic Agent Factory.
- **PlanningQualityResult** & **PlanningQualityIssue**: Deterministic semantic validation findings, coverage ratio, and parallelizable task groups.
- **PlanningResult**: Complete serializable output containing the validated `DAG`, contracts, requirements, repo context, telemetry, and validation results.

## Phase 5 Orchestration Schemas (`app/orchestration/`)
- **TaskExecutionStatus & TaskExecutionRecord (`state_machine.py`)**: Dedicated task execution lifecycle (`PENDING`, `READY`, `QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `BLOCKED`, `SKIPPED`, `CANCELLED`, `RETRYING`) kept distinct from `AgentLifecycleState` and `TaskStatus`.
- **OrchestrationPolicy (`policies.py`)**: `max_concurrent_tasks`, `failure_policy`, `retry_policy`, `cancellation_policy`, `allow_fallback_switch`.
- **ExecutionEvent / ExecutionCheckpoint / ExecutionSnapshot / CancellationResult / ExecutionResult (`schemas.py`)**: Correlation-tagged events, SHA-256 checksummed checkpoints, and final execution summaries.

## Phase 6 Execution Runtime Schemas (`app/execution/schemas.py`)
- **WorkspaceRecord**: Tracks `workspace_id`, `project_id`, `execution_id`, `task_id`, `path`, `isolation_mode` (`shared` | `isolated_dir` | `git_worktree`), `base_repo_path`, `branch_name`, `is_temporary`, `active`.
- **ExecutionRequest**: Structured request targeting `filesystem`, `python`, `shell`, or `git`.
- **ExecutionOperationResult**: Distinct from Phase 5 `ExecutionResult`; captures `status`, `exit_code`, `stdout`, `stderr`, `output`, `artifacts`, `duration_ms`, `truncated`, and error details.
- **ExecutionAuditEvent**: Correlation-tagged audit log entry persisted without secrets.

## Phase 7 Validation, Recovery & Replanning Schemas (`app/validation/schemas.py`)
- **ValidationRequest / ValidationCheck / ValidationResult**: Separate `ValidationStatus` lifecycle (`PENDING`, `RUNNING`, `PASSED`, `FAILED`, `WARNING`, `BLOCKED`, `SKIPPED`).
- **ArtifactProvenanceRecord**: Append-only versioned record with SHA-256 `content_hash` and `source_artifacts` lineage.
- **FailureRecord & RecoveryAttempt**: Structured failure classification separating evidence from hypothesis, paired with bounded recovery attempts.
- **DAGRevision & ReplanResult**: Immutable versioned DAG history with parent lineage and checksums.
