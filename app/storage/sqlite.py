"""SQLite implementation of the Phase 1 storage interfaces."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.core.exceptions import PersistenceError
from app.schemas.agent import AgentSpec
from app.schemas.dag import DAG
from app.schemas.execution import ArtifactReference, ExecutionState
from app.schemas.task import Task
from app.storage.interfaces import ProjectRecord


def _sqlite_path_from_url(database_url: str) -> str:
    """Convert a sqlite:/// URL into a filesystem path (or ':memory:')."""
    if database_url == ":memory:" or database_url == "sqlite:///:memory:":
        return ":memory:"
    if database_url.startswith("sqlite:///"):
        return database_url[len("sqlite:///") :]
    if database_url.startswith("sqlite://"):
        return database_url[len("sqlite://") :]
    raise PersistenceError(
        f"Unsupported database URL scheme for SQLiteStorage: '{database_url}'. "
        "Expected 'sqlite:///path/to/db.sqlite' or ':memory:'."
    )


class SQLiteStorage:
    """Lightweight SQLite persistence layer for Phase 1 foundation."""

    def __init__(self, database_url: str = "sqlite:///./workspace/agent.db") -> None:
        self._database_url = database_url
        self._db_path = _sqlite_path_from_url(database_url)
        self._shared_conn: sqlite3.Connection | None = None
        if self._db_path == ":memory:":
            self._shared_conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._shared_conn.row_factory = sqlite3.Row
        else:
            parent = Path(self._db_path).parent
            parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def session(self) -> Iterator[sqlite3.Connection]:
        """Explicit transaction/session context manager."""
        conn = self._shared_conn
        owns_conn = conn is None
        if owns_conn:
            try:
                conn = sqlite3.connect(self._db_path)
                conn.row_factory = sqlite3.Row
            except sqlite3.Error as exc:
                raise PersistenceError(f"Failed to open SQLite database: {exc}") from exc

        assert conn is not None
        try:
            yield conn
            conn.commit()
        except PersistenceError:
            conn.rollback()
            raise
        except sqlite3.Error as exc:
            conn.rollback()
            raise PersistenceError(f"SQLite operation failed: {exc}") from exc
        finally:
            if owns_conn:
                conn.close()

    def close(self) -> None:
        """Close persistent in-memory connection if open."""
        if self._shared_conn is not None:
            self._shared_conn.close()
            self._shared_conn = None

    def initialize(self) -> None:
        """Create required tables if they do not exist."""
        schema_sql = """
        CREATE TABLE IF NOT EXISTS projects (
            project_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS tasks (
            project_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY (project_id, task_id)
        );

        CREATE TABLE IF NOT EXISTS dags (
            graph_id TEXT NOT NULL,
            graph_version INTEGER NOT NULL,
            project_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (graph_id, graph_version)
        );

        CREATE TABLE IF NOT EXISTS agent_specs (
            project_id TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY (project_id, agent_id)
        );

        CREATE TABLE IF NOT EXISTS execution_states (
            execution_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS artifacts (
            project_id TEXT NOT NULL,
            artifact_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY (project_id, artifact_id)
        );

        CREATE TABLE IF NOT EXISTS agent_states (
            agent_id TEXT PRIMARY KEY,
            state TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_lifecycle_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            timestamp TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            completed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS model_profiles (
            provider TEXT NOT NULL,
            model_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY (provider, model_id)
        );

        CREATE TABLE IF NOT EXISTS routing_decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT,
            task_id TEXT,
            payload_json TEXT NOT NULL,
            selected_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS model_outcomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            provider TEXT NOT NULL,
            model_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            recorded_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS benchmark_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dataset_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            model_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            run_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS executions (
            execution_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            dag_id TEXT NOT NULL,
            dag_version INTEGER NOT NULL,
            status TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS task_executions (
            execution_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            PRIMARY KEY (execution_id, task_id)
        );

        CREATE TABLE IF NOT EXISTS execution_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            execution_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            timestamp TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS execution_checkpoints (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            checkpoint_id TEXT NOT NULL,
            execution_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS workspaces (
            workspace_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            execution_id TEXT,
            task_id TEXT,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS execution_operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL,
            execution_id TEXT,
            task_id TEXT,
            agent_id TEXT,
            payload_json TEXT NOT NULL,
            completed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS execution_audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL,
            execution_id TEXT,
            payload_json TEXT NOT NULL,
            timestamp TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS validation_results (
            validation_id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            status TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            completed_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_val_exec ON validation_results(execution_id);

        CREATE TABLE IF NOT EXISTS failure_records (
            failure_id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            category TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_fail_exec ON failure_records(execution_id);

        CREATE TABLE IF NOT EXISTS recovery_attempts (
            attempt_id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            task_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_rec_exec ON recovery_attempts(execution_id);

        CREATE TABLE IF NOT EXISTS dag_revisions (
            revision_id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            revision_number INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_dagrev_exec ON dag_revisions(execution_id);

        CREATE TABLE IF NOT EXISTS artifact_provenance (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            artifact_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            execution_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_prov_art ON artifact_provenance(artifact_id);

        CREATE TABLE IF NOT EXISTS planning_results (
            plan_id TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_plan_proj ON planning_results(project_id);

        CREATE TABLE IF NOT EXISTS execution_idempotency (
            idempotency_key TEXT PRIMARY KEY,
            project_id TEXT NOT NULL,
            execution_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS approvals (
            approval_id TEXT PRIMARY KEY,
            execution_id TEXT NOT NULL,
            task_id TEXT,
            status TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_appr_exec ON approvals(execution_id);
        """
        with self.session() as conn:
            conn.executescript(schema_sql)

    # --- Projects ---
    def save_project(self, project: ProjectRecord) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO projects
                (project_id, name, description, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    project.project_id,
                    project.name,
                    project.description,
                    json.dumps(project.metadata),
                    project.created_at.isoformat(),
                ),
            )

    def get_project(self, project_id: str) -> ProjectRecord | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        if row is None:
            return None
        return ProjectRecord(
            project_id=row["project_id"],
            name=row["name"],
            description=row["description"],
            metadata=json.loads(row["metadata_json"]),
            created_at=row["created_at"],
        )

    def list_projects(self) -> list[ProjectRecord]:
        with self.session() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY created_at ASC").fetchall()
        return [
            ProjectRecord(
                project_id=row["project_id"],
                name=row["name"],
                description=row["description"],
                metadata=json.loads(row["metadata_json"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # --- Tasks ---
    def save_task(self, project_id: str, task: Task) -> None:
        with self.session() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO tasks (project_id, task_id, payload_json) VALUES (?, ?, ?)",
                (project_id, task.id, task.model_dump_json()),
            )

    def get_task(self, project_id: str, task_id: str) -> Task | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM tasks WHERE project_id = ? AND task_id = ?",
                (project_id, task_id),
            ).fetchone()
        if row is None:
            return None
        return Task.model_validate_json(row["payload_json"])

    def list_tasks(self, project_id: str) -> list[Task]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM tasks WHERE project_id = ? ORDER BY task_id ASC",
                (project_id,),
            ).fetchall()
        return [Task.model_validate_json(row["payload_json"]) for row in rows]

    # --- DAGs ---
    def save_dag(self, dag: DAG) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO dags
                (graph_id, graph_version, project_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    dag.graph_id,
                    dag.graph_version,
                    dag.project_id,
                    dag.model_dump_json(),
                    dag.created_at.isoformat(),
                ),
            )

    def get_dag(self, graph_id: str, version: int | None = None) -> DAG | None:
        with self.session() as conn:
            if version is None:
                row = conn.execute(
                    """
                    SELECT payload_json FROM dags
                    WHERE graph_id = ?
                    ORDER BY graph_version DESC LIMIT 1
                    """,
                    (graph_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT payload_json FROM dags WHERE graph_id = ? AND graph_version = ?",
                    (graph_id, version),
                ).fetchone()
        if row is None:
            return None
        return DAG.model_validate_json(row["payload_json"])

    def list_versions(self, graph_id: str) -> list[int]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT graph_version FROM dags WHERE graph_id = ? ORDER BY graph_version ASC",
                (graph_id,),
            ).fetchall()
        return [int(row["graph_version"]) for row in rows]

    # --- AgentSpecs ---
    def save_agent_spec(self, project_id: str, spec: AgentSpec) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO agent_specs (project_id, agent_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (project_id, spec.id, spec.model_dump_json()),
            )

    def get_agent_spec(self, project_id: str, agent_id: str) -> AgentSpec | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM agent_specs WHERE project_id = ? AND agent_id = ?",
                (project_id, agent_id),
            ).fetchone()
        if row is None:
            return None
        return AgentSpec.model_validate_json(row["payload_json"])

    # --- ExecutionState ---
    def save_execution_state(self, state: ExecutionState) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO execution_states
                (execution_id, project_id, payload_json, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    state.execution_id,
                    state.project_id,
                    state.model_dump_json(),
                    state.updated_at.isoformat(),
                ),
            )

    def get_execution_state(self, execution_id: str) -> ExecutionState | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM execution_states WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
        if row is None:
            return None
        return ExecutionState.model_validate_json(row["payload_json"])

    # --- Artifacts ---
    def save_artifact(self, project_id: str, artifact: ArtifactReference) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO artifacts (project_id, artifact_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (project_id, artifact.artifact_id, artifact.model_dump_json()),
            )

    def list_artifacts(self, project_id: str) -> list[ArtifactReference]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM artifacts WHERE project_id = ? ORDER BY artifact_id ASC",
                (project_id,),
            ).fetchall()
        return [ArtifactReference.model_validate_json(row["payload_json"]) for row in rows]

    # --- Agent Runtime State, Events, Results ---
    def save_agent_state(self, agent_id: str, state: str) -> None:
        from datetime import datetime, timezone

        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO agent_states (agent_id, state, updated_at)
                VALUES (?, ?, ?)
                """,
                (agent_id, state, datetime.now(timezone.utc).isoformat()),
            )

    def get_agent_state(self, agent_id: str) -> str | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT state FROM agent_states WHERE agent_id = ?",
                (agent_id,),
            ).fetchone()
        return str(row["state"]) if row is not None else None

    def save_lifecycle_event(self, event: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO agent_lifecycle_events (agent_id, payload_json, timestamp)
                VALUES (?, ?, ?)
                """,
                (event.agent_id, event.model_dump_json(), event.timestamp.isoformat()),
            )

    def list_lifecycle_events(self, agent_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM agent_lifecycle_events
                WHERE agent_id = ? ORDER BY id ASC
                """,
                (agent_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_agent_result(self, result: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO agent_results (agent_id, payload_json, completed_at)
                VALUES (?, ?, ?)
                """,
                (result.agent_id, result.model_dump_json(), result.completed_at.isoformat()),
            )

    def list_agent_results(self, agent_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM agent_results
                WHERE agent_id = ? ORDER BY id ASC
                """,
                (agent_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # --- Model Profiles, Routing Decisions, Outcomes, Benchmarks ---
    def save_model_profile(self, profile: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO model_profiles (provider, model_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (profile.provider.lower(), profile.model_id, profile.model_dump_json()),
            )

    def get_model_profile(self, provider: str, model_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM model_profiles WHERE provider = ? AND model_id = ?",
                (provider.lower(), model_id),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def save_routing_decision(
        self,
        result: Any,
        *,
        agent_id: str | None = None,
        task_id: str | None = None,
    ) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO routing_decisions (agent_id, task_id, payload_json, selected_at)
                VALUES (?, ?, ?, ?)
                """,
                (agent_id, task_id, result.model_dump_json(), result.selected_at.isoformat()),
            )

    def list_routing_decisions(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        with self.session() as conn:
            if agent_id is None:
                rows = conn.execute(
                    "SELECT payload_json FROM routing_decisions ORDER BY id ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM routing_decisions WHERE agent_id = ? ORDER BY id ASC",
                    (agent_id,),
                ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_model_outcome(self, outcome: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO model_outcomes (provider, model_id, payload_json, recorded_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    outcome.provider.lower(),
                    outcome.model_id,
                    outcome.model_dump_json(),
                    outcome.recorded_at.isoformat(),
                ),
            )

    def save_benchmark_run(self, run: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO benchmark_runs (dataset_id, provider, model_id, payload_json, run_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    run.dataset_id,
                    run.provider.lower(),
                    run.model_id,
                    run.model_dump_json(),
                    run.run_at.isoformat(),
                ),
            )

    def list_benchmark_runs(self, dataset_id: str | None = None) -> list[dict[str, Any]]:
        with self.session() as conn:
            if dataset_id is None:
                rows = conn.execute(
                    "SELECT payload_json FROM benchmark_runs ORDER BY id ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM benchmark_runs WHERE dataset_id = ? ORDER BY id ASC",
                    (dataset_id,),
                ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # --- Phase 5 Orchestration Persistence ---
    def save_execution(self, record: dict[str, Any]) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO executions
                (execution_id, project_id, dag_id, dag_version, status, payload_json, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record["execution_id"],
                    record["project_id"],
                    record["dag_id"],
                    record["dag_version"],
                    record["status"],
                    json.dumps(record, default=str),
                    record["updated_at"],
                ),
            )

    def get_execution(self, execution_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM executions WHERE execution_id = ?",
                (execution_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def save_task_execution(self, record: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO task_executions (execution_id, task_id, payload_json)
                VALUES (?, ?, ?)
                """,
                (record.execution_id, record.task_id, record.model_dump_json()),
            )

    def list_task_executions(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM task_executions WHERE execution_id = ? ORDER BY task_id ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_execution_event(self, event: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO execution_events (execution_id, payload_json, timestamp)
                VALUES (?, ?, ?)
                """,
                (event.execution_id, event.model_dump_json(), event.timestamp.isoformat()),
            )

    def list_execution_events(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM execution_events WHERE execution_id = ? ORDER BY id ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_execution_checkpoint(self, checkpoint: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO execution_checkpoints (checkpoint_id, execution_id, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    checkpoint.checkpoint_id,
                    checkpoint.execution_id,
                    checkpoint.model_dump_json(),
                    checkpoint.created_at.isoformat(),
                ),
            )

    def get_latest_execution_checkpoint(self, execution_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                """
                SELECT payload_json FROM execution_checkpoints
                WHERE execution_id = ? ORDER BY id DESC LIMIT 1
                """,
                (execution_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def list_execution_checkpoints(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM execution_checkpoints WHERE execution_id = ? ORDER BY id ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # --- Phase 6 Execution Runtime Persistence ---
    def save_workspace(self, record: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO workspaces
                (workspace_id, project_id, execution_id, task_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.workspace_id,
                    record.project_id,
                    record.execution_id,
                    record.task_id,
                    record.model_dump_json(),
                    record.created_at.isoformat(),
                ),
            )

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def save_execution_operation(self, request: Any, result: Any) -> None:
        payload = {
            "request_id": request.request_id,
            "workspace_id": request.workspace_id,
            "domain": request.domain.value,
            "operation": request.operation,
            "status": result.status.value,
            "exit_code": result.exit_code,
            "duration_ms": result.duration_ms,
            "artifacts": [a.model_dump() for a in result.artifacts],
            "error_category": result.error_category,
            "error_message": result.error_message,
        }
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO execution_operations
                (request_id, execution_id, task_id, agent_id, payload_json, completed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    request.request_id,
                    request.execution_id,
                    request.task_id,
                    request.agent_id,
                    json.dumps(payload, default=str),
                    result.completed_at.isoformat(),
                ),
            )

    def list_execution_operations(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM execution_operations
                WHERE execution_id = ? ORDER BY id ASC
                """,
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_execution_audit_event(self, event: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO execution_audit_events (request_id, execution_id, payload_json, timestamp)
                VALUES (?, ?, ?, ?)
                """,
                (
                    event.request_id,
                    event.execution_id,
                    event.model_dump_json(),
                    event.timestamp.isoformat(),
                ),
            )

    def list_execution_audit_events(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM execution_audit_events
                WHERE execution_id = ? ORDER BY id ASC
                """,
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # --- Phase 7 Validation, Recovery, Revisions & Provenance ---
    def save_validation_result(self, result: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO validation_results
                (validation_id, execution_id, task_id, status, payload_json, completed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    result.validation_id,
                    result.execution_id,
                    result.task_id,
                    result.status.value,
                    result.model_dump_json(),
                    result.completed_at.isoformat(),
                ),
            )

    def list_validation_results(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM validation_results WHERE execution_id = ? ORDER BY completed_at ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_failure_record(self, record: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO failure_records
                (failure_id, execution_id, task_id, category, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.failure_id,
                    record.execution_id,
                    record.task_id,
                    record.category.value,
                    record.model_dump_json(),
                    record.created_at.isoformat(),
                ),
            )

    def list_failure_records(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM failure_records WHERE execution_id = ? ORDER BY created_at ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_recovery_attempt(self, attempt: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO recovery_attempts
                (attempt_id, execution_id, task_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    attempt.attempt_id,
                    attempt.execution_id,
                    attempt.task_id,
                    attempt.model_dump_json(),
                    attempt.created_at.isoformat(),
                ),
            )

    def list_recovery_attempts(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM recovery_attempts WHERE execution_id = ? ORDER BY created_at ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_dag_revision(self, revision: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO dag_revisions
                (revision_id, execution_id, revision_number, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    revision.revision_id,
                    revision.execution_id,
                    revision.revision_number,
                    revision.model_dump_json(),
                    revision.created_at.isoformat(),
                ),
            )

    def list_dag_revisions(self, execution_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM dag_revisions WHERE execution_id = ? ORDER BY revision_number ASC",
                (execution_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def save_artifact_provenance(self, record: Any) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT INTO artifact_provenance
                (artifact_id, version, execution_id, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    record.artifact_id,
                    record.version,
                    record.execution_id,
                    record.model_dump_json(),
                    record.created_at.isoformat(),
                ),
            )

    def list_artifact_provenance(self, artifact_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM artifact_provenance WHERE artifact_id = ? ORDER BY version ASC",
                (artifact_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # --- Phase 8A API Helpers (Plans, Idempotency, Approvals, Queries) ---
    def delete_project(self, project_id: str) -> bool:
        with self.session() as conn:
            cur = conn.execute("DELETE FROM projects WHERE project_id = ?", (project_id,))
        return cur.rowcount > 0

    def save_plan(self, plan_id: str, project_id: str, payload: dict[str, Any], created_at: str) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO planning_results (plan_id, project_id, payload_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (plan_id, project_id, json.dumps(payload, default=str), created_at),
            )

    def get_plan(self, plan_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM planning_results WHERE plan_id = ?",
                (plan_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def list_plans(self, project_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM planning_results WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def list_executions(self, project_id: str | None = None, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        with self.session() as conn:
            if project_id is None:
                rows = conn.execute(
                    "SELECT payload_json FROM executions ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM executions WHERE project_id = ? ORDER BY updated_at DESC LIMIT ? OFFSET ?",
                    (project_id, limit, offset),
                ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def get_idempotency_execution(self, key: str) -> str | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT execution_id FROM execution_idempotency WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        return str(row["execution_id"]) if row is not None else None

    def save_idempotency_execution(self, key: str, project_id: str, execution_id: str, created_at: str) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO execution_idempotency
                (idempotency_key, project_id, execution_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (key, project_id, execution_id, created_at),
            )

    def find_task_execution(self, task_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM task_executions WHERE task_id = ? ORDER BY rowid DESC LIMIT 1",
                (task_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def list_validations_by_task(self, task_id: str) -> list[dict[str, Any]]:
        with self.session() as conn:
            rows = conn.execute(
                "SELECT payload_json FROM validation_results WHERE task_id = ? ORDER BY completed_at DESC",
                (task_id,),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def get_validation_result(self, validation_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM validation_results WHERE validation_id = ?",
                (validation_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def get_dag_revision(self, revision_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM dag_revisions WHERE revision_id = ?",
                (revision_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def save_approval(self, approval: dict[str, Any]) -> None:
        with self.session() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO approvals
                (approval_id, execution_id, task_id, status, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    approval["approval_id"],
                    approval["execution_id"],
                    approval.get("task_id"),
                    approval["status"],
                    json.dumps(approval, default=str),
                    approval["created_at"],
                ),
            )

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self.session() as conn:
            row = conn.execute(
                "SELECT payload_json FROM approvals WHERE approval_id = ?",
                (approval_id,),
            ).fetchone()
        return json.loads(row["payload_json"]) if row is not None else None

    def list_approvals(self, status: str | None = None) -> list[dict[str, Any]]:
        with self.session() as conn:
            if status is None:
                rows = conn.execute(
                    "SELECT payload_json FROM approvals ORDER BY created_at DESC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload_json FROM approvals WHERE status = ? ORDER BY created_at DESC",
                    (status,),
                ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    def ping(self) -> bool:
        with self.session() as conn:
            conn.execute("SELECT 1").fetchone()
        return True
