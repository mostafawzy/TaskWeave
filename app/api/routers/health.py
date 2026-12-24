"""Health and readiness endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import get_storage
from app.api.schemas.common import HealthResponse, ReadinessResponse
from app.storage.sqlite import SQLiteStorage

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
async def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=ReadinessResponse, summary="Readiness probe")
async def ready(storage: SQLiteStorage = Depends(get_storage)) -> ReadinessResponse:
    try:
        storage.ping()
        return ReadinessResponse(status="ready", checks={"database": "ok"})
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "not_ready", "checks": {"database": "unavailable"}},
        )
