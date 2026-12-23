"""Aggregate benchmark metric calculations (never fabricates missing values)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict


class BenchmarkMetrics(BaseModel):
    """Measured metrics across a benchmark run."""

    model_config = ConfigDict(extra="forbid")

    total_cases: int = 0
    passed_cases: int = 0
    failed_cases: int = 0
    success_rate: float = 0.0
    avg_quality_score: float = 0.0
    json_validity_rate: float | None = None
    avg_latency_ms: float | None = None
    total_prompt_tokens: int | None = None
    total_completion_tokens: int | None = None
    estimated_cost: float | None = None
