"""Application service layer coordinating existing Orqestra core subsystems.

Keeps FastAPI route handlers thin and free of domain/orchestration logic.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.exceptions import (
    AgentBaseError,
    ConfigurationError,
    PersistenceError,
    ValidationError,
)
from app.core.logging import get_logger, redact_secrets
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.orchestration.engine import OrchestrationEngine
from app.orchestration.schemas import OrchestrationStatus
from app.planning.engine import PlanningEngine
from app.schemas.planning import PlanningResult, ProjectRequest
from app.storage.interfaces import ProjectRecord
from app.storage.sqlite import SQLiteStorage

logger = get_logger("services.application")


class NotFoundError(AgentBaseError):
    category = "not_found"


class ConflictError(AgentBaseError):
    category = "conflict"


class ExecutionManager:
    """Single-process asyncio background worker manager for OrchestrationEngine.

    NOTE: Background tasks do NOT survive an arbitrary OS process crash;
    durable recovery relies on persisted checkpoints and explicit `/resume`.
    """

    def __init__(self, orchestration_engine: OrchestrationEngine) -> None:
        self._engine = orchestration_engine
        self._tasks: dict[str, asyncio.Task[Any]] = {}

    @property
    def engine(self) -> OrchestrationEngine:
        return self._engine

    def is_running(self, execution_id: str) -> bool:
        task = self._tasks.get(execution_id)
        return task is not None and not task.done()

    def start(
        self,
        *,
        execution_id: str,
        project_id: str,
        planning_result: PlanningResult,
    ) -> None:
        if self.is_running(execution_id):
            raise ConflictError(f"Execution '{execution_id}' is already running.")

        async def _runner() -> None:
            try:
                await self._engine.execute(
                    planning_result,
                    project_id=project_id,
                    execution_id=execution_id,
                )
            except Exception as exc:
                logger.error(
                    "Background execution '%s' failed: %s",
                    execution_id,
                    redact_secrets(str(exc)),
                    extra={"event": "execution_worker_failed", "execution_id": execution_id},
                )
            finally:
                self._tasks.pop(execution_id, None)

        self._tasks[execution_id] = asyncio.create_task(_runner(), name=f"exec-{execution_id}")

    async def cancel(self, execution_id: str) -> dict[str, Any]:
        res = await self._engine.cancel_execution(execution_id)
        return res.model_dump()

    def resume(
        self,
        *,
        execution_id: str,
        planning_result: PlanningResult | None = None,
    ) -> None:
        if self.is_running(execution_id):
            raise ConflictError(f"Execution '{execution_id}' is already running.")

        async def _runner() -> None:
            try:
                await self._engine.resume_execution(
                    execution_id,
                    planning_result=planning_result,
                )
            except Exception as exc:
                logger.error(
                    "Background resume '%s' failed: %s",
                    execution_id,
                    redact_secrets(str(exc)),
                    extra={"event": "execution_resume_failed", "execution_id": execution_id},
                )
            finally:
                self._tasks.pop(execution_id, None)

        self._tasks[execution_id] = asyncio.create_task(_runner(), name=f"resume-{execution_id}")

    async def shutdown(self) -> None:
        """Gracefully cancel and await all active background execution tasks."""
        active = list(self._tasks.values())
        for task in active:
            if not task.done():
                task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        self._tasks.clear()


class ProjectService:
    """Manages project CRUD with explicit deletion guards."""

    def __init__(self, storage: SQLiteStorage) -> None:
        self._storage = storage

    def create_project(
        self,
        *,
        name: str,
        description: str = "",
        project_id: str | None = None,
        repository_path: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ProjectRecord:
        pid = project_id or f"proj-{uuid.uuid4().hex[:10]}"
        if self._storage.get_project(pid) is not None:
            raise ConflictError(f"Project '{pid}' already exists.")
        meta = dict(metadata or {})
        if repository_path is not None:
            meta["repository_path"] = repository_path
        record = ProjectRecord(
            project_id=pid,
            name=name.strip(),
            description=description.strip(),
            metadata=meta,
        )
        self._storage.save_project(record)
        return record

    def list_projects(self, limit: int = 50, offset: int = 0) -> tuple[list[ProjectRecord], int]:
        all_items = self._storage.list_projects()
        return all_items[offset : offset + limit], len(all_items)

    def get_project(self, project_id: str) -> ProjectRecord:
        rec = self._storage.get_project(project_id)
        if rec is None:
            raise NotFoundError(f"Project '{project_id}' not found.")
        return rec

    def delete_project(self, project_id: str) -> None:
        self.get_project(project_id)
        executions = self._storage.list_executions(project_id=project_id, limit=100, offset=0)
        if any(e.get("status") in {"CREATED", "RUNNING"} for e in executions):
            raise ConflictError(
                f"Cannot delete project '{project_id}' while active executions exist."
            )
        if executions:
            raise ConflictError(
                f"Cannot delete project '{project_id}' with historical executions; archive instead."
            )
        self._storage.delete_project(project_id)


class PlanningApplicationService:
    """Runs PlanningEngine and persists versioned plans without executing DAGs."""

    def __init__(
        self,
        storage: SQLiteStorage,
        planning_engine: PlanningEngine | None = None,
    ) -> None:
        self._storage = storage
        self._engine = planning_engine

    def create_plan(
        self,
        project_id: str,
        *,
        user_objective: str,
        project_description: str = "",
        repository_path: str | None = None,
        technical_constraints: list[str] | None = None,
        functional_requirements: list[str] | None = None,
        non_functional_requirements: list[str] | None = None,
        preferred_technologies: list[str] | None = None,
        acceptance_criteria: list[str] | None = None,
    ) -> dict[str, Any]:
        project = self._storage.get_project(project_id)
        if project is None:
            raise NotFoundError(f"Project '{project_id}' not found.")
        if self._engine is None:
            raise ConfigurationError("PlanningEngine is not configured on this server.")

        request_id = f"req-{uuid.uuid4().hex[:10]}"
        plan_id = f"plan-{uuid.uuid4().hex[:10]}"
        repo_path = repository_path or project.metadata.get("repository_path")
        proj_req = ProjectRequest(
            project_id=project_id,
            request_id=request_id,
            user_objective=user_objective,
            project_description=project_description,
            target_repository_path=repo_path,
            technical_constraints=list(technical_constraints or []),
            functional_requirements=list(functional_requirements or []),
            non_functional_requirements=list(non_functional_requirements or []),
            preferred_technologies=list(preferred_technologies or []),
            acceptance_criteria=list(acceptance_criteria or []),
        )
        result = self._engine.plan(proj_req)
        payload = {
            "plan_id": plan_id,
            "project_id": project_id,
            "request_id": request_id,
            "user_objective": user_objective,
            "planning_result": result.model_dump(mode="json"),
            "created_at": result.created_at.isoformat(),
        }
        self._storage.save_plan(plan_id, project_id, payload, payload["created_at"])
        return payload

    def list_plans(self, project_id: str) -> list[dict[str, Any]]:
        if self._storage.get_project(project_id) is None:
            raise NotFoundError(f"Project '{project_id}' not found.")
        return self._storage.list_plans(project_id)

    def get_plan(self, plan_id: str) -> dict[str, Any]:
        raw = self._storage.get_plan(plan_id)
        if raw is None:
            raise NotFoundError(f"Plan '{plan_id}' not found.")
        return raw


class ExecutionApplicationService:
    """Starts, inspects, cancels, and resumes DAG executions via ExecutionManager."""

    def __init__(
        self,
        storage: SQLiteStorage,
        execution_manager: ExecutionManager | None = None,
    ) -> None:
        self._storage = storage
        self._manager = execution_manager

    def start_execution(
        self,
        project_id: str,
        *,
        plan_id: str,
        execution_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if self._storage.get_project(project_id) is None:
            raise NotFoundError(f"Project '{project_id}' not found.")
        if self._manager is None:
            raise ConfigurationError("ExecutionManager is not configured on this server.")

        if idempotency_key:
            existing_id = self._storage.get_idempotency_execution(idempotency_key)
            if existing_id is not None:
                existing = self._storage.get_execution(existing_id)
                if existing is not None:
                    return existing

        plan_row = self._storage.get_plan(plan_id)
        if plan_row is None:
            raise NotFoundError(f"Plan '{plan_id}' not found.")
        if plan_row["project_id"] != project_id:
            raise ValidationError(
                f"Plan '{plan_id}' does not belong to project '{project_id}'."
            )

        planning_result = PlanningResult.model_validate(plan_row["planning_result"])
        exec_id = execution_id or f"exec-{uuid.uuid4().hex[:12]}"
        if self._storage.get_execution(exec_id) is not None:
            raise ConflictError(f"Execution '{exec_id}' already exists.")

        now = datetime.now(timezone.utc).isoformat()
        initial_record = {
            "execution_id": exec_id,
            "project_id": project_id,
            "plan_id": plan_id,
            "dag_id": planning_result.dag.graph_id,
            "dag_version": planning_result.dag.graph_version,
            "status": OrchestrationStatus.CREATED.value,
            "latest_checkpoint_id": None,
            "created_at": now,
            "updated_at": now,
        }
        self._storage.save_execution(initial_record)
        if idempotency_key:
            self._storage.save_idempotency_execution(idempotency_key, project_id, exec_id, now)

        self._manager.start(
            execution_id=exec_id,
            project_id=project_id,
            planning_result=planning_result,
        )
        return initial_record

    def list_executions(
        self,
        *,
        project_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return self._storage.list_executions(project_id=project_id, limit=limit, offset=offset)

    def get_execution(self, execution_id: str) -> dict[str, Any]:
        rec = self._storage.get_execution(execution_id)
        if rec is None:
            raise NotFoundError(f"Execution '{execution_id}' not found.")
        return rec

    async def cancel_execution(self, execution_id: str) -> dict[str, Any]:
        rec = self.get_execution(execution_id)
        if self._manager is None:
            raise ConfigurationError("ExecutionManager is not configured.")
        try:
            return await self._manager.cancel(execution_id)
        except ValidationError as exc:
            raise ConflictError(str(exc)) from exc

    def resume_execution(self, execution_id: str) -> dict[str, Any]:
        rec = self.get_execution(execution_id)
        if self._manager is None:
            raise ConfigurationError("ExecutionManager is not configured.")
        plan_id = rec.get("plan_id")
        plan_result: PlanningResult | None = None
        if plan_id:
            plan_row = self._storage.get_plan(plan_id)
            if plan_row is not None:
                plan_result = PlanningResult.model_validate(plan_row["planning_result"])
        self._manager.resume(execution_id=execution_id, planning_result=plan_result)
        return rec


class QueryService:
    """Read-only query helpers for tasks, agents, models, validations, recovery, and approvals."""

    def __init__(
        self,
        storage: SQLiteStorage,
        model_registry: ModelRegistry | None = None,
    ) -> None:
        self._storage = storage
        self._models = model_registry or ModelRegistry()

    # Tasks
    def list_tasks(self, execution_id: str) -> list[dict[str, Any]]:
        if self._storage.get_execution(execution_id) is None:
            raise NotFoundError(f"Execution '{execution_id}' not found.")
        return self._storage.list_task_executions(execution_id)

    def get_task(self, task_id: str) -> dict[str, Any]:
        rec = self._storage.find_task_execution(task_id)
        if rec is None:
            raise NotFoundError(f"Task '{task_id}' not found.")
        return rec

    # Agents (safe metadata only — never returns secrets)
    def list_agents_for_execution(self, execution_id: str) -> list[dict[str, Any]]:
        tasks = self.list_tasks(execution_id)
        agents: list[dict[str, Any]] = []
        for t in tasks:
            aid = t.get("agent_id")
            if aid:
                agents.append(
                    {
                        "agent_id": aid,
                        "task_id": t.get("task_id"),
                        "state": self._storage.get_agent_state(aid),
                        "provider": t.get("provider"),
                        "model": t.get("model"),
                        "attempt_number": t.get("attempt_number"),
                    }
                )
        return agents

    def get_agent(self, agent_id: str) -> dict[str, Any]:
        state = self._storage.get_agent_state(agent_id)
        if state is None:
            raise NotFoundError(f"Agent '{agent_id}' not found.")
        return {
            "agent_id": agent_id,
            "state": state,
            "lifecycle_events": self._storage.list_lifecycle_events(agent_id),
            "results": self._storage.list_agent_results(agent_id),
        }

    # Models
    def list_models(self) -> list[dict[str, Any]]:
        return [m.model_dump(mode="json") for m in self._models.list_models()]

    def get_model(self, model_id: str) -> dict[str, Any]:
        for m in self._models.list_models():
            if m.model_id == model_id or m.resolved_internal_id == model_id:
                return m.model_dump(mode="json")
        raise NotFoundError(f"Model '{model_id}' not found.")

    def list_routing_decisions(self, agent_id: str | None = None) -> list[dict[str, Any]]:
        return self._storage.list_routing_decisions(agent_id=agent_id)

    # Validation
    def list_validations(self, execution_id: str) -> list[dict[str, Any]]:
        if self._storage.get_execution(execution_id) is None:
            raise NotFoundError(f"Execution '{execution_id}' not found.")
        return self._storage.list_validation_results(execution_id)

    def get_validation(self, validation_id: str) -> dict[str, Any]:
        rec = self._storage.get_validation_result(validation_id)
        if rec is None:
            raise NotFoundError(f"Validation '{validation_id}' not found.")
        return rec

    def list_task_validations(self, task_id: str) -> list[dict[str, Any]]:
        return self._storage.list_validations_by_task(task_id)

    # Recovery & DAG revisions
    def list_recoveries(self, execution_id: str) -> dict[str, Any]:
        if self._storage.get_execution(execution_id) is None:
            raise NotFoundError(f"Execution '{execution_id}' not found.")
        return {
            "execution_id": execution_id,
            "failures": self._storage.list_failure_records(execution_id),
            "recovery_attempts": self._storage.list_recovery_attempts(execution_id),
        }

    def list_dag_revisions(self, execution_id: str) -> list[dict[str, Any]]:
        if self._storage.get_execution(execution_id) is None:
            raise NotFoundError(f"Execution '{execution_id}' not found.")
        return self._storage.list_dag_revisions(execution_id)

    def get_dag_revision(self, revision_id: str) -> dict[str, Any]:
        rec = self._storage.get_dag_revision(revision_id)
        if rec is None:
            raise NotFoundError(f"DAG revision '{revision_id}' not found.")
        return rec

    # Approvals
    def list_approvals(self, status: str | None = None) -> list[dict[str, Any]]:
        return self._storage.list_approvals(status=status)

    def get_approval(self, approval_id: str) -> dict[str, Any]:
        rec = self._storage.get_approval(approval_id)
        if rec is None:
            raise NotFoundError(f"Approval '{approval_id}' not found.")
        return rec

    def decide_approval(
        self,
        approval_id: str,
        *,
        status: str,
        decided_by: str,
        reason: str = "",
    ) -> dict[str, Any]:
        rec = self.get_approval(approval_id)
        if rec["status"] != "PENDING":
            raise ConflictError(
                f"Approval '{approval_id}' is already finalized with status {rec['status']}."
            )
        rec["status"] = status
        rec["decided_by"] = decided_by
        rec["reason"] = reason
        rec["decided_at"] = datetime.now(timezone.utc).isoformat()
        self._storage.save_approval(rec)
        return rec
