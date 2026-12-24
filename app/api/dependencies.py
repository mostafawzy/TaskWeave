"""FastAPI dependency container (avoids hidden global mutable singletons)."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.llm.registry import ModelRegistry
from app.services.application import (
    ExecutionApplicationService,
    ExecutionManager,
    PlanningApplicationService,
    ProjectService,
    QueryService,
)
from app.storage.sqlite import SQLiteStorage


@dataclass
class AppContainer:
    """Explicit dependency container attached to `app.state.container`."""

    storage: SQLiteStorage
    project_service: ProjectService
    planning_service: PlanningApplicationService
    execution_service: ExecutionApplicationService
    query_service: QueryService
    execution_manager: ExecutionManager | None = None
    model_registry: ModelRegistry | None = None


def get_container(request: Request) -> AppContainer:
    return request.app.state.container  # type: ignore[no-any-return]


def get_storage(request: Request) -> SQLiteStorage:
    return get_container(request).storage


def get_project_service(request: Request) -> ProjectService:
    return get_container(request).project_service


def get_planning_service(request: Request) -> PlanningApplicationService:
    return get_container(request).planning_service


def get_execution_service(request: Request) -> ExecutionApplicationService:
    return get_container(request).execution_service


def get_query_service(request: Request) -> QueryService:
    return get_container(request).query_service
