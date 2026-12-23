# System Architecture (Phase 1 & Phase 2)

```mermaid
flowchart TD
    Config["Config (Pydantic Settings)"] --> LLM["LLM Abstraction Layer"]
    Config --> Storage["SQLite Storage Layer"]
    Config --> Core["Core (Exceptions & JSON Logging)"]
    Schemas["Core Pydantic Schemas\n(Task, AgentSpec, DAG, ModelProfile, ExecutionState, Planning)"] --> LLM
    Schemas --> Storage
    Schemas --> Planning["Planning Engine (Phase 2)"]
    LLM --> Registry["ProviderRegistry & ModelRegistry"]
    LLM --> Nvidia["NvidiaNIMProvider Adapter"]
    LLM --> Planning
    Storage --> Interfaces["Repository Protocols"]
    Interfaces --> SQLite["SQLiteStorage"]
```

## Boundaries

- **Phase 1 Foundation**: Configuration, exceptions, structured logging with secret redaction, core schemas, provider-independent LLM interface + NVIDIA adapter, and SQLite repository interfaces.
- **Phase 2 Planning Engine**: Read-only repository inspection, requirement analysis, structured LLM planning, task contracts, DAG generation, and deterministic quality validation. See [planning_engine.md](planning_engine.md).
- **Not yet implemented**: Dynamic Agent Factory, Model Router, DAG execution/orchestration, tool execution runtime, replanning, API, UI, and the NTI benchmark project.
