# Components

## Implemented in Phase 1 (Closed)

- `app/config/settings.py`: `AppSettings`, `LLMSettings`, `NvidiaSettings`, `Settings`, `get_settings`.
- `app/core/exceptions.py`: Exception hierarchy for configuration, validation, persistence, and LLM provider errors.
- `app/core/logging.py`: Structured JSON logger with secret redaction (including `event` and `message`).
- `app/schemas/`: `task.py`, `agent.py`, `dag.py`, `model.py`, `execution.py`.
- `app/llm/`: `base.py`, `exceptions.py`, `registry.py`, `providers/nvidia.py` (thin `httpx` adapter with error classification and transient retries).
- `app/storage/`: `interfaces.py`, `sqlite.py`.
- `scripts/init_db.py`, `scripts/smoke_test_nvidia.py`.

## Implemented in Phase 2 (Planning Engine)

- `app/schemas/planning.py`: `ProjectRequest`, `RepositoryContext`, `RequirementItem`, `RequirementAnalysis`, `TaskContract`, `PlanningQualityIssue`, `PlanningQualityResult`, `PlanningResult`.
- `app/planning/prompts.py`: System and user prompt templates.
- `app/planning/repository_analyzer.py`: Read-only `RepositoryContextAnalyzer`.
- `app/planning/requirement_analyzer.py`: `RequirementAnalyzer`.
- `app/planning/planner_llm.py`: `PlanningLLM`, `PlannedTaskDraft`, `PlannerOutput`.
- `app/planning/task_decomposer.py`: `TaskDecomposer`.
- `app/planning/dag_generator.py`: `DAGGenerator` (reusing `DAG` and `DAG.validate_structure()`).
- `app/planning/quality_validator.py`: `PlanningQualityValidator`.
- `app/planning/engine.py`: `PlanningEngine` public facade.

## Deferred to Future Phases

- Dynamic Agent Factory and runtime agent execution.
- Model Router.
- Autonomous DAG scheduler / LangGraph orchestration.
- Execution tools (filesystem, shell, git, sandbox).
- Replanning and validation loops.
- FastAPI endpoints and React UI/dashboard.
- NTI website benchmark project.
