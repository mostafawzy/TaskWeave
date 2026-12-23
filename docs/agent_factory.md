# Dynamic Agent Factory & Agent Runtime (Phase 3)

Phase 3 replaces hardcoded specialist agent classes with a single reusable `AgentRuntime` driven dynamically by validated `AgentSpec` records.

```mermaid
flowchart TD
    Plan["PlanningResult / TaskContract"] --> Builder["AgentSpecBuilder"]
    Builder --> Spec["Validated AgentSpec"]
    Spec --> Factory["AgentFactory"]
    Factory --> Prov["ProviderRegistry & ModelRegistry"]
    Factory --> Ctx["ContextManager (Isolated & Redacted)"]
    Factory --> Perm["PermissionsManager (Default-Deny)"]
    Factory --> Life["LifecycleManager (State Machine)"]
    Ctx --> Runtime["AgentRuntime (Reusable)"]
    Perm --> Runtime
    Life --> Runtime
    Prov --> Runtime
    Runtime --> Reg["AgentRegistry"]
    Runtime --> Result["AgentResult"]
    Factory --> DB["SQLiteStorage (Agent State & Events)"]
```

## Key Design Decisions

- **No hardcoded specialist classes**: `role` is descriptive metadata derived from `TaskContract`.
- **TaskContract → AgentSpec traceability**: `AgentSpec` carries optional backward-compatible `task_id`, `project_id`, `acceptance_criteria`, `requirement_ids`, and `requires_human_approval`.
- **Lifecycle state machine**: Separate `AgentLifecycleState` (`CREATED`, `INITIALIZING`, `READY`, `RUNNING`, `WAITING`, `COMPLETED`, `FAILED`, `TERMINATING`, `TERMINATED`) with strict transition validation and event auditing.
- **Context isolation**: Explicit allowlist for artifact refs, path traversal rejection, secret redaction, deterministic relevance filtering, and preservation of objective and acceptance criteria.
- **Default-deny permissions**: Only Phase 3 safe capabilities (`llm_generation`, `structured_output`, `repository_inspection`, `artifact_read`, `artifact_create`) can be granted. `filesystem_write`, `shell_execution`, `git_operations`, and `network_access` are explicitly rejected as unsupported.
- **Resource limits**: Explicitly records whether each limit is enforced by `runtime`, `provider`, or `configured`.
- **Conservative model compatibility**: Checks `ModelRequirements` against verified `ModelProfile` fields; unknown capability values do not pass required checks.
- **Deferred**: Full DAG execution, autonomous code modification, shell/Python/Git tools, Model Router, LangGraph orchestration, Replanning, FastAPI dashboard, React UI, and the NTI website benchmark task.
