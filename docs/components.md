# Components

## Implemented in Phase 1

- `app/config/settings.py`: `AppSettings`, `LLMSettings`, `NvidiaSettings`, `Settings`, `get_settings`.
- `app/core/exceptions.py`: Exception hierarchy for configuration, validation, persistence, and LLM provider errors.
- `app/core/logging.py`: Structured JSON logger with automatic secret redaction.
- `app/schemas/task.py`: `Task`, `TaskStatus`, `TaskPriority`.
- `app/schemas/agent.py`: `AgentSpec`, `AgentModelConfig`, `ExecutionLimits`, `RetryPolicy`.
- `app/schemas/dag.py`: `DAG`, `DAGEdge`, `DAGValidationResult` with duplicate, missing-reference, self-dependency, and cycle detection.
- `app/schemas/model.py`: `ModelProfile`, `AccessClassification`, `CapabilityLevel`.
- `app/schemas/execution.py`: `ExecutionState`, `ExecutionStatus`, `ArtifactReference`.
- `app/llm/base.py`: `LLMProvider` protocol, `LLMRequest`, `LLMResponse`, `LLMMessage`, `TokenUsage`.
- `app/llm/registry.py`: `ProviderRegistry` and `ModelRegistry`.
- `app/llm/providers/nvidia.py`: `NvidiaNIMProvider` (thin OpenAI-compatible `httpx` adapter).
- `app/storage/interfaces.py`: Repository protocols for projects, tasks, DAGs, agent specs, execution states, and artifacts.
- `app/storage/sqlite.py`: `SQLiteStorage` implementation.
- `scripts/init_db.py`: Database initialization script.
- `scripts/smoke_test_nvidia.py`: Optional live NVIDIA NIM smoke test.

## Deferred to Future Phases

- Planner LLM and automatic task decomposition.
- Dynamic Agent Factory runtime and execution tools.
- Model Router.
- Autonomous DAG scheduler / LangGraph orchestration.
- Replanning and multi-agent parallel execution.
- FastAPI endpoints and React UI/dashboard.
- NTI website benchmark task.
