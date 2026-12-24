"""FastAPI application factory for Orqestra (Phase 8A)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.dependencies import AppContainer
from app.api.exception_handlers import register_exception_handlers
from app.api.middleware import RequestIdMiddleware
from app.api.routers.health import router as health_router
from app.api.routers.v1 import (
    agents_router,
    approvals_router,
    executions_router,
    models_router,
    planning_router,
    projects_router,
    recovery_router,
    tasks_router,
    validation_router,
)
from app.config.settings import get_settings
from app.llm.registry import ModelRegistry
from app.services.application import (
    ExecutionApplicationService,
    ExecutionManager,
    PlanningApplicationService,
    ProjectService,
    QueryService,
)
from app.storage.sqlite import SQLiteStorage


def create_app(
    *,
    storage: SQLiteStorage | None = None,
    model_registry: ModelRegistry | None = None,
    planning_engine: object | None = None,
    execution_manager: ExecutionManager | None = None,
    cors_origins: list[str] | None = None,
) -> FastAPI:
    """Create a configured FastAPI application with explicit dependency injection."""
    settings = get_settings()
    db = storage or SQLiteStorage(settings.app.database_url)
    models = model_registry or ModelRegistry()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db.initialize()
        yield
        if execution_manager is not None:
            await execution_manager.shutdown()
        if storage is None:
            db.close()

    app = FastAPI(
        title="Orqestra API",
        version="0.1.0",
        description=(
            "Phase 8A FastAPI backend for Orqestra — Dynamic DAG-Based Autonomous Coding Agent. "
            "Local development / single-user boundary; authentication is not enabled in this phase."
        ),
        lifespan=lifespan,
    )

    container = AppContainer(
        storage=db,
        project_service=ProjectService(db),
        planning_service=PlanningApplicationService(db, planning_engine=planning_engine),  # type: ignore[arg-type]
        execution_service=ExecutionApplicationService(db, execution_manager=execution_manager),
        query_service=QueryService(db, model_registry=models),
        execution_manager=execution_manager,
        model_registry=models,
    )
    app.state.container = container

    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins or ["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)

    api_prefix = "/api/v1"
    app.include_router(health_router, prefix=api_prefix)
    app.include_router(projects_router, prefix=api_prefix)
    app.include_router(planning_router, prefix=api_prefix)
    app.include_router(executions_router, prefix=api_prefix)
    app.include_router(tasks_router, prefix=api_prefix)
    app.include_router(agents_router, prefix=api_prefix)
    app.include_router(models_router, prefix=api_prefix)
    app.include_router(validation_router, prefix=api_prefix)
    app.include_router(recovery_router, prefix=api_prefix)
    app.include_router(approvals_router, prefix=api_prefix)

    return app
