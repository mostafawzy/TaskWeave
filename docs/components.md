# Components

## Phase 1 — Foundation (Closed)
- `app/config/settings.py`, `app/core/exceptions.py`, `app/core/logging.py`
- `app/schemas/`: `task.py`, `agent.py`, `dag.py`, `model.py`, `execution.py`
- `app/llm/`: `base.py`, `exceptions.py`, `registry.py`, `providers/nvidia.py`
- `app/storage/`: `interfaces.py`, `sqlite.py`

## Phase 2 — Planning Engine (Closed)
- `app/schemas/planning.py`
- `app/planning/`: `prompts.py`, `repository_analyzer.py`, `requirement_analyzer.py`, `planner_llm.py`, `task_decomposer.py`, `dag_generator.py`, `quality_validator.py`, `engine.py`

## Phase 3 — Dynamic Agent Factory & Agent Runtime
- `app/agents/lifecycle.py`: `AgentLifecycleState`, `LifecycleEvent`, `LifecycleManager`.
- `app/agents/permissions.py`: `AgentCapability`, `PermissionDecision`, `PermissionsManager` (default-deny).
- `app/agents/context.py`: `ContextEntry`, `AgentContext`, `ContextManager` (isolated, redacted, size-bounded).
- `app/agents/results.py`: `AgentResultStatus`, `AgentResult`.
- `app/agents/spec_builder.py`: `AgentSpecBuilder` (dynamic specialization, instruction templates).
- `app/agents/runtime.py`: `AgentRuntime` (single reusable runtime driven by `AgentSpec`).
- `app/agents/registry.py`: `AgentRegistry`.
- `app/agents/factory.py`: `AgentFactory` (create, retrieve, list, update limits, terminate, recreate, model compatibility check).
- `app/storage/interfaces.py` & `app/storage/sqlite.py`: Extended with `agent_states`, `agent_lifecycle_events`, and `agent_results`.

## Deferred
- Model Router, DAG execution/orchestration, execution tools, replanning, FastAPI, React UI, NTI benchmark.
