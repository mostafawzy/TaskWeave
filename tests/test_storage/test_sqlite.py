"""SQLite persistence layer tests."""

from __future__ import annotations

import pytest

from app.core.exceptions import PersistenceError
from app.schemas.agent import AgentSpec
from app.schemas.dag import DAG
from app.schemas.execution import ArtifactReference, ExecutionState, ExecutionStatus
from app.schemas.task import Task, TaskStatus
from app.storage.interfaces import ProjectRecord
from app.storage.sqlite import SQLiteStorage


def test_sqlite_initialization_and_crud() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    try:
        storage.initialize()

        project = ProjectRecord(project_id="proj-1", name="Agent Platform")
        storage.save_project(project)
        assert storage.get_project("proj-1") == project
        assert len(storage.list_projects()) == 1

        task = Task(id="t1", title="Init", objective="Initialize DB")
        storage.save_task("proj-1", task)
        assert storage.get_task("proj-1", "t1") == task
        assert len(storage.list_tasks("proj-1")) == 1

        dag_v1 = DAG(graph_id="g1", graph_version=1, project_id="proj-1", nodes=[task])
        storage.save_dag(dag_v1)
        assert storage.get_dag("g1", version=1) == dag_v1
        assert storage.get_dag("g1") == dag_v1
        assert storage.list_versions("g1") == [1]

        spec = AgentSpec(id="a1", role="Architect", objective="Design")
        storage.save_agent_spec("proj-1", spec)
        assert storage.get_agent_spec("proj-1", "a1") == spec

        state = ExecutionState(
            execution_id="exec-1",
            project_id="proj-1",
            task_states={"t1": TaskStatus.COMPLETED},
            status=ExecutionStatus.RUNNING,
        )
        storage.save_execution_state(state)
        assert storage.get_execution_state("exec-1") == state

        artifact = ArtifactReference(artifact_id="art-1", name="report.md")
        storage.save_artifact("proj-1", artifact)
        assert storage.list_artifacts("proj-1") == [artifact]
    finally:
        storage.close()


def test_sqlite_invalid_database_url_raises() -> None:
    with pytest.raises(PersistenceError):
        SQLiteStorage("postgres://user:pass@localhost/db")


def test_sqlite_missing_records_return_none() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    try:
        storage.initialize()
        assert storage.get_project("missing") is None
        assert storage.get_task("proj-1", "missing") is None
        assert storage.get_dag("missing") is None
        assert storage.get_agent_spec("proj-1", "missing") is None
        assert storage.get_execution_state("missing") is None
    finally:
        storage.close()


def test_sqlite_uninitialized_table_raises_persistence_error() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    try:
        with pytest.raises(PersistenceError):
            storage.get_project("proj-1")
    finally:
        storage.close()
