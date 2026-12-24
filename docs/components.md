# Components

## Phases 1–6 (Closed)
- Foundation, Planning Engine, Dynamic Agent Factory & Runtime, Model Intelligence & Routing, DAG Orchestration Engine, Unified Execution Runtime.

## Phase 7 — Validation, Recovery & Dynamic Replanning
- `app/validation/schemas.py`: `ValidationStatus`, `ValidationCheck`, `ValidationRequest`, `ValidationResult`, `ArtifactProvenanceRecord`, `FailureCategory`, `FailureRecord`, `RecoveryAction`, `RecoveryAttempt`, `DAGRevision`, `ReplanResult`.
- `app/validation/provenance.py`: `ProvenanceManager`, `compute_file_sha256`.
- `app/validation/validators.py`: `validate_expected_artifacts`, `validate_python_syntax`, `detect_integration_conflicts`.
- `app/validation/test_runner.py`: `RuntimeTestRunner` (strictly via `UnifiedExecutionRuntime`).
- `app/validation/acceptance_evaluator.py`: `AcceptanceEvaluator`.
- `app/validation/validation_engine.py`: `ValidationEngine`.
- `app/validation/failure_analyzer.py`: `FailureAnalyzer`.
- `app/validation/recovery.py`: `RecoveryPolicy`, `RecoveryManager`.
- `app/validation/dag_revision.py`: `DAGRevisionManager`.
- `app/validation/replanner.py`: `Replanner`, `compute_affected_subgraph`.
- `app/storage/interfaces.py` & `app/storage/sqlite.py`: `ValidationRepository` protocol and 5 indexed tables.

## Phase 8A — FastAPI Backend & Application API
- `app/services/application.py`: `ExecutionManager`, `ProjectService`, `PlanningApplicationService`, `ExecutionApplicationService`, `QueryService`.
- `app/api/`: `main.py`, `dependencies.py`, `middleware.py`, `exception_handlers.py`, `schemas/`, `routers/health.py`, `routers/v1.py`.
- `app/storage/sqlite.py`: Additive tables `planning_results`, `execution_idempotency`, `approvals`.

## Deferred
- React dashboard (Phase 8B), SSE/WebSocket streaming (Phase 8C), OS/container sandboxing, NTI website benchmark.
