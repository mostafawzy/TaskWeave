"""Asynchronous DAG OrchestrationEngine coordinating Phases 1–4 subsystems."""

from __future__ import annotations

import asyncio
import inspect
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from app.agents.results import AgentResult, AgentResultStatus
from app.agents.spec_builder import AgentSpecBuilder
from app.core.exceptions import PersistenceError, ValidationError
from app.core.logging import get_logger, redact_secrets
from app.orchestration.checkpoints import CheckpointManager
from app.orchestration.policies import DAGFailurePolicy, OrchestrationPolicy
from app.orchestration.scheduler import DAGScheduler
from app.orchestration.schemas import (
    CancellationResult,
    ExecutionCheckpoint,
    ExecutionEvent,
    ExecutionResult,
    ExecutionSnapshot,
    OrchestrationStatus,
)
from app.orchestration.state_machine import TaskExecutionRecord, TaskExecutionStatus
from app.schemas.planning import PlanningResult, TaskContract

logger = get_logger("orchestration.engine")

TaskPromptBuilder = Callable[[TaskContract], str]


def _default_prompt_builder(contract: TaskContract) -> str:
    return f"Execute task '{contract.task_id}': {contract.objective}"


class _ActiveExecution:
    """In-memory handle for a currently running or inspected execution."""

    def __init__(
        self,
        *,
        execution_id: str,
        project_id: str,
        planning_result: PlanningResult,
        scheduler: DAGScheduler,
        task_records: dict[str, TaskExecutionRecord],
        status: OrchestrationStatus = OrchestrationStatus.CREATED,
        created_at: datetime | None = None,
    ) -> None:
        self.execution_id = execution_id
        self.project_id = project_id
        self.planning_result = planning_result
        self.scheduler = scheduler
        self.task_records = task_records
        self.task_results: dict[str, AgentResult] = {}
        self.status = status
        now = datetime.now(timezone.utc)
        self.created_at = created_at or now
        self.updated_at = now
        self.cancel_event = asyncio.Event()
        self.latest_checkpoint_id: str | None = None
        self.in_flight: dict[str, asyncio.Task[tuple[str, AgentResult | None, Exception | None]]] = {}


class OrchestrationEngine:
    """Coordinates PlanningResult -> DAGScheduler -> AgentFactory -> AgentRuntime."""

    def __init__(
        self,
        agent_factory: Any,
        *,
        spec_builder: AgentSpecBuilder | None = None,
        persistence: Any | None = None,
        policy: OrchestrationPolicy | None = None,
        prompt_builder: TaskPromptBuilder | None = None,
        workspace_manager: Any | None = None,
        cleanup_completed_workspaces: bool = True,
    ) -> None:
        self._factory = agent_factory
        self._spec_builder = spec_builder or AgentSpecBuilder()
        self._persistence = persistence
        self._policy = policy or OrchestrationPolicy()
        self._prompt_builder = prompt_builder or _default_prompt_builder
        self._workspace_manager = workspace_manager
        self._cleanup_completed_workspaces = cleanup_completed_workspaces
        self._checkpoints = CheckpointManager(persistence) if persistence is not None else None
        self._executions: dict[str, _ActiveExecution] = {}

    def _emit_event(
        self,
        ctx: _ActiveExecution,
        event_type: str,
        *,
        task_id: str | None = None,
        agent_id: str | None = None,
        attempt_number: int | None = None,
        message: str = "",
        details: dict[str, Any] | None = None,
    ) -> None:
        safe_msg = redact_secrets(message)
        event = ExecutionEvent(
            event_type=event_type,
            project_id=ctx.project_id,
            execution_id=ctx.execution_id,
            dag_id=ctx.planning_result.dag.graph_id,
            dag_version=ctx.planning_result.dag.graph_version,
            task_id=task_id,
            agent_id=agent_id,
            attempt_number=attempt_number,
            message=safe_msg,
            details=details or {},
        )
        logger.info(
            safe_msg or event_type,
            extra={
                "event": event_type,
                "execution_id": ctx.execution_id,
                "request_id": ctx.planning_result.request_id,
            },
        )
        if self._persistence is not None and hasattr(self._persistence, "save_execution_event"):
            self._persistence.save_execution_event(event)

    def _persist_execution(self, ctx: _ActiveExecution) -> None:
        ctx.updated_at = datetime.now(timezone.utc)
        if self._persistence is not None and hasattr(self._persistence, "save_execution"):
            self._persistence.save_execution(
                {
                    "execution_id": ctx.execution_id,
                    "project_id": ctx.project_id,
                    "dag_id": ctx.planning_result.dag.graph_id,
                    "dag_version": ctx.planning_result.dag.graph_version,
                    "status": ctx.status.value,
                    "created_at": ctx.created_at.isoformat(),
                    "updated_at": ctx.updated_at.isoformat(),
                    "latest_checkpoint_id": ctx.latest_checkpoint_id,
                }
            )

    def _persist_task(self, record: TaskExecutionRecord) -> None:
        if self._persistence is not None and hasattr(self._persistence, "save_task_execution"):
            self._persistence.save_task_execution(record)

    def _checkpoint(self, ctx: _ActiveExecution, reason: str) -> ExecutionCheckpoint | None:
        if self._checkpoints is None:
            return None
        ckpt = self._checkpoints.create_checkpoint(
            execution_id=ctx.execution_id,
            project_id=ctx.project_id,
            dag=ctx.planning_result.dag,
            status=ctx.status,
            task_records=ctx.task_records,
            reason=reason,
        )
        ctx.latest_checkpoint_id = ckpt.checkpoint_id
        self._emit_event(
            ctx,
            "checkpoint_created",
            message=f"Checkpoint {ckpt.checkpoint_id} ({reason})",
            details={"checkpoint_id": ckpt.checkpoint_id, "reason": reason},
        )
        return ckpt

    def _set_task_state(
        self,
        ctx: _ActiveExecution,
        task_id: str,
        target: TaskExecutionStatus,
        *,
        error_category: str | None = None,
        error_message: str | None = None,
    ) -> None:
        record = ctx.task_records[task_id]
        record.transition(target, error_category=error_category, error_message=error_message)
        ctx.scheduler.update_state(task_id, target)
        self._persist_task(record)

    async def _run_single_task(
        self,
        ctx: _ActiveExecution,
        task_id: str,
        contract: TaskContract,
    ) -> tuple[str, AgentResult | None, Exception | None]:
        record = ctx.task_records[task_id]
        attempt = record.attempt_number
        agent_id = f"agent-{ctx.execution_id}-{task_id}-a{attempt}"
        record.agent_id = agent_id

        ws_id: str | None = None
        try:
            if self._workspace_manager is not None:
                ws_rec = self._workspace_manager.create_workspace(
                    project_id=ctx.project_id,
                    execution_id=ctx.execution_id,
                    task_id=task_id,
                    is_temporary=True,
                )
                ws_id = ws_rec.workspace_id
                record.metadata["workspace_id"] = ws_id

            spec = self._spec_builder.build_from_contract(
                contract,
                project_id=ctx.project_id,
                agent_id=agent_id,
            )
            self._emit_event(
                ctx,
                "agent_creating",
                task_id=task_id,
                agent_id=agent_id,
                attempt_number=attempt,
                message=f"Creating dynamic agent '{agent_id}' for task '{task_id}'",
            )
            if ws_id is not None:
                try:
                    runtime = self._factory.create(spec, workspace_id=ws_id)
                except TypeError:
                    runtime = self._factory.create(spec)
            else:
                runtime = self._factory.create(spec)
            self._set_task_state(ctx, task_id, TaskExecutionStatus.RUNNING)
            self._emit_event(
                ctx,
                "task_started",
                task_id=task_id,
                agent_id=agent_id,
                attempt_number=attempt,
                message=f"Started task '{task_id}' (attempt {attempt})",
            )

            prompt = self._prompt_builder(contract)
            run_fn = runtime.run_llm
            if inspect.iscoroutinefunction(run_fn):
                result = await run_fn(prompt)
            else:
                result = await asyncio.to_thread(run_fn, prompt)

            return task_id, result, None
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return task_id, None, exc
        finally:
            if (
                ws_id is not None
                and self._workspace_manager is not None
                and self._cleanup_completed_workspaces
            ):
                self._workspace_manager.cleanup_workspace(ws_id)

    def _build_execution_result(
        self,
        ctx: _ActiveExecution,
        *,
        started_at: datetime,
        resumed_from_checkpoint: str | None = None,
        error_message: str | None = None,
    ) -> ExecutionResult:
        completed_at = datetime.now(timezone.utc)
        duration_ms = round((completed_at - started_at).total_seconds() * 1000.0, 2)
        return ExecutionResult(
            execution_id=ctx.execution_id,
            project_id=ctx.project_id,
            dag_id=ctx.planning_result.dag.graph_id,
            dag_version=ctx.planning_result.dag.graph_version,
            status=ctx.status,
            task_records={k: v.model_copy(deep=True) for k, v in ctx.task_records.items()},
            task_results=dict(ctx.task_results),
            succeeded_task_ids=ctx.scheduler.tasks_in_state(TaskExecutionStatus.SUCCEEDED),
            failed_task_ids=ctx.scheduler.tasks_in_state(TaskExecutionStatus.FAILED),
            blocked_task_ids=ctx.scheduler.tasks_in_state(TaskExecutionStatus.BLOCKED),
            cancelled_task_ids=ctx.scheduler.tasks_in_state(TaskExecutionStatus.CANCELLED),
            skipped_task_ids=ctx.scheduler.tasks_in_state(TaskExecutionStatus.SKIPPED),
            started_at=started_at,
            completed_at=completed_at,
            duration_ms=duration_ms,
            resumed_from_checkpoint=resumed_from_checkpoint,
            error_message=error_message,
        )

    def _handle_failure(
        self,
        ctx: _ActiveExecution,
        task_id: str,
        *,
        error_category: str,
        error_message: str,
        result: AgentResult | None = None,
    ) -> bool:
        """Apply retry or failure blocking policy. Returns True if fail_fast triggered."""
        record = ctx.task_records[task_id]
        if record.current_status in (TaskExecutionStatus.QUEUED, TaskExecutionStatus.RUNNING):
            self._set_task_state(
                ctx,
                task_id,
                TaskExecutionStatus.FAILED,
                error_category=error_category,
                error_message=redact_secrets(error_message),
            )
        if result is not None:
            ctx.task_results[task_id] = result
            record.provider = result.provider
            record.model = result.model
            self._persist_task(record)

        self._emit_event(
            ctx,
            "task_failed",
            task_id=task_id,
            agent_id=record.agent_id,
            attempt_number=record.attempt_number,
            message=f"Task '{task_id}' failed ({error_category}): {redact_secrets(error_message)}",
            details={"error_category": error_category},
        )

        retry_policy = self._policy.retry_policy
        can_retry = (
            error_category in retry_policy.retryable_error_categories
            and record.retry_count < retry_policy.max_retries
        )
        if can_retry:
            self._set_task_state(ctx, task_id, TaskExecutionStatus.RETRYING)
            self._emit_event(
                ctx,
                "task_retrying",
                task_id=task_id,
                attempt_number=record.attempt_number + 1,
                message=f"Scheduling retry {record.retry_count}/{retry_policy.max_retries} for '{task_id}'",
            )
            return False

        # Retries exhausted or non-retryable: block transitive dependents
        blocked = ctx.scheduler.propagate_failure(task_id)
        for dep_id in blocked:
            dep_rec = ctx.task_records[dep_id]
            if dep_rec.current_status in (TaskExecutionStatus.PENDING, TaskExecutionStatus.READY):
                dep_rec.transition(
                    TaskExecutionStatus.BLOCKED,
                    error_category="dependency_failed",
                    error_message=f"Blocked by failed prerequisite '{task_id}'.",
                )
                self._persist_task(dep_rec)
                self._emit_event(
                    ctx,
                    "task_blocked",
                    task_id=dep_id,
                    message=f"Task '{dep_id}' blocked by failed task '{task_id}'",
                )

        self._checkpoint(ctx, f"task_failed:{task_id}")
        if self._policy.failure_policy == DAGFailurePolicy.FAIL_FAST:
            ctx.cancel_event.set()
            return True
        return False

    async def _run_loop(
        self,
        ctx: _ActiveExecution,
        *,
        started_at: datetime,
        resumed_from_checkpoint: str | None = None,
    ) -> ExecutionResult:
        contracts_by_id = {c.task_id: c for c in ctx.planning_result.task_contracts}
        ctx.status = OrchestrationStatus.RUNNING
        self._persist_execution(ctx)
        fail_fast_triggered = False

        while not ctx.scheduler.is_complete() or ctx.in_flight:
            if ctx.cancel_event.is_set():
                # Cancel in-flight asyncio tasks
                for tid, task in list(ctx.in_flight.items()):
                    if not task.done():
                        task.cancel()
                if ctx.in_flight:
                    await asyncio.gather(*ctx.in_flight.values(), return_exceptions=True)
                    for tid in list(ctx.in_flight.keys()):
                        rec = ctx.task_records[tid]
                        if rec.current_status in (
                            TaskExecutionStatus.QUEUED,
                            TaskExecutionStatus.RUNNING,
                            TaskExecutionStatus.FAILED,
                            TaskExecutionStatus.RETRYING,
                        ):
                            self._set_task_state(ctx, tid, TaskExecutionStatus.CANCELLED)
                    ctx.in_flight.clear()

                # Cancel remaining pending/ready tasks
                for tid, rec in ctx.task_records.items():
                    if rec.current_status in (
                        TaskExecutionStatus.PENDING,
                        TaskExecutionStatus.READY,
                        TaskExecutionStatus.RETRYING,
                    ):
                        self._set_task_state(ctx, tid, TaskExecutionStatus.CANCELLED)
                break

            # Dispatch ready tasks up to concurrency limit
            dispatchable = ctx.scheduler.next_dispatchable_tasks()
            for tid in dispatchable:
                contract = contracts_by_id.get(tid)
                if contract is None:
                    self._handle_failure(
                        ctx,
                        tid,
                        error_category="missing_task_contract",
                        error_message=f"No TaskContract found for task '{tid}'.",
                    )
                    continue
                rec = ctx.task_records[tid]
                if rec.current_status == TaskExecutionStatus.PENDING:
                    self._set_task_state(ctx, tid, TaskExecutionStatus.READY)
                    self._emit_event(ctx, "task_ready", task_id=tid, message=f"Task '{tid}' is READY")
                rec.attempt_number += 1
                self._set_task_state(ctx, tid, TaskExecutionStatus.QUEUED)
                self._emit_event(
                    ctx,
                    "task_dispatched",
                    task_id=tid,
                    attempt_number=rec.attempt_number,
                    message=f"Dispatched task '{tid}' (attempt {rec.attempt_number})",
                )
                ctx.in_flight[tid] = asyncio.create_task(self._run_single_task(ctx, tid, contract))

            if not ctx.in_flight:
                break

            cancel_waiter = asyncio.create_task(ctx.cancel_event.wait())
            wait_set: set[asyncio.Task[Any]] = set(ctx.in_flight.values())
            wait_set.add(cancel_waiter)
            try:
                done, _ = await asyncio.wait(
                    wait_set,
                    return_when=asyncio.FIRST_COMPLETED,
                )
            finally:
                if not cancel_waiter.done():
                    cancel_waiter.cancel()
                    try:
                        await cancel_waiter
                    except asyncio.CancelledError:
                        pass

            if cancel_waiter in done:
                continue

            for finished in done:
                matched_tid = next(tid for tid, t in ctx.in_flight.items() if t is finished)
                del ctx.in_flight[matched_tid]
                try:
                    task_id, result, exc = finished.result()
                except asyncio.CancelledError:
                    rec = ctx.task_records[matched_tid]
                    if rec.current_status in (
                        TaskExecutionStatus.QUEUED,
                        TaskExecutionStatus.RUNNING,
                    ):
                        self._set_task_state(ctx, matched_tid, TaskExecutionStatus.CANCELLED)
                    continue

                if exc is not None:
                    err_cat = getattr(exc, "category", "agent_creation_failure")
                    triggered = self._handle_failure(
                        ctx,
                        task_id,
                        error_category=err_cat,
                        error_message=str(exc),
                    )
                    fail_fast_triggered = fail_fast_triggered or triggered
                    continue

                if result is None:
                    triggered = self._handle_failure(
                        ctx,
                        task_id,
                        error_category="invalid_agent_result",
                        error_message="AgentRuntime returned None instead of AgentResult.",
                    )
                    fail_fast_triggered = fail_fast_triggered or triggered
                    continue

                if result.status == AgentResultStatus.SUCCEEDED:
                    rec = ctx.task_records[task_id]
                    rec.provider = result.provider
                    rec.model = result.model
                    rec.result_ref = f"result:{ctx.execution_id}:{task_id}"
                    ctx.task_results[task_id] = result
                    self._set_task_state(ctx, task_id, TaskExecutionStatus.SUCCEEDED)
                    self._emit_event(
                        ctx,
                        "task_succeeded",
                        task_id=task_id,
                        agent_id=rec.agent_id,
                        attempt_number=rec.attempt_number,
                        message=f"Task '{task_id}' succeeded",
                    )
                    self._checkpoint(ctx, f"task_succeeded:{task_id}")
                else:
                    triggered = self._handle_failure(
                        ctx,
                        task_id,
                        error_category=result.error_category or result.status.value.lower(),
                        error_message=result.error_message or f"Task failed with {result.status.value}",
                        result=result,
                    )
                    fail_fast_triggered = fail_fast_triggered or triggered

        # Finalize execution status
        failed_ids = ctx.scheduler.tasks_in_state(TaskExecutionStatus.FAILED)
        cancelled_ids = ctx.scheduler.tasks_in_state(TaskExecutionStatus.CANCELLED)
        succeeded_ids = ctx.scheduler.tasks_in_state(TaskExecutionStatus.SUCCEEDED)

        if ctx.cancel_event.is_set() and not fail_fast_triggered:
            ctx.status = OrchestrationStatus.CANCELLED
            final_event = "execution_cancelled"
        elif fail_fast_triggered:
            ctx.status = OrchestrationStatus.FAILED
            final_event = "execution_failed"
        elif failed_ids and succeeded_ids:
            ctx.status = OrchestrationStatus.PARTIAL_FAILURE
            final_event = "execution_partial_failure"
        elif failed_ids:
            ctx.status = OrchestrationStatus.FAILED
            final_event = "execution_failed"
        elif cancelled_ids:
            ctx.status = OrchestrationStatus.CANCELLED
            final_event = "execution_cancelled"
        else:
            ctx.status = OrchestrationStatus.SUCCEEDED
            final_event = "execution_completed"

        self._persist_execution(ctx)
        self._checkpoint(ctx, final_event)
        self._emit_event(
            ctx,
            final_event,
            message=f"Execution '{ctx.execution_id}' finished with status {ctx.status.value}",
        )
        return self._build_execution_result(
            ctx,
            started_at=started_at,
            resumed_from_checkpoint=resumed_from_checkpoint,
        )

    async def execute(
        self,
        planning_result: PlanningResult,
        project_id: str | None = None,
        execution_id: str | None = None,
    ) -> ExecutionResult:
        """Execute a validated `PlanningResult` DAG asynchronously."""
        dag = planning_result.dag
        validation = dag.validate_structure()
        if not validation.is_valid:
            raise ValidationError(
                f"Cannot execute invalid DAG '{dag.graph_id}': {'; '.join(validation.errors)}"
            )

        resolved_project = project_id or planning_result.project_id
        resolved_exec_id = execution_id or f"exec-{uuid.uuid4().hex[:12]}"
        if resolved_exec_id in self._executions:
            raise ValidationError(f"Execution ID '{resolved_exec_id}' already exists.")

        scheduler = DAGScheduler(dag, max_concurrent_tasks=self._policy.max_concurrent_tasks)
        task_records = {
            node.id: TaskExecutionRecord(
                execution_id=resolved_exec_id,
                dag_id=dag.graph_id,
                dag_version=dag.graph_version,
                task_id=node.id,
            )
            for node in dag.nodes
        }

        ctx = _ActiveExecution(
            execution_id=resolved_exec_id,
            project_id=resolved_project,
            planning_result=planning_result,
            scheduler=scheduler,
            task_records=task_records,
        )
        self._executions[resolved_exec_id] = ctx

        started_at = datetime.now(timezone.utc)
        self._persist_execution(ctx)
        for rec in task_records.values():
            self._persist_task(rec)
        self._emit_event(
            ctx,
            "execution_started",
            message=f"Started execution '{resolved_exec_id}' for DAG '{dag.graph_id}' v{dag.graph_version}",
        )
        self._checkpoint(ctx, "execution_started")
        return await self._run_loop(ctx, started_at=started_at)

    async def get_execution_status(self, execution_id: str) -> ExecutionSnapshot:
        """Return a read-only snapshot of an execution's current state."""
        ctx = self._executions.get(execution_id)
        if ctx is not None:
            return ExecutionSnapshot(
                execution_id=ctx.execution_id,
                project_id=ctx.project_id,
                dag_id=ctx.planning_result.dag.graph_id,
                dag_version=ctx.planning_result.dag.graph_version,
                status=ctx.status,
                task_records={k: v.model_copy(deep=True) for k, v in ctx.task_records.items()},
                created_at=ctx.created_at,
                updated_at=ctx.updated_at,
                latest_checkpoint_id=ctx.latest_checkpoint_id,
            )
        if self._persistence is not None and hasattr(self._persistence, "get_execution"):
            raw = self._persistence.get_execution(execution_id)
            if raw is not None:
                tasks_raw = self._persistence.list_task_executions(execution_id)
                records = {
                    t["task_id"]: TaskExecutionRecord.model_validate(t) for t in tasks_raw
                }
                return ExecutionSnapshot(
                    execution_id=raw["execution_id"],
                    project_id=raw["project_id"],
                    dag_id=raw["dag_id"],
                    dag_version=raw["dag_version"],
                    status=OrchestrationStatus(raw["status"]),
                    task_records=records,
                    created_at=datetime.fromisoformat(raw["created_at"]),
                    updated_at=datetime.fromisoformat(raw["updated_at"]),
                    latest_checkpoint_id=raw.get("latest_checkpoint_id"),
                )
        raise ValidationError(f"Unknown execution ID '{execution_id}'.")

    async def cancel_execution(self, execution_id: str) -> CancellationResult:
        """Signal cooperative cancellation for an active execution."""
        ctx = self._executions.get(execution_id)
        if ctx is None:
            raise ValidationError(f"Unknown execution ID '{execution_id}'.")
        if ctx.status in (
            OrchestrationStatus.SUCCEEDED,
            OrchestrationStatus.FAILED,
            OrchestrationStatus.CANCELLED,
        ):
            return CancellationResult(
                execution_id=execution_id,
                cancelled=False,
                status=ctx.status,
                message=f"Execution '{execution_id}' already finished with status {ctx.status.value}.",
            )
        ctx.cancel_event.set()
        self._emit_event(
            ctx,
            "cancellation_requested",
            message=f"Cancellation requested for execution '{execution_id}'",
        )
        return CancellationResult(
            execution_id=execution_id,
            cancelled=True,
            status=OrchestrationStatus.CANCELLED,
            cancelled_task_ids=ctx.scheduler.tasks_in_state(TaskExecutionStatus.CANCELLED),
            message="Cancellation signaled.",
        )

    async def resume_execution(
        self,
        execution_id: str,
        planning_result: PlanningResult | None = None,
    ) -> ExecutionResult:
        """Resume an execution from its latest verified checkpoint without re-running SUCCEEDED tasks."""
        if self._checkpoints is None:
            raise PersistenceError("Cannot resume execution: no persistence repository configured.")

        checkpoint = self._checkpoints.load_latest(execution_id)
        if checkpoint is None:
            raise PersistenceError(f"No checkpoint found for execution '{execution_id}'.")

        existing_ctx = self._executions.get(execution_id)
        plan = planning_result or (existing_ctx.planning_result if existing_ctx else None)
        if plan is None:
            raise ValidationError(
                f"planning_result must be supplied to resume execution '{execution_id}' "
                "when not present in memory."
            )

        self._checkpoints.validate_for_resume(checkpoint, plan.dag)

        scheduler = DAGScheduler(
            plan.dag,
            max_concurrent_tasks=self._policy.max_concurrent_tasks,
        )
        scheduler.restore_states(checkpoint.task_states)

        persisted_tasks = self._persistence.list_task_executions(execution_id)
        records: dict[str, TaskExecutionRecord] = {}
        for raw_rec in persisted_tasks:
            rec = TaskExecutionRecord.model_validate(raw_rec)
            records[rec.task_id] = rec
        for node in plan.dag.nodes:
            if node.id not in records:
                records[node.id] = TaskExecutionRecord(
                    execution_id=execution_id,
                    dag_id=plan.dag.graph_id,
                    dag_version=plan.dag.graph_version,
                    task_id=node.id,
                    current_status=checkpoint.task_states.get(
                        node.id, TaskExecutionStatus.PENDING
                    ),
                )

        ctx = _ActiveExecution(
            execution_id=execution_id,
            project_id=checkpoint.project_id,
            planning_result=plan,
            scheduler=scheduler,
            task_records=records,
        )
        ctx.latest_checkpoint_id = checkpoint.checkpoint_id
        self._executions[execution_id] = ctx

        started_at = datetime.now(timezone.utc)
        self._emit_event(
            ctx,
            "execution_resumed",
            message=f"Resumed execution '{execution_id}' from checkpoint '{checkpoint.checkpoint_id}'",
            details={"checkpoint_id": checkpoint.checkpoint_id},
        )
        return await self._run_loop(
            ctx,
            started_at=started_at,
            resumed_from_checkpoint=checkpoint.checkpoint_id,
        )
