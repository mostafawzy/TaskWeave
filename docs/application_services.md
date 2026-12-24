# Application Services (Phase 8A)

Located in `app/services/application.py`:

- **`ExecutionManager`**: Tracks single-process `asyncio.Task` background executions, prevents duplicate workers, supports cooperative cancellation, resume, and graceful shutdown.
- **`ProjectService`**: Project CRUD with pagination and deletion guards preventing removal of projects with active or historical executions.
- **`PlanningApplicationService`**: Runs `PlanningEngine.plan()` and persists plans without auto-executing DAGs.
- **`ExecutionApplicationService`**: Validates plan-project ownership, enforces idempotency keys, persists initial execution records, and dispatches via `ExecutionManager`.
- **`QueryService`**: Read-only queries for tasks, safe agent metadata, models (preserving `UNVERIFIED` status), routing decisions, validations, recoveries, DAG revisions, and approvals.
