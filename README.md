# Orqestra
### Dynamic DAG-Based Autonomous Coding Agent

Orqestra is a modular autonomous software-engineering platform that transforms high-level development objectives into structured, dependency-aware execution plans, dynamically configures agents and models for individual tasks, coordinates their execution, and validates the resulting artifacts.

Rather than relying on a fixed sequence of prompts or a hardcoded collection of specialist agents, Orqestra builds an execution graph from the requirements and repository context. Its runtime schedules independent work concurrently, enforces task-scoped execution boundaries, records artifacts and provenance, and can recover from failures by revising the affected portion of the graph.

The project is maintained in the [TaskWeave repository](https://github.com/mostafawzy/TaskWeave).

## Project goals

- Turn high-level software requests into explicit, traceable requirements and task contracts.
- Generate and validate directed acyclic graphs (DAGs) from task dependencies.
- Instantiate agents dynamically from task specifications instead of hardcoding agent roles.
- Route tasks to compatible language models using capability-aware, explainable policies.
- Execute independent tasks concurrently while preserving dependency and workspace isolation.
- Provide a unified, policy-controlled interface for filesystem, Python, shell, and Git operations.
- Verify deliverables through deterministic checks, tests, artifact provenance, and acceptance criteria.
- Recover from failures and replan only the affected parts of an execution graph.
- Expose the platform through an API designed to support a future interactive control and observability dashboard.

## Core capabilities

### 1. Requirement analysis and planning

The planning engine inspects repository context and analyzes the requested outcome, constraints, requirements, assumptions, and ambiguities. It decomposes the objective into task contracts with explicit acceptance criteria and artifact expectations, then generates a dependency-aware DAG.

Planning is separate from execution: generating a plan does not automatically run it.

### 2. Dynamic agent creation and runtime

Agents are configured at runtime from validated task specifications. A shared agent runtime enforces lifecycle transitions, scoped context, capability permissions, structured outputs, and execution limits. Agent behavior is driven by task metadata and instructions rather than a fixed set of specialist classes.

### 3. Model intelligence and routing

The model layer maintains provider-independent model profiles and evaluates candidate models against task requirements. Routing policies support balanced, quality-first, latency-first, cost-aware, and reliability-first selection, with explainable decisions and configurable fallback behavior.

Model metadata is treated conservatively: unverified capabilities, availability, and pricing are not presented as confirmed facts.

### 4. DAG orchestration and concurrency

A lightweight asynchronous orchestration engine schedules tasks according to their dependencies and configured concurrency limits. It tracks task state transitions, execution events, retries, cancellation, checkpoints, and resumable execution.

The scheduler is a custom \`asyncio\` implementation; LangGraph is not a runtime dependency.

### 5. Unified execution runtime

Agents access their assigned workspaces through one execution interface that dispatches approved operations to:

- Filesystem operations
- Python subprocess execution
- PowerShell execution on Windows
- Git operations

The runtime applies default-deny policies, permission checks, workspace ownership validation, path-safety checks, sanitized environments, timeouts, output limits, and audit logging.

### 6. Validation, provenance, and recovery

Orqestra evaluates actual workspace state rather than relying on an agent's claim that a task succeeded. Validation includes expected-artifact checks, Python syntax checks, integration-conflict detection, test execution through the unified runtime, and deterministic acceptance evaluation.

Artifacts are tracked with content hashes and provenance records. Failure analysis distinguishes verified evidence from root-cause hypotheses. Recovery policies bound retries, preserve evidence, and can hand affected work to the replanner.

### 7. Dynamic DAG revision

When a failure or changed requirement makes part of a plan invalid, the replanning subsystem identifies affected tasks and artifact dependents. It proposes a revised graph while preserving valid completed independent work. DAG revisions are immutable, linked to their parent revisions, checksummed, and structurally validated before activation.

### 8. FastAPI application API

The Phase 8A backend exposes the platform through versioned \`/api/v1\` routes for:

- Health and readiness
- Project and planning management
- Execution lifecycle, cancellation, and resume
- Task and agent inspection
- Model profiles and routing decisions
- Validation results
- Recovery history and DAG revisions
- Approval records and decisions

The API uses application services to coordinate the existing core, explicit dependency injection, consistent error responses, request IDs, and SQLite persistence. OpenAPI documentation is available through FastAPI when the server is running.

## Architecture

\`\`\`mermaid
flowchart TD
    U[Development Objective] --> P[Repository & Requirement Analysis]
    P --> PL[Planner LLM]
    PL --> DAG[DAG Generation & Validation]
    DAG --> S[Async DAG Scheduler]

    S --> AF[Dynamic Agent Factory]
    AF --> MR[Model Registry & Router]
    MR --> AR[Agent Runtime]
    AR --> XR[Unified Execution Runtime]

    XR --> FS[Filesystem]
    XR --> PY[Python]
    XR --> SH[Shell / PowerShell]
    XR --> GIT[Git]

    FS --> V[Validation & Provenance]
    PY --> V
    SH --> V
    GIT --> V

    V --> R{Validated?}
    R -->|Yes| DONE[Execution Result]
    R -->|No| F[Failure Analysis & Recovery]
    F --> RP[Dynamic Replanning]
    RP --> DAG

    S --> DB[(SQLite Persistence)]
    V --> DB
    RP --> DB

    API[FastAPI Application API] --> P
    API --> S
    API --> DB
\`\`\`

The API is an application boundary, not a second orchestration engine. The React dashboard and real-time event transport are planned follow-on layers.

## Technology stack

| Area | Technologies |
|---|---|
| Language | Python 3.12+ |
| Data validation and settings | Pydantic, Pydantic Settings |
| LLM integration | Provider-independent interface, HTTPX, NVIDIA NIM adapter |
| Agent architecture | Dynamic Agent Factory and shared Agent Runtime |
| Model selection | Capability matching, deterministic routing policies, fallback management |
| Orchestration | Python asyncio, DAG scheduler, checkpoints |
| Execution | Filesystem, Python subprocess, PowerShell, Git |
| Validation | pytest, deterministic validators, SHA-256 artifact provenance |
| API | FastAPI, Uvicorn, OpenAPI |
| Persistence | SQLite behind storage interfaces |
| Testing | pytest |

## Implementation status

| Phase | Scope | Status |
|---|---|---|
| 1 | Foundation, schemas, configuration, LLM abstraction, SQLite | Completed |
| 2 | Repository analysis, requirement analysis, planning, DAG generation | Completed |
| 3 | Dynamic Agent Factory and Agent Runtime | Completed |
| 4 | Model intelligence, capability matching, routing, fallback, benchmarks | Completed |
| 5 | DAG orchestration, concurrency, state machine, checkpoints | Completed |
| 6 | Unified execution runtime and workspace controls | Completed |
| 7 | Validation, artifact provenance, recovery, and dynamic replanning | Completed |
| 8A | FastAPI backend and application API | Completed |
| 8B | React and TypeScript dashboard with DAG visualization | Planned |
| 8C | Real-time execution events and dashboard integration | Planned |

The NTI website is a prospective end-to-end benchmark for the platform, not part of the currently completed implementation.

## Getting started

The project currently targets Windows and PowerShell for its primary development workflow.

### Requirements

- Python 3.12 or newer
- Git
- Windows PowerShell (for the documented Windows shell executor)
- An NVIDIA NIM API key and configured endpoint only if you want to run live LLM inference

### Clone and install

\`\`\`powershell
git clone https://github.com/mostafawzy/TaskWeave.git
cd TaskWeave

python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1

python -m pip install --upgrade pip
pip install -e ".[dev,api]"
\`\`\`

### Configure environment

Create a local environment file:

\`\`\`powershell
Copy-Item .env.example .env
\`\`\`

The application can start without NVIDIA credentials, but live model inference requires a valid provider configuration. Set the exact endpoint and model identifier supplied by the provider:

\`\`\`dotenv
NVIDIA_API_KEY=your_api_key
NVIDIA_BASE_URL=your_provider_endpoint
NVIDIA_MODEL=your_model_identifier
\`\`\`

Do not commit \`.env\` or expose provider credentials in logs, issues, or source control. NVIDIA model availability, access conditions, and capabilities can vary by endpoint and must be verified before use.

### Initialize local storage

\`\`\`powershell
python scripts/init_db.py
\`\`\`

### Run the test suite

\`\`\`powershell
pytest
\`\`\`

The automated test suite is designed to run without live NVIDIA requests. Optional live-provider checks are separately gated.

## Running the API

Install the API extra as shown above, then start the application factory:

\`\`\`powershell
uvicorn app.api.main:create_app --factory --host 127.0.0.1 --port 8000
\`\`\`

- Health endpoint: \`http://127.0.0.1:8000/api/v1/health\`
- Readiness endpoint: \`http://127.0.0.1:8000/api/v1/health/ready\`
- OpenAPI UI: \`http://127.0.0.1:8000/docs\`
- OpenAPI schema: \`http://127.0.0.1:8000/openapi.json\`

The API factory accepts injected planning and execution components. A fully operational planning-and-execution deployment must compose and inject the configured \`PlanningEngine\` and \`ExecutionManager\`; starting the default factory alone does not configure live planning or DAG execution.

## Design principles

- **Dynamic, not hardcoded:** agent instances and task graphs are derived from the current objective.
- **Dependency-aware:** independent work can run concurrently; dependent work waits for prerequisites.
- **Policy-controlled execution:** agents operate only through authorized capabilities and assigned workspaces.
- **Evidence over self-reporting:** task completion is determined by validation results and artifact evidence.
- **Recoverable by design:** checkpoints, bounded retries, provenance, and versioned replanning support controlled recovery.
- **Provider-independent:** model integration is isolated behind an internal provider interface.
- **Incremental architecture:** SQLite and a single-process asynchronous scheduler are used initially; distributed infrastructure is deferred until justified by measured requirements.

## Security and current limitations

Orqestra is currently intended for local development and controlled single-user use.

- The API does not yet implement authentication or multi-user authorization. Do not expose it directly to the public internet.
- The execution runtime applies application-level policies and subprocess isolation, but it is **not** a hardened operating-system, container, or virtual-machine sandbox.
- Background API execution uses single-process asyncio tasks. Active tasks do not survive arbitrary process crashes; recovery depends on persisted state/checkpoints and explicit resume.
- The React dashboard and SSE/WebSocket streaming layer are not implemented yet.
- Live NVIDIA integration depends on valid credentials and a currently available endpoint. Catalog entries marked unverified must not be treated as confirmed model capabilities.

These limitations are explicit engineering boundaries, not claims of production-grade isolation or distributed availability.

## Documentation

- [System Architecture](docs/architecture.md)
- [Components](docs/components.md)
- [Data Models](docs/data_models.md)
- [Implementation Roadmap](docs/implementation_roadmap.md)
- [Planning Engine](docs/planning_engine.md)
- [Agent Factory and Runtime](docs/agent_factory.md)
- [Model Intelligence and Routing](docs/model_intelligence.md)
- [DAG Orchestration Engine](docs/orchestration_engine.md)
- [Unified Execution Runtime](docs/execution_runtime.md)
- [Workspace Management](docs/workspace_management.md)
- [Execution Security](docs/execution_security.md)
- [Validation Engine](docs/validation_engine.md)
- [Recovery Engine](docs/recovery_engine.md)
- [Dynamic Replanning](docs/dynamic_replanning.md)
- [DAG Versioning](docs/dag_versioning.md)
- [Artifact Provenance](docs/artifact_provenance.md)
- [API Architecture](docs/api_architecture.md)
- [API Reference](docs/api_reference.md)
- [Application Services](docs/application_services.md)
- [LLM Provider Strategy](docs/llm_provider_strategy.md)

---

**Created and maintained by [Mostafa Mohamed](https://github.com/mostafawzy).**
