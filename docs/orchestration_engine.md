# DAG Orchestration & Execution Engine (Phase 5)

## 1. LangGraph Evaluation & Architectural Decision

| Criterion | Custom `asyncio` DAG Engine | LangGraph |
|---|---|---|
| Dynamic DAGs & versioning | Direct reuse of Phase 1 `DAG` + checksums | Requires translating `DAG` to `StateGraph` |
| Integration with `AgentFactory` / `ModelRouter` | Zero-overhead, explicit attempt IDs | Extra adapter wrapper layer |
| Checkpointing & resume | Uses existing `OrchestrationRepository` + SQLite | Introduces separate checkpointer abstraction |
| Dependency & Python 3.14 footprint | Zero new dependencies (stdlib `asyncio`) | Adds heavy dependency tree |
| Determinism & debugging | Explicit state machine & event stream | Framework-internal execution loop |

**Decision**: Implement a **lightweight custom `asyncio` DAG orchestration engine** (`app/orchestration/`). LangGraph is not added in Phase 5.

## 2. Overall Orchestration Architecture

```mermaid
flowchart TD
    Plan["PlanningResult (Phase 2)"] --> Engine["OrchestrationEngine"]
    Engine --> Sched["DAGScheduler (Deterministic)"]
    Engine --> Builder["AgentSpecBuilder (Phase 3)"]
    Builder --> Factory["AgentFactory (Phase 3)"]
    Factory --> Router["ModelRouter (Phase 4)"]
    Factory --> Runtime["AgentRuntime (Phase 3)"]
    Runtime --> Engine
    Engine --> Ckpt["CheckpointManager"]
    Ckpt --> DB["SQLiteStorage (OrchestrationRepository)"]
```

## 3. DAG Scheduling Lifecycle

```mermaid
flowchart LR
    Val["Validate DAG"] --> Ready["Find Ready Tasks\n(all prerequisites SUCCEEDED)"]
    Ready --> Slots["Bound by\nmax_concurrent_tasks"]
    Slots --> Dispatch["Dispatch via asyncio.create_task"]
    Dispatch --> Wait["asyncio.wait(FIRST_COMPLETED)"]
    Wait --> Done{"All tasks\nterminal?"}
    Done -- "No" --> Ready
    Done -- "Yes" --> Final["ExecutionResult"]
```

## 4. Task State Machine

Kept strictly separate from `AgentLifecycleState` and Phase 1 `TaskStatus`.

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> READY
    PENDING --> BLOCKED
    PENDING --> CANCELLED
    READY --> QUEUED
    READY --> BLOCKED
    READY --> CANCELLED
    QUEUED --> RUNNING
    QUEUED --> FAILED
    QUEUED --> CANCELLED
    RUNNING --> SUCCEEDED
    RUNNING --> FAILED
    RUNNING --> CANCELLED
    FAILED --> RETRYING
    FAILED --> CANCELLED
    RETRYING --> QUEUED
    RETRYING --> CANCELLED
    SUCCEEDED --> [*]
    BLOCKED --> [*]
    SKIPPED --> [*]
    CANCELLED --> [*]
```

## 5. Failure & Dependency Propagation

```mermaid
flowchart TD
    Fail["Task Failure"] --> Retry{"Retryable &\nretries left?"}
    Retry -- "Yes" --> Requeue["FAILED -> RETRYING -> QUEUED\n(new attempt-scoped agent_id)"]
    Retry -- "No" --> Block["Propagate BLOCKED to\ntransitive dependents"]
    Block --> Policy{"DAGFailurePolicy"}
    Policy -- "fail_fast" --> Cancel["Signal cancel_event"]
    Policy -- "continue_independent" --> Continue["Allow unrelated branches to finish"]
```

## 6. Checkpoint & Resume Flow

```mermaid
flowchart TD
    Load["Load latest ExecutionCheckpoint"] --> Verify["Verify DAG ID, version & SHA-256 checksum"]
    Verify --> Restore["Restore task_states in DAGScheduler\n(SUCCEEDED marked dispatched)"]
    Restore --> Skip["Skip already SUCCEEDED tasks"]
    Skip --> Recompute["Recompute ready incomplete tasks"]
    Recompute --> Run["Continue _run_loop"]
```

## Deferred Work
- Python/Shell/Git/filesystem execution tools and sandboxing (Phase 6).
- Validation Engine, autonomous repair, and DAG replanning (Phase 7).
- FastAPI application and React dashboard (Phase 8).
- NTI website benchmark project.
