"""Normalized structured result contract for runtime agent execution."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import TokenUsage
from app.schemas.execution import ArtifactReference


class AgentResultStatus(str, Enum):
    """Distinct result statuses for an agent execution attempt."""

    SUCCEEDED = "SUCCEEDED"
    INVALID_STRUCTURED_OUTPUT = "INVALID_STRUCTURED_OUTPUT"
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    RUNTIME_FAILURE = "RUNTIME_FAILURE"
    OUTPUT_VALIDATION_FAILURE = "OUTPUT_VALIDATION_FAILURE"
    TIMEOUT = "TIMEOUT"
    TERMINATED = "TERMINATED"


class AgentResult(BaseModel):
    """Normalized outcome returned by `AgentRuntime`.

    Note: A SUCCEEDED status indicates valid LLM output generation only;
    actual code correctness verification belongs to the future Validation Engine.
    """

    model_config = ConfigDict(extra="forbid")

    agent_id: str
    task_id: str | None = None
    status: AgentResultStatus
    content: str = ""
    structured_output: dict[str, Any] | None = None
    artifacts: list[ArtifactReference] = Field(default_factory=list)
    acceptance_criteria_assessment: dict[str, str] = Field(default_factory=dict)
    provider: str | None = None
    model: str | None = None
    token_usage: TokenUsage | None = None
    latency_ms: float | None = Field(default=None, ge=0.0)
    limit_enforcement: dict[str, str] = Field(
        default_factory=dict,
        description="Maps limit names to who enforces them (runtime | provider | configured).",
    )
    error_category: str | None = None
    error_message: str | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
