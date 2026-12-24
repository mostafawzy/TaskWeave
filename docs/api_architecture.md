# API Architecture (Phase 8A)

```mermaid
flowchart TD
    UI["React Dashboard (Phase 8B)"] --> API["FastAPI (/api/v1)"]
    API --> MW["RequestIdMiddleware & CORS"]
    MW --> Err["Uniform Error Envelope\n(secret-redacted)"]
    API --> Svc["Application Services\n(Project, Planning, Execution, Query)"]
    Svc --> EM["ExecutionManager\n(single-process asyncio workers)"]
    EM --> Orch["OrchestrationEngine (Phase 5)"]
    Svc --> Core["Planning, Models, Validation & SQLite"]
```

- FastAPI is an optional extra (`pip install -e ".[api]"`) so Orqestra core stays usable without FastAPI.
- Explicit `AppContainer` attached to `app.state.container` avoids global mutable singletons.
- Single-process `ExecutionManager` runs DAG executions in background `asyncio.Task`s; tasks do **not** survive arbitrary process crashes and rely on checkpoints + `/resume`.
- Security boundary: local-development / single-user mode (authentication is not yet implemented). Do not expose directly to the public internet.
