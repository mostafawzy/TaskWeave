# System Architecture (Phases 1–7)

- **Phase 1 — Foundation** (`fa0a8a7`): Config, exceptions, JSON logging, schemas, DAG validation, LLM abstraction, SQLite.
- **Phase 2 — Planning Engine** (`8ee0293`): Read-only repo & requirement analysis, planning LLM, task contracts, DAG generation.
- **Phase 3 — Dynamic Agent Factory & Runtime** (`ba958fd`): `AgentSpecBuilder`, `AgentFactory`, `AgentRuntime`, lifecycle, context, permissions.
- **Phase 4 — Model Intelligence & Dynamic Routing** (`baec102`): `ModelProfile`, unverified NVIDIA catalog, `CapabilityMatcher`, `ModelRouter`, `FallbackManager`, benchmarks.
- **Phase 5 — DAG Orchestration Engine** (`7d98725`): Custom `asyncio` `OrchestrationEngine`, `DAGScheduler`, state machine, checkpoints.
- **Phase 6 — Unified Execution Runtime** (`a6b398e`, fix `998892c`): `UnifiedExecutionRuntime`, `WorkspaceManager`, Filesystem/Python/Shell/Git executors, security policy.
- **Phase 7 — Validation, Recovery & Dynamic Replanning**: `ValidationEngine`, `ProvenanceManager`, `FailureAnalyzer`, `RecoveryManager`, `DAGRevisionManager`, `Replanner`. See [validation_engine.md](validation_engine.md), [recovery_engine.md](recovery_engine.md), [dynamic_replanning.md](dynamic_replanning.md), [dag_versioning.md](dag_versioning.md), and [artifact_provenance.md](artifact_provenance.md).
- **Deferred**: FastAPI & React dashboard (Phase 8), OS/container sandboxing, NTI website benchmark.
