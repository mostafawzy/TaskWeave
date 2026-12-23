# System Architecture (Phases 1–4)

```mermaid
flowchart TD
    Config["Config (Pydantic Settings)"] --> LLM["LLM Abstraction Layer"]
    Config --> Storage["SQLite Storage Layer"]
    Config --> Core["Core (Exceptions & JSON Logging)"]
    Schemas["Core Schemas"] --> Planning["Planning Engine (Phase 2)"]
    Schemas --> Models["Model Intelligence & Router (Phase 4)"]
    Schemas --> Agents["Agent Factory & Runtime (Phase 3)"]
    Planning --> Agents
    Models --> Agents
    LLM --> Models
    LLM --> Agents
    Storage --> Agents
    Storage --> Models
    Bench["Benchmark Framework (Phase 4)"] --> LLM
    Bench --> Storage
```

- **Phase 1 — Foundation** (`996a0e3`): Config, exceptions, JSON logging, schemas, DAG validation, `LLMProvider` + `NvidiaNIMProvider`, registries, SQLite persistence.
- **Phase 2 — Planning Engine** (`fa11a7c`): Read-only repo analysis, requirement analysis, planning LLM, task contracts, DAG generation, quality validation.
- **Phase 3 — Dynamic Agent Factory & Runtime** (`48821ba`): `AgentSpecBuilder`, `AgentFactory`, reusable `AgentRuntime`, lifecycle, isolated context, default-deny permissions.
- **Phase 4 — Model Intelligence & Dynamic Routing**: Extended `ModelProfile`, unverified NVIDIA candidate catalog, `CapabilityMatcher`, deterministic `ModelRouter` & policies, `FallbackManager`, `ModelPerformanceTracker`, `BenchmarkRunner`, `AgentFactory` integration. See [model_intelligence.md](model_intelligence.md).
- **Deferred**: DAG scheduling/execution, execution tools, replanning, FastAPI, React UI, NTI website benchmark.
