"""Tests for DAGScheduler invariants, dependency ordering, and concurrency bounds."""

from __future__ import annotations

import pytest

from app.core.exceptions import ValidationError
from app.orchestration.scheduler import DAGScheduler
from app.orchestration.state_machine import TaskExecutionStatus
from app.schemas.dag import DAG, DAGEdge
from app.schemas.task import Task


def _diamond_dag() -> DAG:
    return DAG(
        graph_id="dag-diamond",
        graph_version=1,
        project_id="proj-1",
        nodes=[
            Task(id="a", title="A", objective="A"),
            Task(id="b", title="B", objective="B", dependencies=["a"]),
            Task(id="c", title="C", objective="C", dependencies=["a"]),
            Task(id="d", title="D", objective="D", dependencies=["b", "c"]),
        ],
    )


def test_single_task_and_linear_dag() -> None:
    single = DAG(
        graph_id="g-single",
        project_id="p1",
        nodes=[Task(id="only", title="Only", objective="Only")],
    )
    sched = DAGScheduler(single)
    assert sched.get_ready_tasks() == ["only"]
    sched.update_state("only", TaskExecutionStatus.QUEUED)
    assert sched.get_ready_tasks() == []
    sched.update_state("only", TaskExecutionStatus.SUCCEEDED)
    assert sched.is_complete() is True

    linear = DAG(
        graph_id="g-lin",
        project_id="p1",
        nodes=[
            Task(id="t1", title="T1", objective="O1"),
            Task(id="t2", title="T2", objective="O2", dependencies=["t1"]),
        ],
    )
    lsched = DAGScheduler(linear)
    assert lsched.get_ready_tasks() == ["t1"]
    lsched.update_state("t1", TaskExecutionStatus.QUEUED)
    lsched.update_state("t1", TaskExecutionStatus.RUNNING)
    # Prerequisite not yet SUCCEEDED -> t2 must NOT be ready
    assert lsched.get_ready_tasks() == []
    lsched.update_state("t1", TaskExecutionStatus.SUCCEEDED)
    assert lsched.get_ready_tasks() == ["t2"]


def test_diamond_parallelism_and_concurrency_cap() -> None:
    sched = DAGScheduler(_diamond_dag(), max_concurrent_tasks=1)
    assert sched.next_dispatchable_tasks() == ["a"]
    sched.update_state("a", TaskExecutionStatus.SUCCEEDED)
    # Both b and c are ready, but concurrency cap is 1
    assert sched.get_ready_tasks() == ["b", "c"]
    assert sched.next_dispatchable_tasks() == ["b"]

    sched2 = DAGScheduler(_diamond_dag(), max_concurrent_tasks=4)
    sched2.update_state("a", TaskExecutionStatus.SUCCEEDED)
    assert sched2.next_dispatchable_tasks() == ["b", "c"]
    sched2.update_state("b", TaskExecutionStatus.SUCCEEDED)
    # d must wait for BOTH b and c
    assert sched2.get_ready_tasks() == ["c"]
    sched2.update_state("c", TaskExecutionStatus.SUCCEEDED)
    assert sched2.get_ready_tasks() == ["d"]


def test_edges_only_dependencies_normalized() -> None:
    dag = DAG(
        graph_id="g-edges",
        project_id="p1",
        nodes=[
            Task(id="a", title="A", objective="A"),
            Task(id="b", title="B", objective="B"),
        ],
        edges=[DAGEdge(source="a", target="b")],
    )
    sched = DAGScheduler(dag)
    assert sched.prerequisites_of("b") == {"a"}
    assert sched.get_ready_tasks() == ["a"]


def test_failure_propagation_blocks_transitive_dependents() -> None:
    sched = DAGScheduler(_diamond_dag())
    sched.update_state("a", TaskExecutionStatus.FAILED)
    blocked = sched.propagate_failure("a")
    assert set(blocked) == {"b", "c", "d"}
    assert sched.tasks_in_state(TaskExecutionStatus.BLOCKED) == ["b", "c", "d"]


def test_invalid_concurrency_rejected() -> None:
    with pytest.raises(ValidationError):
        DAGScheduler(_diamond_dag(), max_concurrent_tasks=0)
