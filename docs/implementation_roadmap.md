# Implementation Roadmap

- **Phase 1 — Foundation** *(Completed & closed, commit `996a0e3`)*: Settings, exceptions, structured JSON logging with secret redaction, core Pydantic schemas, DAG validation, `LLMProvider` + `NvidiaNIMProvider`, registries, SQLite persistence, offline tests, Git initialization.
- **Phase 2 — Planning Engine** *(Completed)*: `ProjectRequest`, `RepositoryContextAnalyzer`, `RequirementAnalyzer`, `PlanningLLM`, `TaskDecomposer`, `TaskContract`, `DAGGenerator`, `PlanningQualityValidator`, `PlanningEngine`, offline tests, and docs.
- **Phase 3 — Dynamic Agent Factory**: Instantiate validated `AgentSpec` records from `TaskContract` objects.
- **Phase 4 — Model Registry & Router**: Capability-based model selection across registered providers.
- **Phase 5 — DAG Orchestration**: Dependency-aware scheduling (e.g., LangGraph or custom orchestrator).
- **Phase 6 — Unified Execution Runtime**: Controlled tool execution (filesystem, shell, git, sandbox).
- **Phase 7 — Validation & Replanning**: Verification gates, failure recovery, and graph versioning updates.
- **Phase 8 — API, Observability & UI**: FastAPI endpoints, tracing, and dashboard.

The **NTI website** remains a future benchmark project to be executed only after explicit approval.
