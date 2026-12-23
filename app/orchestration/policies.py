"""Configurable policies for Phase 5 DAG orchestration."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class DAGFailurePolicy(str, Enum):
    """Policy governing how the DAG reacts when a task exhausts retries and fails."""

    FAIL_FAST = "fail_fast"
    CONTINUE_INDEPENDENT = "continue_independent"
    BOUNDED_RETRY = "bounded_retry"


class TaskRetryPolicy(BaseModel):
    """Task-level retry policy applied by the OrchestrationEngine."""

    model_config = ConfigDict(extra="forbid")

    max_retries: int = Field(default=1, ge=0, le=5)
    backoff_seconds: float = Field(default=0.0, ge=0.0, le=60.0)
    retryable_error_categories: frozenset[str] = Field(
        default_factory=lambda: frozenset(
            {
                "provider_timeout",
                "provider_rate_limit",
                "provider_network_error",
            }
        )
    )


class CancellationPolicy(BaseModel):
    """Policy governing cancellation behavior for running executions."""

    model_config = ConfigDict(extra="forbid")

    cancel_pending_tasks: bool = True
    await_in_flight_cancellation: bool = True
    grace_period_seconds: float = Field(default=5.0, ge=0.0)


class OrchestrationPolicy(BaseModel):
    """Top-level orchestration policy combining concurrency, failure, retry, and cancel."""

    model_config = ConfigDict(extra="forbid")

    max_concurrent_tasks: int = Field(default=4, ge=1, le=64)
    failure_policy: DAGFailurePolicy = Field(default=DAGFailurePolicy.CONTINUE_INDEPENDENT)
    retry_policy: TaskRetryPolicy = Field(default_factory=TaskRetryPolicy)
    cancellation_policy: CancellationPolicy = Field(default_factory=CancellationPolicy)
    allow_fallback_switch: bool = Field(
        default=False,
        description="Explicit opt-in required before switching models on failure.",
    )
