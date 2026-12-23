# Data Models

All domain contracts are implemented with Pydantic v2 and `extra="forbid"` to catch schema drift early.

- **Task (`app/schemas/task.py`)**: Unit of work with `id`, `title`, `objective`, `description`, `acceptance_criteria`, `dependencies`, `required_capabilities`, `required_artifacts`, `priority`, `complexity_estimate`, `execution_constraints`, and `status` (`TaskStatus` enum).
- **AgentSpec (`app/schemas/agent.py`)**: Declarative specification for a dynamically instantiated agent (`id`, `role`, `objective`, `instructions`, `model_config_spec`, `tool_permissions`, `input_context_refs`, `input_artifacts`, `expected_outputs`, `dependencies`, `execution_limits`, `retry_policy`).
- **DAG (`app/schemas/dag.py`)**: Versioned graph (`graph_id`, `graph_version`, `project_id`, `nodes`, `edges`, `created_at`, `metadata`). Validates unique task IDs, valid dependency references, absence of self-dependencies, and acyclicity using Kahn's algorithm.
- **ModelProfile (`app/schemas/model.py`)**: Provider-independent model metadata. Unknown attributes default to `None` or `UNKNOWN`.
- **ExecutionState (`app/schemas/execution.py`)**: Snapshot of project execution (`execution_id`, `project_id`, `current_graph_version`, `task_states`, `agent_refs`, `artifacts`, `status`, `created_at`, `updated_at`, `error_info`).
