# System Architecture (Phases 1–7)

- **Phase 1 — Foundation** (`fa0a8a7`): Config, exceptions, JSON logging, schemas, DAG validation, LLM abstraction, SQLite.
- **Phase 2 — Planning Engine** (`8ee0293`): Read-only repo & requirement analysis, planning LLM, task contracts, DAG generation.
- **Phase 3 — Dynamic Agent Factory & Runtime** (`ba958fd`): `AgentSpecBuilder`, `AgentFactory`, `AgentRuntime`, lifecycle, context, permissions.
- **Phase 4 — Model Intelligence & Dynamic Routing** (`baec102`): `ModelProfile`, unverified NVIDIA catalog, `CapabilityMatcher`, `ModelRouter`, `FallbackManager`, benchmarks.
- **Phase 5 — DAG Orchestration Engine** (`7d98725`): Custom `asyncio` `OrchestrationEngine`, `DAGScheduler`, state machine, checkpoints.
- **Phase 6 — Unified Execution Runtime** (`a6b398e`, fix `998892c`): `UnifiedExecutionRuntime`, `WorkspaceManager`, Filesystem/Python/Shell/Git executors, security policy.
- **Phase 7 — Validation, Recovery & Dynamic Replanning** (`38dd121`): `ValidationEngine`, `ProvenanceManager`, `FailureAnalyzer`, `RecoveryManager`, `DAGRevisionManager`, `Replanner`. See [validation_engine.md](validation_engine.md), [recovery_engine.md](recovery_engine.md), [dynamic_replanning.md](dynamic_replanning.md), [dag_versioning.md](dag_versioning.md), and [artifact_provenance.md](artifact_provenance.md).
- **Phase 8A — FastAPI Backend & Application API**: Versioned `/api/v1` FastAPI app, `AppContainer`, application services, single-process `ExecutionManager`, OpenAPI docs. See [api_architecture.md](api_architecture.md), [api_reference.md](api_reference.md), and [application_services.md](application_services.md).
- **Deferred**: React dashboard (Phase 8B), SSE/WebSocket streaming (Phase 8C), OS/container sandboxing, NTI website benchmark.
