# System Architecture (Phases 1–6)

```mermaid
flowchart TD
    Config["Config (Pydantic Settings)"] --> LLM["LLM Abstraction Layer"]
    Config --> Storage["SQLite Storage Layer"]
    Config --> Core["Core (Exceptions & JSON Logging)"]
    Schemas["Core Schemas"] --> Planning["Planning Engine (Phase 2)"]
    Schemas --> Models["Model Intelligence & Router (Phase 4)"]
    Schemas --> Agents["Agent Factory & Runtime (Phase 3)"]
    Schemas --> Orch["Orchestration Engine (Phase 5)"]
    Schemas --> Exec["Unified Execution Runtime (Phase 6)"]
    Planning --> Orch
    Orch --> Agents
    Agents --> Exec
    Orch --> Exec
    Models --> Agents
    LLM --> Models
    LLM --> Agents
    Storage --> Orch
    Storage --> Agents
    Storage --> Models
    Storage --> Exec
```

- **Phase 1 — Foundation** (`fa0a8a7`): Config, exceptions, JSON logging, schemas, DAG validation, `LLMProvider` + `NvidiaNIMProvider`, registries, SQLite persistence.
- **Phase 2 — Planning Engine** (`8ee0293`): Read-only repo analysis, requirement analysis, planning LLM, task contracts, DAG generation, quality validation.
- **Phase 3 — Dynamic Agent Factory & Runtime** (`ba958fd`): `AgentSpecBuilder`, `AgentFactory`, reusable `AgentRuntime`, lifecycle, isolated context, default-deny permissions.
- **Phase 4 — Model Intelligence & Dynamic Routing** (`baec102`): Extended `ModelProfile`, unverified NVIDIA candidate catalog, `CapabilityMatcher`, deterministic `ModelRouter` & policies, `FallbackManager`, `ModelPerformanceTracker`, `BenchmarkRunner`.
- **Phase 5 — DAG Orchestration Engine** (`7d98725`): Custom `asyncio` `OrchestrationEngine`, `DAGScheduler`, `TaskExecutionStatus` state machine, `CheckpointManager`, execution policies, SQLite persistence.
- **Phase 6 — Unified Execution Runtime**: `UnifiedExecutionRuntime`, `WorkspaceManager`, `FilesystemExecutor`, `PythonExecutor`, `ShellExecutor`, `GitExecutor`, `ExecutionPolicy`. See [execution_runtime.md](execution_runtime.md), [workspace_management.md](workspace_management.md), and [execution_security.md](execution_security.md).
- **Deferred**: Validation & replanning (Phase 7), FastAPI & React dashboard (Phase 8), OS/container sandbox, NTI website benchmark.
