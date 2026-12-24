"""Common API schemas, pagination, and error envelopes."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class ErrorDetail(BaseModel):
    """Consistent error payload returned by all API exception handlers."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., description="Stable machine-readable error code.")
    message: str = Field(..., description="Human-readable safe error description.")
    request_id: str | None = Field(default=None, description="Correlation request ID.")
    details: dict[str, Any] = Field(default_factory=dict, description="Optional safe context.")


class ErrorResponse(BaseModel):
    """Envelope wrapping ErrorDetail."""

    model_config = ConfigDict(extra="forbid")

    error: ErrorDetail


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated list response."""

    model_config = ConfigDict(extra="forbid")

    items: list[T]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class HealthResponse(BaseModel):
    """Liveness check response."""

    model_config = ConfigDict(extra="forbid")

    status: str = "ok"
    service: str = "orqestra-api"
    version: str = "0.1.0"


class ReadinessResponse(BaseModel):
    """Readiness check response verifying required dependencies."""

    model_config = ConfigDict(extra="forbid")

    status: str
    checks: dict[str, str]
