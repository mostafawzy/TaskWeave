# System Architecture (Phases 1–5)

```mermaid
flowchart TD
    Config["Config (Pydantic Settings)"] --> LLM["LLM Abstraction Layer"]
    Config --> Storage["SQLite Storage Layer"]
    Config --> Core["Core (Exceptions & JSON Logging)"]
    Schemas["Core Schemas"] --> Planning["Planning Engine (Phase 2)"]
    Schemas --> Models["Model Intelligence & Router (Phase 4)"]
    Schemas --> Agents["Agent Factory & Runtime (Phase 3)"]
    Schemas --> Orch["Orchestration Engine (Phase 5)"]
    Planning --> Orch
    Orch --> Agents
    Models --> Agents
    LLM --> Models
    LLM --> Agents
    Storage --> Orch
    Storage --> Agents
    Storage --> Models
    Bench["Benchmark Framework (Phase 4)"] --> LLM
    Bench --> Storage
```

- **Phase 1 — Foundation** (`996a0e3`): Config, exceptions, JSON logging, schemas, DAG validation, `LLMProvider` + `NvidiaNIMProvider`, registries, SQLite persistence.
- **Phase 2 — Planning Engine** (`fa11a7c`): Read-only repo analysis, requirement analysis, planning LLM, task contracts, DAG generation, quality validation.
- **Phase 3 — Dynamic Agent Factory & Runtime** (`48821ba`): `AgentSpecBuilder`, `AgentFactory`, reusable `AgentRuntime`, lifecycle, isolated context, default-deny permissions.
- **Phase 4 — Model Intelligence & Dynamic Routing** (`a539661`): Extended `ModelProfile`, unverified NVIDIA candidate catalog, `CapabilityMatcher`, deterministic `ModelRouter` & policies, `FallbackManager`, `ModelPerformanceTracker`, `BenchmarkRunner`.
- **Phase 5 — DAG Orchestration & Execution Engine**: Custom `asyncio` `OrchestrationEngine`, `DAGScheduler`, `TaskExecutionStatus` state machine, `CheckpointManager`, execution policies, SQLite persistence. See [orchestration_engine.md](orchestration_engine.md).
- **Deferred**: Execution tools/sandbox (Phase 6), validation/replanning (Phase 7), FastAPI & React UI (Phase 8), NTI website benchmark.
