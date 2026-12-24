"""Comprehensive offline FastAPI TestClient tests for Phase 8A."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi.testclient import TestClient

from app.agents.results import AgentResult, AgentResultStatus
from app.api.main import create_app
from app.llm.registry import ModelRegistry
from app.orchestration.engine import OrchestrationEngine
from app.schemas.dag import DAG
from app.schemas.model import AvailabilityStatus, ModelCategory, ModelProfile
from app.schemas.planning import (
    PlanningQualityResult,
    PlanningResult,
    ProjectRequest,
    RepositoryContext,
    RequirementAnalysis,
    TaskContract,
)
from app.schemas.task import Task
from app.services.application import ExecutionManager
from app.storage.sqlite import SQLiteStorage
from app.validation.schemas import (
    DAGRevision,
    FailureCategory,
    FailureRecord,
    FailureSeverity,
    RecoveryAction,
    ValidationResult,
    ValidationStatus,
)


class _StubPlanningEngine:
    def plan(self, request: ProjectRequest) -> PlanningResult:
        dag = DAG(
            graph_id=f"dag-{request.project_id}",
            project_id=request.project_id,
            nodes=[
                Task(id="t1", title="Task 1", objective=request.user_objective),
            ],
        )
        return PlanningResult(
            request_id=request.request_id,
            project_id=request.project_id,
            repository_context=RepositoryContext(root_path=""),
            requirements=RequirementAnalysis(),
            task_contracts=[TaskContract(task_id="t1", objective=request.user_objective)],
            dag=dag,
            dag_validation=dag.validate_structure(),
            quality_result=PlanningQualityResult(
                is_valid=True,
                parallelizable_groups=[["t1"]],
            ),
            provider="mock",
            model="m1",
        )


class _FakeRuntime:
    def __init__(self, spec: Any) -> None:
        self.spec = spec

    async def run_llm(self, prompt: str) -> AgentResult:
        return AgentResult(
            agent_id=self.spec.id,
            task_id=self.spec.task_id,
            status=AgentResultStatus.SUCCEEDED,
            content="done",
            provider="mock",
            model="m1",
        )


class _FakeFactory:
    def create(self, spec: Any, workspace_id: str | None = None) -> _FakeRuntime:
        return _FakeRuntime(spec)


def _make_client(storage: SQLiteStorage) -> TestClient:
    models = ModelRegistry()
    models.register(
        ModelProfile(
            model_id="org/mock-model",
            provider="nvidia",
            display_name="Mock Model",
            category=ModelCategory.CODING_LLM,
            availability_status=AvailabilityStatus.UNVERIFIED,
        )
    )
    orch = OrchestrationEngine(_FakeFactory(), persistence=storage)
    exec_mgr = ExecutionManager(orch)
    app = create_app(
        storage=storage,
        model_registry=models,
        planning_engine=_StubPlanningEngine(),
        execution_manager=exec_mgr,
    )
    return TestClient(app)


def test_health_ready_and_request_id() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    with _make_client(storage) as client:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"
        assert "X-Request-ID" in h.headers

        r = client.get("/api/v1/health/ready")
        assert r.status_code == 200
        assert r.json()["checks"]["database"] == "ok"
    storage.close()


def test_projects_crud_and_delete_guard() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    with _make_client(storage) as client:
        c = client.post(
            "/api/v1/projects",
            json={"project_id": "proj-1", "name": "Demo", "description": "Test project"},
        )
        assert c.status_code == 201
        assert c.json()["project_id"] == "proj-1"

        dup = client.post("/api/v1/projects", json={"project_id": "proj-1", "name": "Dup"})
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "conflict"

        lst = client.get("/api/v1/projects?limit=10&offset=0")
        assert lst.status_code == 200
        assert lst.json()["total"] == 1

        got = client.get("/api/v1/projects/proj-1")
        assert got.status_code == 200

        missing = client.get("/api/v1/projects/does-not-exist")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"

        d = client.delete("/api/v1/projects/proj-1")
        assert d.status_code == 204
    storage.close()


def test_planning_execution_idempotency_and_queries() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    with _make_client(storage) as client:
        client.post("/api/v1/projects", json={"project_id": "p1", "name": "P1"})

        # Create plan (must not auto-execute)
        p = client.post(
            "/api/v1/projects/p1/plans",
            json={"user_objective": "Build demo CLI"},
        )
        assert p.status_code == 201
        plan_id = p.json()["plan_id"]
        assert client.get("/api/v1/executions").json() == []

        # List & get plan
        assert len(client.get("/api/v1/projects/p1/plans").json()) == 1
        assert client.get(f"/api/v1/plans/{plan_id}").status_code == 200

        # Start execution with idempotency key
        e1 = client.post(
            "/api/v1/projects/p1/executions",
            json={"plan_id": plan_id, "idempotency_key": "idem-1"},
        )
        assert e1.status_code == 202
        exec_id = e1.json()["execution_id"]

        e2 = client.post(
            "/api/v1/projects/p1/executions",
            json={"plan_id": plan_id, "idempotency_key": "idem-1"},
        )
        assert e2.status_code == 202
        assert e2.json()["execution_id"] == exec_id

        # Project delete blocked when historical execution exists
        del_blocked = client.delete("/api/v1/projects/p1")
        assert del_blocked.status_code == 409

        # Execution, tasks, models queries
        assert client.get(f"/api/v1/executions/{exec_id}").status_code == 200
        assert isinstance(client.get(f"/api/v1/executions/{exec_id}/tasks").json(), list)
        models = client.get("/api/v1/models").json()
        assert len(models) == 1
        assert models[0]["availability_status"] == "UNVERIFIED"
        assert client.get("/api/v1/models/org/mock-model").status_code == 200
        assert client.get("/api/v1/models/routing/decisions").status_code == 200
    storage.close()


def test_validation_recovery_revision_and_approval_endpoints() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    with _make_client(storage) as client:
        client.post("/api/v1/projects", json={"project_id": "p2", "name": "P2"})
        now = datetime.now(timezone.utc).isoformat()
        storage.save_execution(
            {
                "execution_id": "exec-q",
                "project_id": "p2",
                "plan_id": None,
                "dag_id": "dag-q",
                "dag_version": 1,
                "status": "FAILED",
                "latest_checkpoint_id": None,
                "created_at": now,
                "updated_at": now,
            }
        )
        storage.save_validation_result(
            ValidationResult(
                validation_id="val-1",
                task_id="t-q",
                execution_id="exec-q",
                project_id="p2",
                status=ValidationStatus.FAILED,
            )
        )
        storage.save_failure_record(
            FailureRecord(
                failure_id="fail-1",
                task_id="t-q",
                execution_id="exec-q",
                category=FailureCategory.TEST_FAILURE,
                severity=FailureSeverity.HIGH,
                retryable=True,
                root_cause_hypothesis="Test failed",
                recommended_action=RecoveryAction.REPAIR_TASK,
            )
        )
        dag = DAG(graph_id="dag-q", project_id="p2", nodes=[Task(id="t-q", title="T", objective="O")])
        storage.save_dag_revision(
            DAGRevision(
                project_id="p2",
                execution_id="exec-q",
                revision_id="rev-1",
                revision_number=1,
                reason="Initial",
                dag=dag,
                dag_checksum="abc",
                validation_status=ValidationStatus.PASSED,
            )
        )
        storage.save_approval(
            {
                "approval_id": "appr-1",
                "execution_id": "exec-q",
                "task_id": "t-q",
                "operation": "git.reset",
                "status": "PENDING",
                "reason": "",
                "decided_by": None,
                "created_at": now,
                "decided_at": None,
            }
        )

        assert len(client.get("/api/v1/executions/exec-q/validations").json()) == 1
        assert client.get("/api/v1/validations/val-1").status_code == 200
        assert len(client.get("/api/v1/tasks/t-q/validations").json()) == 1
        assert len(client.get("/api/v1/executions/exec-q/recoveries").json()["failures"]) == 1
        assert len(client.get("/api/v1/executions/exec-q/dag-revisions").json()) == 1
        assert client.get("/api/v1/dag-revisions/rev-1").status_code == 200

        assert len(client.get("/api/v1/approvals?status=PENDING").json()) == 1
        appr = client.post(
            "/api/v1/approvals/appr-1/approve",
            json={"decided_by": "operator-1", "reason": "Verified safe"},
        )
        assert appr.status_code == 200
        assert appr.json()["status"] == "APPROVED"

        # Double decision rejected
        dup_appr = client.post(
            "/api/v1/approvals/appr-1/reject",
            json={"decided_by": "operator-1", "reason": "Too late"},
        )
        assert dup_appr.status_code == 409

        # OpenAPI schema generated
        openapi = client.get("/openapi.json")
        assert openapi.status_code == 200
        assert "/api/v1/projects" in openapi.json()["paths"]
    storage.close()
