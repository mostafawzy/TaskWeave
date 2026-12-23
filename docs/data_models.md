# Data Models

All domain contracts use Pydantic v2 with `extra="forbid"` to prevent silent schema drift.

## Phase 1 Core Schemas
- **Task (`app/schemas/task.py`)**: Unit of work with status enum (`TaskStatus`) and priority (`TaskPriority`).
- **AgentSpec (`app/schemas/agent.py`)**: Declarative runtime agent specification (model config, tool allowlist, limits, retry policy).
- **DAG (`app/schemas/dag.py`)**: Versioned directed acyclic graph with Kahn's-algorithm cycle detection and integrity validation.
- **ModelProfile (`app/schemas/model.py`)**: Provider-independent model metadata; unknown fields stay `None` or `UNKNOWN`.
- **ExecutionState (`app/schemas/execution.py`)**: Execution snapshot with task statuses, agent refs, and artifact references.

## Phase 2 Planning Schemas (`app/schemas/planning.py`)
- **ProjectRequest**: Generic development request (`project_id`, `request_id`, `user_objective`, requirements, constraints, acceptance criteria).
- **RepositoryContext**: Read-only repository snapshot (structure, languages, frameworks, manifests, entry points, tests, docs, git status, skipped files).
- **RequirementAnalysis** & **RequirementItem**: Structured functional/non-functional requirements with source provenance (`request` | `repository` | `inferred`), conflicts, ambiguities, missing info, and assumptions.
- **TaskContract**: Agent-ready task contract compatible with `AgentSpec` and a future Dynamic Agent Factory.
- **PlanningQualityResult** & **PlanningQualityIssue**: Deterministic semantic validation findings, coverage ratio, and parallelizable task groups.
- **PlanningResult**: Complete serializable output containing the validated `DAG`, contracts, requirements, repo context, telemetry, and validation results.
