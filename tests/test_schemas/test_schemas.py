"""Core Pydantic schema and DAG validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas.agent import AgentSpec
from app.schemas.dag import DAG, DAGEdge
from app.schemas.execution import ExecutionState, ExecutionStatus
from app.schemas.model import AccessClassification, CapabilityLevel, ModelProfile
from app.schemas.task import Task, TaskPriority, TaskStatus


def test_valid_task() -> None:
    task = Task(
        id="t1",
        title="Define schema",
        objective="Create core Pydantic schemas",
        priority=TaskPriority.HIGH,
        status=TaskStatus.PENDING,
    )
    assert task.id == "t1"
    assert task.status == TaskStatus.PENDING


def test_invalid_task_fields() -> None:
    with pytest.raises(ValidationError):
        Task(id="   ", title="Bad", objective="Bad")
    with pytest.raises(ValidationError):
        Task(id="t1", title="Bad", objective="Bad", status="UNKNOWN_STATUS")  # type: ignore[arg-type]


def test_valid_agent_spec() -> None:
    spec = AgentSpec(
        id="agent-1",
        role="Backend Architect",
        objective="Design data contracts",
        tool_permissions=["read_file"],
    )
    assert spec.id == "agent-1"
    assert spec.execution_limits.max_steps == 10


def test_valid_model_profile_unknowns_allowed() -> None:
    profile = ModelProfile(
        model_id="example/model",
        provider="nvidia",
        display_name="Example Model",
        access_classification=AccessClassification.PREVIEW,
        coding_capability=CapabilityLevel.UNKNOWN,
    )
    assert profile.context_window is None
    assert profile.tool_calling_support is None
    assert profile.structured_output_support is None


def test_valid_dag_and_topological_order() -> None:
    dag = DAG(
        graph_id="g1",
        graph_version=1,
        project_id="proj-1",
        nodes=[
            Task(id="a", title="A", objective="A"),
            Task(id="b", title="B", objective="B", dependencies=["a"]),
            Task(id="c", title="C", objective="C", dependencies=["b"]),
        ],
    )
    result = dag.validate_structure()
    assert result.is_valid is True
    assert result.topological_order == ["a", "b", "c"]


def test_dag_duplicate_ids_rejected() -> None:
    with pytest.raises(ValidationError, match="Duplicate task IDs"):
        DAG(
            graph_id="g1",
            project_id="proj-1",
            nodes=[
                Task(id="a", title="A", objective="A"),
                Task(id="a", title="A dup", objective="A dup"),
            ],
        )


def test_dag_missing_dependency_rejected() -> None:
    with pytest.raises(ValidationError, match="Missing dependency reference"):
        DAG(
            graph_id="g1",
            project_id="proj-1",
            nodes=[
                Task(id="a", title="A", objective="A", dependencies=["nonexistent"]),
            ],
        )


def test_dag_self_dependency_rejected() -> None:
    with pytest.raises(ValidationError, match="Self-dependency"):
        DAG(
            graph_id="g1",
            project_id="proj-1",
            nodes=[Task(id="a", title="A", objective="A")],
            edges=[DAGEdge(source="a", target="a")],
        )


def test_dag_circular_dependency_rejected() -> None:
    with pytest.raises(ValidationError, match="Circular dependency"):
        DAG(
            graph_id="g1",
            project_id="proj-1",
            nodes=[
                Task(id="a", title="A", objective="A", dependencies=["b"]),
                Task(id="b", title="B", objective="B", dependencies=["a"]),
            ],
        )


def test_execution_state_validation() -> None:
    state = ExecutionState(
        execution_id="exec-1",
        project_id="proj-1",
        current_graph_version=1,
        task_states={"a": TaskStatus.COMPLETED},
        status=ExecutionStatus.RUNNING,
    )
    assert state.status == ExecutionStatus.RUNNING

    with pytest.raises(ValidationError):
        ExecutionState(
            execution_id="exec-2",
            project_id="proj-1",
            status="INVALID_STATE",  # type: ignore[arg-type]
        )
