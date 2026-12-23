# System Architecture (Phases 1–3)

```mermaid
flowchart TD
    Config["Config (Pydantic Settings)"] --> LLM["LLM Abstraction Layer"]
    Config --> Storage["SQLite Storage Layer"]
    Config --> Core["Core (Exceptions & JSON Logging)"]
    Schemas["Core Schemas\n(Task, AgentSpec, DAG, ModelProfile, ExecutionState, Planning)"] --> Planning["Planning Engine (Phase 2)"]
    Schemas --> Agents["Agent Factory & Runtime (Phase 3)"]
    Planning --> Agents
    LLM --> Agents
    Storage --> Agents
```

- **Phase 1 — Foundation**: Config, core exceptions, structured JSON logging, schemas, DAG validation, `LLMProvider` + `NvidiaNIMProvider`, registries, SQLite persistence.
- **Phase 2 — Planning Engine**: Read-only repo analysis, requirement analysis, structured planning LLM, task contracts, DAG generation, quality validation.
- **Phase 3 — Dynamic Agent Factory & Runtime**: `AgentSpecBuilder`, `AgentFactory`, reusable `AgentRuntime`, `LifecycleManager`, `ContextManager`, `PermissionsManager`, `AgentRegistry`, `AgentResult`. See [agent_factory.md](agent_factory.md).
- **Deferred**: Model Router, DAG execution/orchestration, execution tools (fs/shell/git/sandbox), replanning, API, UI, and NTI website benchmark.
