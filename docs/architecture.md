# System Architecture (Phase 1 Foundation)

Phase 1 establishes the core infrastructure contracts without autonomous execution.

```mermaid
flowchart TD
    Config["Config (Pydantic Settings)"] --> LLM["LLM Abstraction Layer"]
    Config --> Storage["SQLite Storage Layer"]
    Config --> Core["Core (Exceptions & JSON Logging)"]
    Schemas["Core Pydantic Schemas\n(Task, AgentSpec, DAG, ModelProfile, ExecutionState)"] --> LLM
    Schemas --> Storage
    LLM --> Registry["ProviderRegistry & ModelRegistry"]
    LLM --> Nvidia["NvidiaNIMProvider Adapter"]
    Storage --> Interfaces["Repository Protocols\n(Project, Task, DAG, AgentSpec, ExecutionState, Artifact)"]
    Interfaces --> SQLite["SQLiteStorage"]
```

## Component Boundaries

- **Configuration (`app/config`)**: Loads and validates environment variables and `.env`. Separates app settings from provider-specific settings.
- **Core (`app/core`)**: Defines the application exception hierarchy and structured JSON logging with secret redaction.
- **Schemas (`app/schemas`)**: Validated, provider-independent Pydantic data contracts for tasks, agents, DAGs, model profiles, and execution state.
- **LLM (`app/llm`)**: Provider-independent `LLMProvider` protocol, normalized request/response types, registries, and the initial NVIDIA NIM adapter.
- **Storage (`app/storage`)**: Database-independent repository protocols and a minimal SQLite implementation.
