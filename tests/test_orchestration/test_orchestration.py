"""Offline async tests for OrchestrationEngine, concurrency, checkpoints, and resume."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.agents.factory import AgentFactory
from app.agents.results import AgentResult, AgentResultStatus
from app.core.exceptions import PersistenceError, ValidationError
from app.llm.base import LLMRequest, LLMResponse
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.models.router import ModelRouter
from app.orchestration.checkpoints import CheckpointManager, compute_dag_checksum
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.policies import (
    DAGFailurePolicy,
    OrchestrationPolicy,
    TaskRetryPolicy,
)
from app.orchestration.schemas import (
    ExecutionCheckpoint,
    OrchestrationStatus,
)
from app.orchestration.state_machine import TaskExecutionStatus
from app.schemas.dag import DAG, DAGValidationResult
from app.schemas.model import (
    AvailabilityStatus,
    CapabilityLevel,
    ModelCategory,
    ModelProfile,
)
from app.schemas.planning import (
    PlanningQualityResult,
    PlanningResult,
    RepositoryContext,
    RequirementAnalysis,
    TaskContract,
)
from app.schemas.task import Task
from app.storage.sqlite import SQLiteStorage


def _make_plan(
    nodes: list[Task],
    *,
    graph_id: str = "dag-test",
    graph_version: int = 1,
    project_id: str = "proj-1",
) -> PlanningResult:
    dag = DAG(
        graph_id=graph_id,
        graph_version=graph_version,
        project_id=project_id,
        nodes=nodes,
    )
    contracts = [
        TaskContract(
            task_id=n.id,
            objective=n.objective,
            dependencies=list(n.dependencies),
            acceptance_criteria=list(n.acceptance_criteria) or ["AC met"],
        )
        for n in nodes
    ]
    return PlanningResult(
        request_id="req-1",
        project_id=project_id,
        repository_context=RepositoryContext(root_path=""),
        requirements=RequirementAnalysis(),
        task_contracts=contracts,
        dag=dag,
        dag_validation=dag.validate_structure(),
        quality_result=PlanningQualityResult(is_valid=True),
    )


class _FakeRuntime:
    def __init__(self, spec: Any, handler: Any) -> None:
        self.spec = spec
        self._handler = handler

    async def run_llm(self, prompt: str, *, output_schema: dict[str, Any] | None = None) -> AgentResult:
        return await self._handler(self.spec, prompt)


class _FakeFactory:
    def __init__(self, handler: Any, *, fail_on: set[str] | None = None) -> None:
        self._handler = handler
        self._fail_on = fail_on or set()
        self.created_specs: list[Any] = []

    def create(self, spec: Any) -> _FakeRuntime:
        if spec.task_id in self._fail_on:
            raise ValidationError(f"Agent creation failed for {spec.task_id}")
        self.created_specs.append(spec)
        return _FakeRuntime(spec, self._handler)


def _ok_result(spec: Any, content: str = "done") -> AgentResult:
    return AgentResult(
        agent_id=spec.id,
        task_id=spec.task_id,
        status=AgentResultStatus.SUCCEEDED,
        content=content,
        provider="mock",
        model="m1",
    )


def test_full_dag_execution_with_real_factory_and_router() -> None:
    class _MockProvider:
        @property
        def provider_id(self) -> str:
            return "mock"

        def is_configured(self) -> bool:
            return True

        def generate(self, request: LLMRequest) -> LLMResponse:
            return LLMResponse(content="ok", provider="mock", model=request.model or "m1")

        def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
            return self.generate(request)

        def get_metadata(self) -> dict[str, Any]:
            return {}

    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        providers = ProviderRegistry()
        providers.register(_MockProvider())
        models = ModelRegistry()
        models.register(
            ModelProfile(
                model_id="m1",
                provider="mock",
                display_name="Mock 1",
                category=ModelCategory.CODING_LLM,
                coding_capability=CapabilityLevel.HIGH,
                availability_status=AvailabilityStatus.AVAILABLE,
            )
        )
        router = ModelRouter(models)
        factory = AgentFactory(
            provider_registry=providers,
            model_registry=models,
            model_router=router,
            persistence=storage,
        )
        engine = OrchestrationEngine(factory, persistence=storage)
        plan = _make_plan(
            [
                Task(id="a", title="A", objective="Do A"),
                Task(id="b", title="B", objective="Do B", dependencies=["a"]),
            ]
        )

        result = asyncio.run(engine.execute(plan))
        assert result.status == OrchestrationStatus.SUCCEEDED
        assert result.succeeded_task_ids == ["a", "b"]
        assert result.task_records["a"].provider == "mock"
        assert result.task_records["b"].model == "m1"
        assert len(storage.list_execution_checkpoints(result.execution_id)) >= 3
        assert len(storage.list_routing_decisions()) == 2

        snapshot = asyncio.run(engine.get_execution_status(result.execution_id))
        assert snapshot.status == OrchestrationStatus.SUCCEEDED
    finally:
        storage.close()


def test_deterministic_parallel_overlap_and_prereq_order() -> None:
    async def _run() -> None:
        b_entered = asyncio.Event()
        c_entered = asyncio.Event()
        events_order: list[str] = []

        async def handler(spec: Any, prompt: str) -> AgentResult:
            tid = spec.task_id
            events_order.append(f"start:{tid}")
            if tid == "b":
                b_entered.set()
                await asyncio.wait_for(c_entered.wait(), timeout=2.0)
            elif tid == "c":
                c_entered.set()
                await asyncio.wait_for(b_entered.wait(), timeout=2.0)
            events_order.append(f"end:{tid}")
            return _ok_result(spec)

        plan = _make_plan(
            [
                Task(id="a", title="A", objective="A"),
                Task(id="b", title="B", objective="B", dependencies=["a"]),
                Task(id="c", title="C", objective="C", dependencies=["a"]),
                Task(id="d", title="D", objective="D", dependencies=["b", "c"]),
            ]
        )
        engine = OrchestrationEngine(
            _FakeFactory(handler),
            policy=OrchestrationPolicy(max_concurrent_tasks=2),
        )
        result = await engine.execute(plan)
        assert result.status == OrchestrationStatus.SUCCEEDED
        # a must finish before b/c start, and d must start after both b and c end
        assert events_order.index("end:a") < events_order.index("start:b")
        assert events_order.index("end:a") < events_order.index("start:c")
        assert events_order.index("end:b") < events_order.index("start:d")
        assert events_order.index("end:c") < events_order.index("start:d")

    asyncio.run(_run())


def test_max_concurrency_limit_enforced() -> None:
    async def _run() -> None:
        active = 0
        peak = 0

        async def handler(spec: Any, prompt: str) -> AgentResult:
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.02)
            active -= 1
            return _ok_result(spec)

        plan = _make_plan(
            [Task(id=f"t{i}", title=f"T{i}", objective=f"O{i}") for i in range(5)]
        )
        engine = OrchestrationEngine(
            _FakeFactory(handler),
            policy=OrchestrationPolicy(max_concurrent_tasks=2),
        )
        result = await engine.execute(plan)
        assert result.status == OrchestrationStatus.SUCCEEDED
        assert peak <= 2

    asyncio.run(_run())


def test_partial_failure_continue_independent_and_blocking() -> None:
    async def _run() -> None:
        async def handler(spec: Any, prompt: str) -> AgentResult:
            if spec.task_id == "b":
                return AgentResult(
                    agent_id=spec.id,
                    task_id="b",
                    status=AgentResultStatus.PROVIDER_FAILURE,
                    error_category="provider_auth_error",
                    error_message="bad key",
                )
            return _ok_result(spec)

        plan = _make_plan(
            [
                Task(id="b", title="B", objective="Fails"),
                Task(id="b_child", title="BC", objective="Depends on B", dependencies=["b"]),
                Task(id="indep", title="Indep", objective="Unrelated branch"),
            ]
        )
        engine = OrchestrationEngine(
            _FakeFactory(handler),
            policy=OrchestrationPolicy(
                failure_policy=DAGFailurePolicy.CONTINUE_INDEPENDENT,
                retry_policy=TaskRetryPolicy(max_retries=1),
            ),
        )
        result = await engine.execute(plan)
        assert result.status == OrchestrationStatus.PARTIAL_FAILURE
        assert result.failed_task_ids == ["b"]
        assert result.blocked_task_ids == ["b_child"]
        assert result.succeeded_task_ids == ["indep"]

    asyncio.run(_run())


def test_fail_fast_policy_and_agent_creation_failure() -> None:
    async def _run() -> None:
        async def handler(spec: Any, prompt: str) -> AgentResult:
            return _ok_result(spec)

        plan = _make_plan(
            [
                Task(id="a", title="A", objective="Fail creation"),
                Task(id="b", title="B", objective="Dependent", dependencies=["a"]),
            ]
        )
        engine = OrchestrationEngine(
            _FakeFactory(handler, fail_on={"a"}),
            policy=OrchestrationPolicy(failure_policy=DAGFailurePolicy.FAIL_FAST),
        )
        result = await engine.execute(plan)
        assert result.status == OrchestrationStatus.FAILED
        assert "a" in result.failed_task_ids

    asyncio.run(_run())


def test_bounded_retry_succeeds_on_second_attempt() -> None:
    async def _run() -> None:
        attempts: dict[str, int] = {}

        async def handler(spec: Any, prompt: str) -> AgentResult:
            attempts[spec.task_id] = attempts.get(spec.task_id, 0) + 1
            if attempts[spec.task_id] == 1:
                return AgentResult(
                    agent_id=spec.id,
                    task_id=spec.task_id,
                    status=AgentResultStatus.TIMEOUT,
                    error_category="provider_timeout",
                    error_message="timeout",
                )
            return _ok_result(spec)

        plan = _make_plan([Task(id="t1", title="T1", objective="Retry me")])
        engine = OrchestrationEngine(
            _FakeFactory(handler),
            policy=OrchestrationPolicy(retry_policy=TaskRetryPolicy(max_retries=2)),
        )
        result = await engine.execute(plan)
        assert result.status == OrchestrationStatus.SUCCEEDED
        assert result.task_records["t1"].attempt_number == 2
        assert result.task_records["t1"].retry_count == 1

    asyncio.run(_run())


def test_cancellation_stops_execution() -> None:
    async def _run() -> None:
        started = asyncio.Event()
        never = asyncio.Event()

        async def handler(spec: Any, prompt: str) -> AgentResult:
            started.set()
            await never.wait()
            return _ok_result(spec)

        plan = _make_plan(
            [
                Task(id="a", title="A", objective="Hangs"),
                Task(id="b", title="B", objective="Pending", dependencies=["a"]),
            ]
        )
        engine = OrchestrationEngine(_FakeFactory(handler))
        exec_task = asyncio.create_task(engine.execute(plan, execution_id="exec-cancel"))
        await asyncio.wait_for(started.wait(), timeout=2.0)
        cancel_res = await engine.cancel_execution("exec-cancel")
        assert cancel_res.cancelled is True
        result = await exec_task
        assert result.status == OrchestrationStatus.CANCELLED
        assert set(result.cancelled_task_ids) == {"a", "b"}

    asyncio.run(_run())


def test_checkpoint_resume_skips_succeeded_and_validates_dag_version() -> None:
    async def _run() -> None:
        storage = SQLiteStorage("sqlite:///:memory:")
        storage.initialize()
        try:
            executed_tasks: list[str] = []

            async def handler(spec: Any, prompt: str) -> AgentResult:
                executed_tasks.append(spec.task_id)
                return _ok_result(spec)

            plan = _make_plan(
                [
                    Task(id="a", title="A", objective="Already done"),
                    Task(id="b", title="B", objective="Still pending", dependencies=["a"]),
                ],
                graph_id="dag-res",
                graph_version=1,
            )

            # Seed checkpoint indicating 'a' already SUCCEEDED
            ckpt = ExecutionCheckpoint(
                checkpoint_id="ckpt-seed",
                execution_id="exec-res",
                project_id="proj-1",
                dag_id="dag-res",
                dag_version=1,
                dag_checksum=compute_dag_checksum(plan.dag),
                status=OrchestrationStatus.RUNNING,
                task_states={
                    "a": TaskExecutionStatus.SUCCEEDED,
                    "b": TaskExecutionStatus.PENDING,
                },
                completed_task_ids=["a"],
            )
            storage.save_execution_checkpoint(ckpt)

            engine = OrchestrationEngine(_FakeFactory(handler), persistence=storage)
            result = await engine.resume_execution("exec-res", planning_result=plan)
            assert result.status == OrchestrationStatus.SUCCEEDED
            assert result.resumed_from_checkpoint == "ckpt-seed"
            # 'a' MUST NOT be re-executed
            assert executed_tasks == ["b"]

            # DAG version mismatch rejected
            mismatched_plan = _make_plan(
                [
                    Task(id="a", title="A", objective="A"),
                    Task(id="b", title="B", objective="B", dependencies=["a"]),
                ],
                graph_id="dag-res",
                graph_version=2,
            )
            with pytest.raises(ValidationError, match="version mismatch"):
                await engine.resume_execution("exec-res", planning_result=mismatched_plan)

            # Corrupted checkpoint rejected
            class _CorruptRepo:
                def get_latest_execution_checkpoint(self, execution_id: str) -> dict[str, Any]:
                    return {"broken": True}

            with pytest.raises(PersistenceError, match="Corrupted checkpoint"):
                CheckpointManager(_CorruptRepo()).load_latest("exec-x")
        finally:
            storage.close()

    asyncio.run(_run())
