"""Versioned API routers for projects, planning, executions, tasks, agents, models, validation, recovery, and approvals."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import (
    get_execution_service,
    get_planning_service,
    get_project_service,
    get_query_service,
)
from app.api.schemas.common import PaginatedResponse
from app.api.schemas.models import (
    ApprovalDecisionRequest,
    ApprovalResponse,
    ExecutionActionResponse,
    ExecutionCreateRequest,
    ExecutionSummaryResponse,
    PlanCreateRequest,
    PlanDetailResponse,
    PlanSummaryResponse,
    ProjectCreateRequest,
    ProjectResponse,
)
from app.services.application import (
    ExecutionApplicationService,
    PlanningApplicationService,
    ProjectService,
    QueryService,
)

# --- Projects ---
projects_router = APIRouter(prefix="/projects", tags=["projects"])


@projects_router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project",
)
async def create_project(
    body: ProjectCreateRequest,
    svc: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    rec = svc.create_project(
        name=body.name,
        description=body.description,
        project_id=body.project_id,
        repository_path=body.repository_path,
        metadata=body.metadata,
    )
    return ProjectResponse(
        project_id=rec.project_id,
        name=rec.name,
        description=rec.description,
        repository_configured=bool(rec.metadata.get("repository_path")),
        metadata={k: v for k, v in rec.metadata.items() if k != "repository_path"},
        created_at=rec.created_at,
    )


@projects_router.get("", response_model=PaginatedResponse[ProjectResponse], summary="List projects")
async def list_projects(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    svc: ProjectService = Depends(get_project_service),
) -> PaginatedResponse[ProjectResponse]:
    items, total = svc.list_projects(limit=limit, offset=offset)
    return PaginatedResponse(
        items=[
            ProjectResponse(
                project_id=rec.project_id,
                name=rec.name,
                description=rec.description,
                repository_configured=bool(rec.metadata.get("repository_path")),
                metadata={k: v for k, v in rec.metadata.items() if k != "repository_path"},
                created_at=rec.created_at,
            )
            for rec in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@projects_router.get("/{project_id}", response_model=ProjectResponse, summary="Get project by ID")
async def get_project(
    project_id: str,
    svc: ProjectService = Depends(get_project_service),
) -> ProjectResponse:
    rec = svc.get_project(project_id)
    return ProjectResponse(
        project_id=rec.project_id,
        name=rec.name,
        description=rec.description,
        repository_configured=bool(rec.metadata.get("repository_path")),
        metadata={k: v for k, v in rec.metadata.items() if k != "repository_path"},
        created_at=rec.created_at,
    )


@projects_router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete project")
async def delete_project(
    project_id: str,
    svc: ProjectService = Depends(get_project_service),
) -> None:
    svc.delete_project(project_id)


# --- Planning ---
planning_router = APIRouter(tags=["planning"])


def _to_plan_summary(row: dict[str, Any]) -> PlanSummaryResponse:
    pr = row["planning_result"]
    dag = pr.get("dag", {})
    qr = pr.get("quality_result", {})
    return PlanSummaryResponse(
        plan_id=row["plan_id"],
        project_id=row["project_id"],
        request_id=row["request_id"],
        user_objective=row["user_objective"],
        dag_id=dag.get("graph_id", ""),
        dag_version=dag.get("graph_version", 1),
        task_count=len(dag.get("nodes", [])),
        is_valid=bool(qr.get("is_valid", False)),
        unresolved_count=len(pr.get("unresolved_questions", [])),
        created_at=row["created_at"],
    )


def _to_plan_detail(row: dict[str, Any]) -> PlanDetailResponse:
    pr = row["planning_result"]
    return PlanDetailResponse(
        plan_id=row["plan_id"],
        project_id=row["project_id"],
        request_id=row["request_id"],
        user_objective=row["user_objective"],
        requirements=pr.get("requirements", {}),
        task_contracts=pr.get("task_contracts", []),
        dag=pr.get("dag", {}),
        parallelizable_groups=pr.get("quality_result", {}).get("parallelizable_groups", []),
        quality_result=pr.get("quality_result", {}),
        unresolved_questions=pr.get("unresolved_questions", []),
        assumptions=pr.get("assumptions", []),
        provider=pr.get("provider"),
        model=pr.get("model"),
        created_at=row["created_at"],
    )


@planning_router.post(
    "/projects/{project_id}/plans",
    response_model=PlanDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a DAG plan (does not execute)",
)
async def create_plan(
    project_id: str,
    body: PlanCreateRequest,
    svc: PlanningApplicationService = Depends(get_planning_service),
) -> PlanDetailResponse:
    row = svc.create_plan(
        project_id,
        user_objective=body.user_objective,
        project_description=body.project_description,
        repository_path=body.repository_path,
        technical_constraints=body.technical_constraints,
        functional_requirements=body.functional_requirements,
        non_functional_requirements=body.non_functional_requirements,
        preferred_technologies=body.preferred_technologies,
        acceptance_criteria=body.acceptance_criteria,
    )
    return _to_plan_detail(row)


@planning_router.get(
    "/projects/{project_id}/plans",
    response_model=list[PlanSummaryResponse],
    summary="List plans for a project",
)
async def list_plans(
    project_id: str,
    svc: PlanningApplicationService = Depends(get_planning_service),
) -> list[PlanSummaryResponse]:
    return [_to_plan_summary(r) for r in svc.list_plans(project_id)]


@planning_router.get("/plans/{plan_id}", response_model=PlanDetailResponse, summary="Get plan by ID")
async def get_plan(
    plan_id: str,
    svc: PlanningApplicationService = Depends(get_planning_service),
) -> PlanDetailResponse:
    return _to_plan_detail(svc.get_plan(plan_id))


# --- Executions ---
executions_router = APIRouter(tags=["executions"])


@executions_router.post(
    "/projects/{project_id}/executions",
    response_model=ExecutionSummaryResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start an asynchronous DAG execution",
)
async def start_execution(
    project_id: str,
    body: ExecutionCreateRequest,
    svc: ExecutionApplicationService = Depends(get_execution_service),
) -> ExecutionSummaryResponse:
    rec = svc.start_execution(
        project_id,
        plan_id=body.plan_id,
        execution_id=body.execution_id,
        idempotency_key=body.idempotency_key,
    )
    return ExecutionSummaryResponse(**rec)


@executions_router.get(
    "/executions",
    response_model=list[ExecutionSummaryResponse],
    summary="List executions",
)
async def list_executions(
    project_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    svc: ExecutionApplicationService = Depends(get_execution_service),
) -> list[ExecutionSummaryResponse]:
    rows = svc.list_executions(project_id=project_id, limit=limit, offset=offset)
    return [ExecutionSummaryResponse(**r) for r in rows]


@executions_router.get(
    "/executions/{execution_id}",
    response_model=ExecutionSummaryResponse,
    summary="Get execution status",
)
async def get_execution(
    execution_id: str,
    svc: ExecutionApplicationService = Depends(get_execution_service),
) -> ExecutionSummaryResponse:
    return ExecutionSummaryResponse(**svc.get_execution(execution_id))


@executions_router.post(
    "/executions/{execution_id}/cancel",
    response_model=ExecutionActionResponse,
    summary="Cancel an active execution",
)
async def cancel_execution(
    execution_id: str,
    svc: ExecutionApplicationService = Depends(get_execution_service),
) -> ExecutionActionResponse:
    res = await svc.cancel_execution(execution_id)
    return ExecutionActionResponse(
        execution_id=execution_id,
        status=str(res.get("status", "CANCELLED")),
        action="cancel",
        message=str(res.get("message", "Cancellation requested.")),
    )


@executions_router.post(
    "/executions/{execution_id}/resume",
    response_model=ExecutionActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Resume an execution from its latest checkpoint",
)
async def resume_execution(
    execution_id: str,
    svc: ExecutionApplicationService = Depends(get_execution_service),
) -> ExecutionActionResponse:
    rec = svc.resume_execution(execution_id)
    return ExecutionActionResponse(
        execution_id=execution_id,
        status=str(rec.get("status", "RUNNING")),
        action="resume",
        message="Resume scheduled in background.",
    )


# --- Tasks ---
tasks_router = APIRouter(tags=["tasks"])


@tasks_router.get("/executions/{execution_id}/tasks", summary="List tasks in an execution")
async def list_execution_tasks(
    execution_id: str,
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_tasks(execution_id)


@tasks_router.get("/tasks/{task_id}", summary="Get task execution record")
async def get_task(
    task_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    return svc.get_task(task_id)


@tasks_router.get("/tasks/{task_id}/attempts", summary="Get task attempt summary")
async def get_task_attempts(
    task_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    rec = svc.get_task(task_id)
    return {
        "task_id": task_id,
        "attempt_number": rec.get("attempt_number", 0),
        "retry_count": rec.get("retry_count", 0),
        "status": rec.get("current_status"),
        "error_category": rec.get("error_category"),
    }


# --- Agents ---
agents_router = APIRouter(tags=["agents"])


@agents_router.get("/executions/{execution_id}/agents", summary="List agents for an execution")
async def list_execution_agents(
    execution_id: str,
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_agents_for_execution(execution_id)


@agents_router.get("/agents/{agent_id}", summary="Get safe agent operational metadata")
async def get_agent(
    agent_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    return svc.get_agent(agent_id)


# --- Models ---
models_router = APIRouter(prefix="/models", tags=["models"])


@models_router.get("", summary="List registered models")
async def list_models(
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_models()


@models_router.get("/routing/decisions", summary="List model routing decisions")
async def list_routing_decisions(
    agent_id: str | None = Query(default=None),
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_routing_decisions(agent_id=agent_id)


@models_router.get("/{model_id:path}", summary="Get model profile by ID")
async def get_model(
    model_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    return svc.get_model(model_id)


# --- Validation ---
validation_router = APIRouter(tags=["validation"])


@validation_router.get("/executions/{execution_id}/validations", summary="List validation results for an execution")
async def list_execution_validations(
    execution_id: str,
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_validations(execution_id)


@validation_router.get("/validations/{validation_id}", summary="Get validation result by ID")
async def get_validation(
    validation_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    return svc.get_validation(validation_id)


@validation_router.get("/tasks/{task_id}/validations", summary="List validation results for a task")
async def list_task_validations(
    task_id: str,
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_task_validations(task_id)


# --- Recovery & DAG Revisions ---
recovery_router = APIRouter(tags=["recovery"])


@recovery_router.get("/executions/{execution_id}/recoveries", summary="List failures and recovery attempts")
async def list_execution_recoveries(
    execution_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    return svc.list_recoveries(execution_id)


@recovery_router.get("/executions/{execution_id}/dag-revisions", summary="List DAG revisions for an execution")
async def list_dag_revisions(
    execution_id: str,
    svc: QueryService = Depends(get_query_service),
) -> list[dict[str, Any]]:
    return svc.list_dag_revisions(execution_id)


@recovery_router.get("/dag-revisions/{revision_id}", summary="Get DAG revision by ID")
async def get_dag_revision(
    revision_id: str,
    svc: QueryService = Depends(get_query_service),
) -> dict[str, Any]:
    return svc.get_dag_revision(revision_id)


# --- Approvals ---
approvals_router = APIRouter(prefix="/approvals", tags=["approvals"])


@approvals_router.get("", response_model=list[ApprovalResponse], summary="List approval requests")
async def list_approvals(
    approval_status: str | None = Query(default=None, alias="status"),
    svc: QueryService = Depends(get_query_service),
) -> list[ApprovalResponse]:
    return [ApprovalResponse(**r) for r in svc.list_approvals(status=approval_status)]


@approvals_router.get("/{approval_id}", response_model=ApprovalResponse, summary="Get approval request")
async def get_approval(
    approval_id: str,
    svc: QueryService = Depends(get_query_service),
) -> ApprovalResponse:
    return ApprovalResponse(**svc.get_approval(approval_id))


@approvals_router.post(
    "/{approval_id}/approve",
    response_model=ApprovalResponse,
    summary="Approve a pending gated operation",
)
async def approve_request(
    approval_id: str,
    body: ApprovalDecisionRequest,
    svc: QueryService = Depends(get_query_service),
) -> ApprovalResponse:
    return ApprovalResponse(
        **svc.decide_approval(
            approval_id,
            status="APPROVED",
            decided_by=body.decided_by,
            reason=body.reason,
        )
    )


@approvals_router.post(
    "/{approval_id}/reject",
    response_model=ApprovalResponse,
    summary="Reject a pending gated operation",
)
async def reject_request(
    approval_id: str,
    body: ApprovalDecisionRequest,
    svc: QueryService = Depends(get_query_service),
) -> ApprovalResponse:
    return ApprovalResponse(
        **svc.decide_approval(
            approval_id,
            status="REJECTED",
            decided_by=body.decided_by,
            reason=body.reason,
        )
    )
