"""Offline tests for FailureAnalyzer, RecoveryManager, DAGRevisionManager & partial Replanner."""

from __future__ import annotations

from app.schemas.dag import DAG
from app.schemas.planning import TaskContract
from app.schemas.task import Task
from app.storage.sqlite import SQLiteStorage
from app.validation.dag_revision import DAGRevisionManager
from app.validation.failure_analyzer import FailureAnalyzer
from app.validation.recovery import RecoveryManager, RecoveryPolicy
from app.validation.replanner import Replanner
from app.validation.schemas import (
    FailureCategory,
    RecoveryAction,
    ValidationCheck,
    ValidationResult,
    ValidationStatus,
)


def test_failure_analysis_and_bounded_recovery_with_persistence() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        analyzer = FailureAnalyzer(persistence=storage)
        val_fail = ValidationResult(
            validation_id="v1",
            task_id="t1",
            execution_id="exec-1",
            project_id="p1",
            status=ValidationStatus.FAILED,
            checks=[
                ValidationCheck(
                    check_id="syntax:app.py",
                    check_type="code",
                    status=ValidationStatus.FAILED,
                    error_details="SyntaxError at line 1: invalid syntax",
                )
            ],
        )
        failure = analyzer.analyze_validation_failure(val_fail, affected_tasks=["t2"])
        assert failure.category == FailureCategory.CODE_ERROR
        assert failure.retryable is True
        assert len(storage.list_failure_records("exec-1")) == 1

        mgr = RecoveryManager(
            policy=RecoveryPolicy(max_attempts_per_task=1, allow_repair=True, allow_replan=True),
            persistence=storage,
        )
        contract = TaskContract(task_id="t1", objective="Create app.py", acceptance_criteria=["Parses"])
        first = mgr.decide(failure, task_contract=contract)
        assert first.action == RecoveryAction.REPAIR_TASK
        assert "SyntaxError" in str(first.repair_context["evidence"])

        # Exhausted -> requests REPLAN
        second = mgr.decide(failure, task_contract=contract)
        assert second.action == RecoveryAction.REPLAN
        assert len(storage.list_recovery_attempts("exec-1")) == 2
    finally:
        storage.close()


def test_partial_dag_replanning_preserves_independent_branch_and_rejects_cycles() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        rev_mgr = DAGRevisionManager(persistence=storage)
        replanner = Replanner(rev_mgr)

        # Original: A -> B -> D, and A -> C -> E
        original = DAG(
            graph_id="dag-1",
            graph_version=1,
            project_id="p1",
            nodes=[
                Task(id="A", title="A", objective="A"),
                Task(id="B", title="B", objective="B", dependencies=["A"]),
                Task(id="C", title="C", objective="C", dependencies=["A"]),
                Task(id="D", title="D", objective="D", dependencies=["B"]),
                Task(id="E", title="E", objective="E", dependencies=["C"]),
            ],
        )
        rev1 = rev_mgr.create_revision(
            project_id="p1",
            execution_id="exec-r",
            dag=original,
            reason="Initial plan",
        )
        assert rev1.revision_number == 1

        # Replan B -> D while preserving A, C, E
        res = replanner.replan_subgraph(
            project_id="p1",
            execution_id="exec-r",
            current_dag=original,
            failed_task_id="B",
            completed_task_ids={"A", "C", "E"},
            replacement_tasks=[
                Task(id="B2", title="B2", objective="Fixed B", dependencies=["A"]),
                Task(id="D2", title="D2", objective="New D", dependencies=["B2"]),
            ],
            reason="B failed validation",
            source_failure_ids=["fail-1"],
        )
        assert res.accepted is True
        assert res.revision is not None
        assert res.revision.revision_number == 2
        assert res.preserved_task_ids == ["A", "C", "E"]
        assert set(res.invalidated_task_ids) == {"B", "D"}
        assert len(storage.list_dag_revisions("exec-r")) == 2

        # Cycle rejected; prior valid revision preserved
        bad = replanner.replan_subgraph(
            project_id="p1",
            execution_id="exec-r",
            current_dag=res.revision.dag,
            failed_task_id="B2",
            completed_task_ids={"A", "C", "E"},
            replacement_tasks=[
                Task(id="X", title="X", objective="X", dependencies=["Y"]),
                Task(id="Y", title="Y", objective="Y", dependencies=["X"]),
            ],
            reason="Bad cyclic proposal",
        )
        assert bad.accepted is False
        assert rev_mgr.latest("exec-r").revision_number == 2  # type: ignore[union-attr]
    finally:
        storage.close()
