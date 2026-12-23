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

## Deferred
- FastAPI & React dashboard (Phase 8), OS/container sandboxing, NTI website benchmark.
