# Implementation Roadmap

- **Phase 1 — Foundation** *(Completed in this milestone)*: Project structure, settings, structured logging, exceptions, Pydantic schemas, DAG validation, LLM abstraction + NVIDIA adapter, SQLite persistence interfaces, tests, and docs.
- **Phase 2 — Planning Engine**: Planner LLM interface and structured task decomposition.
- **Phase 3 — DAG Generation & Validation**: Iterative graph building, refinement, and versioning workflows.
- **Phase 4 — Dynamic Agent Factory**: Instantiate runtime agents from `AgentSpec`.
- **Phase 5 — Model Registry & Router**: Capability-based model routing across providers.
- **Phase 6 — DAG Orchestration**: Dependency-aware scheduling (e.g., LangGraph or custom orchestrator).
- **Phase 7 — Unified Execution Runtime**: Controlled tool execution (filesystem, shell, git, sandbox).
- **Phase 8 — Validation & Replanning**: Verification gates, failure recovery, and dynamic DAG updates.
- **Phase 9 — API, Observability & UI**: FastAPI endpoints, tracing, and dashboard.

The **NTI website** remains a future benchmark project to be executed only after the platform foundation and required execution phases are approved.
