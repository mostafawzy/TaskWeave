"""Provider-independent repository interfaces for persistence.

Future storage backends (e.g., PostgreSQL) can implement these protocols
without changing application logic.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agent import AgentSpec
from app.schemas.dag import DAG
from app.schemas.execution import ArtifactReference, ExecutionState
from app.schemas.task import Task


class ProjectRecord(BaseModel):
    """Minimal persisted project metadata."""

    model_config = ConfigDict(extra="forbid")

    project_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    description: str = Field(default="")
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


@runtime_checkable
class ProjectRepository(Protocol):
    """Interface for storing and retrieving project records."""

    def save_project(self, project: ProjectRecord) -> None: ...
    def get_project(self, project_id: str) -> ProjectRecord | None: ...
    def list_projects(self) -> list[ProjectRecord]: ...


@runtime_checkable
class TaskRepository(Protocol):
    """Interface for storing and retrieving tasks."""

    def save_task(self, project_id: str, task: Task) -> None: ...
    def get_task(self, project_id: str, task_id: str) -> Task | None: ...
    def list_tasks(self, project_id: str) -> list[Task]: ...


@runtime_checkable
class DAGRepository(Protocol):
    """Interface for storing and retrieving versioned DAGs."""

    def save_dag(self, dag: DAG) -> None: ...
    def get_dag(self, graph_id: str, version: int | None = None) -> DAG | None: ...
    def list_versions(self, graph_id: str) -> list[int]: ...


@runtime_checkable
class AgentSpecRepository(Protocol):
    """Interface for storing and retrieving AgentSpec definitions."""

    def save_agent_spec(self, project_id: str, spec: AgentSpec) -> None: ...
    def get_agent_spec(self, project_id: str, agent_id: str) -> AgentSpec | None: ...


@runtime_checkable
class ExecutionStateRepository(Protocol):
    """Interface for storing and retrieving ExecutionState snapshots."""

    def save_execution_state(self, state: ExecutionState) -> None: ...
    def get_execution_state(self, execution_id: str) -> ExecutionState | None: ...


@runtime_checkable
class ArtifactRepository(Protocol):
    """Interface for storing and retrieving artifact references."""

    def save_artifact(self, project_id: str, artifact: ArtifactReference) -> None: ...
    def list_artifacts(self, project_id: str) -> list[ArtifactReference]: ...


@runtime_checkable
class AgentRuntimeRepository(Protocol):
    """Interface for storing agent runtime states, lifecycle events, and results."""

    def save_agent_state(self, agent_id: str, state: str) -> None: ...
    def get_agent_state(self, agent_id: str) -> str | None: ...
    def save_lifecycle_event(self, event: Any) -> None: ...
    def list_lifecycle_events(self, agent_id: str) -> list[dict[str, Any]]: ...
    def save_agent_result(self, result: Any) -> None: ...
    def list_agent_results(self, agent_id: str) -> list[dict[str, Any]]: ...


@runtime_checkable
class OrchestrationRepository(Protocol):
    """Interface for storing Phase 5 executions, task records, events, and checkpoints."""

    def save_execution(self, record: dict[str, Any]) -> None: ...
    def get_execution(self, execution_id: str) -> dict[str, Any] | None: ...
    def save_task_execution(self, record: Any) -> None: ...
    def list_task_executions(self, execution_id: str) -> list[dict[str, Any]]: ...
    def save_execution_event(self, event: Any) -> None: ...
    def list_execution_events(self, execution_id: str) -> list[dict[str, Any]]: ...
    def save_execution_checkpoint(self, checkpoint: Any) -> None: ...
    def get_latest_execution_checkpoint(self, execution_id: str) -> dict[str, Any] | None: ...
    def list_execution_checkpoints(self, execution_id: str) -> list[dict[str, Any]]: ...
