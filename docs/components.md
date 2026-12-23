# Components

## Phases 1–4 (Closed)
- Foundation (`app/config/`, `app/core/`, `app/schemas/`, `app/llm/`, `app/storage/`).
- Planning Engine (`app/planning/`).
- Dynamic Agent Factory & Runtime (`app/agents/`).
- Model Intelligence, Routing & Benchmarking (`app/models/`, `app/benchmarks/`).

## Phase 5 — DAG Orchestration & Execution Engine
- `app/orchestration/policies.py`: `DAGFailurePolicy`, `TaskRetryPolicy`, `CancellationPolicy`, `OrchestrationPolicy`.
- `app/orchestration/state_machine.py`: `TaskExecutionStatus`, `VALID_TASK_TRANSITIONS`, `TERMINAL_TASK_STATES`, `TaskExecutionRecord`, `validate_task_transition`.
- `app/orchestration/schemas.py`: `OrchestrationStatus`, `ExecutionEvent`, `ExecutionCheckpoint`, `ExecutionSnapshot`, `CancellationResult`, `ExecutionResult`.
- `app/orchestration/scheduler.py`: `DAGScheduler` (dependency normalization, duplicate prevention, concurrency cap, failure blocking).
- `app/orchestration/checkpoints.py`: `CheckpointManager`, `compute_dag_checksum`.
- `app/orchestration/engine.py`: `OrchestrationEngine` (`execute`, `get_execution_status`, `cancel_execution`, `resume_execution`).
- `app/storage/interfaces.py` & `app/storage/sqlite.py`: `OrchestrationRepository` protocol and additive tables (`executions`, `task_executions`, `execution_events`, `execution_checkpoints`).
- `app/config/settings.py`: `OrchestrationSettings`.

## Deferred
- Execution runtime/tools (Phase 6), validation/replanning (Phase 7), FastAPI & React UI (Phase 8), NTI benchmark.
