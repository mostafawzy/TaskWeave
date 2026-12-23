"""Integration tests: AgentRuntime + UnifiedExecutionRuntime + OrchestrationEngine + SQLite."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from app.agents.factory import AgentFactory
from app.agents.permissions import AgentCapability
from app.agents.results import AgentResult, AgentResultStatus
from app.execution.policy import ExecutionPolicy
from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager
from app.llm.base import LLMRequest, LLMResponse
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import OrchestrationStatus
from app.schemas.agent import AgentModelConfig, AgentSpec
from app.schemas.dag import DAG
from app.schemas.model import AvailabilityStatus, ModelCategory, ModelProfile
from app.schemas.planning import (
    PlanningQualityResult,
    PlanningResult,
    RepositoryContext,
    RequirementAnalysis,
    TaskContract,
)
from app.schemas.task import Task
from app.storage.sqlite import SQLiteStorage


class _MockProvider:
    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(content="ok", provider="mock", model="m1")

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return self.generate(request)

    def get_metadata(self) -> dict[str, Any]:
        return {}


def test_agent_runtime_executes_through_unified_runtime_with_permissions(tmp_path: Path) -> None:
    async def _run() -> None:
        storage = SQLiteStorage("sqlite:///:memory:")
        storage.initialize()
        try:
            wm = WorkspaceManager(tmp_path / "sandboxes", persistence=storage)
            ws = wm.create_workspace(project_id="p1", workspace_id="ws-int")
            exec_rt = UnifiedExecutionRuntime(
                wm,
                policy=ExecutionPolicy(allow_filesystem_read=True, allow_filesystem_write=True),
                persistence=storage,
            )

            providers = ProviderRegistry()
            providers.register(_MockProvider())
            models = ModelRegistry()
            models.register(
                ModelProfile(
                    model_id="m1",
                    provider="mock",
                    display_name="M1",
                    category=ModelCategory.CODING_LLM,
                    availability_status=AvailabilityStatus.AVAILABLE,
                )
            )
            factory = AgentFactory(
                providers,
                models,
                default_provider="mock",
                default_model="m1",
                execution_runtime=exec_rt,
                persistence=storage,
            )
            spec = AgentSpec(
                id="agent-fs",
                role="Dynamic Specialist",
                objective="Create a file",
                project_id="p1",
                task_id="t1",
                tool_permissions=[
                    AgentCapability.ARTIFACT_READ.value,
                    AgentCapability.FILESYSTEM_WRITE.value,
                ],
                model_config_spec=AgentModelConfig(provider="mock", model_id="m1"),
            )
            runtime = factory.create(spec, workspace_id=ws.workspace_id)

            ok = await runtime.execute_operation(
                ExecutionRequest(
                    request_id="op-1",
                    domain=ExecutionDomain.FILESYSTEM,
                    operation="create_file",
                    payload={"path": "out.txt", "content": "hello"},
                    workspace_id=ws.workspace_id,
                    project_id="p1",
                    execution_id="exec-1",
                    task_id="t1",
                    agent_id="agent-fs",
                )
            )
            assert ok.status == ExecutionOutcomeStatus.SUCCEEDED
            assert len(storage.list_execution_operations("exec-1")) == 1
            assert len(storage.list_execution_audit_events("exec-1")) == 1

            # Denied when agent lacks shell_execution permission
            denied = await runtime.execute_operation(
                ExecutionRequest(
                    request_id="op-2",
                    domain=ExecutionDomain.SHELL,
                    operation="run",
                    payload={"args": ["Write-Output", "hi"]},
                    workspace_id=ws.workspace_id,
                    project_id="p1",
                    execution_id="exec-1",
                )
            )
            assert denied.status == ExecutionOutcomeStatus.DENIED
        finally:
            storage.close()

    asyncio.run(_run())


def test_orchestration_engine_creates_and_cleans_task_workspaces(tmp_path: Path) -> None:
    async def _run() -> None:
        wm = WorkspaceManager(tmp_path / "sandboxes")
        created_ws: list[str] = []

        class _FakeRuntime:
            def __init__(self, spec: Any) -> None:
                self.spec = spec

            async def run_llm(self, prompt: str) -> AgentResult:
                return AgentResult(
                    agent_id=self.spec.id,
                    task_id=self.spec.task_id,
                    status=AgentResultStatus.SUCCEEDED,
                    content="ok",
                )

        class _FakeFactory:
            def create(self, spec: Any, workspace_id: str | None = None) -> _FakeRuntime:
                if workspace_id:
                    created_ws.append(workspace_id)
                return _FakeRuntime(spec)

        dag = DAG(
            graph_id="g-ws",
            project_id="p1",
            nodes=[
                Task(id="a", title="A", objective="A"),
                Task(id="b", title="B", objective="B"),
            ],
        )
        plan = PlanningResult(
            request_id="r1",
            project_id="p1",
            repository_context=RepositoryContext(root_path=""),
            requirements=RequirementAnalysis(),
            task_contracts=[
                TaskContract(task_id="a", objective="A"),
                TaskContract(task_id="b", objective="B"),
            ],
            dag=dag,
            dag_validation=dag.validate_structure(),
            quality_result=PlanningQualityResult(is_valid=True),
        )
        engine = OrchestrationEngine(_FakeFactory(), workspace_manager=wm)
        result = await engine.execute(plan)
        assert result.status == OrchestrationStatus.SUCCEEDED
        assert len(created_ws) == 2
        # Both temp workspaces cleaned up
        for wid in created_ws:
            rec = wm.get(wid)
            assert rec is not None and rec.active is False

    asyncio.run(_run())
