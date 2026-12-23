"""Lightweight runtime performance tracking for model observations."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field


class ModelOutcome(BaseModel):
    """Single runtime observation of a model invocation."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model_id: str
    task_category: str = "general"
    complexity: str = "MEDIUM"
    success: bool
    quality_score: float | None = Field(default=None, ge=0.0, le=1.0)
    latency_ms: float | None = Field(default=None, ge=0.0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    error_category: str | None = None
    fallback_used: bool = False
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ModelPerformanceStats(BaseModel):
    """Aggregated runtime statistics (only trusted when observations >= threshold)."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model_id: str
    observations: int = 0
    success_rate: float | None = None
    avg_quality_score: float | None = None
    avg_latency_ms: float | None = None
    fallback_rate: float | None = None
    sufficient_data: bool = False


class ModelPerformanceTracker:
    """Tracks model outcomes separately from static metadata and benchmarks."""

    def __init__(self, min_observations: int = 5) -> None:
        self._min_observations = max(1, min_observations)
        self._outcomes: list[ModelOutcome] = []

    @property
    def min_observations(self) -> int:
        return self._min_observations

    def record(self, outcome: ModelOutcome) -> None:
        self._outcomes.append(outcome)

    def get_stats(
        self,
        provider: str,
        model_id: str,
        *,
        task_category: str | None = None,
    ) -> ModelPerformanceStats:
        p_norm = provider.strip().lower()
        m_norm = model_id.strip()
        matches = [
            o
            for o in self._outcomes
            if o.provider.strip().lower() == p_norm
            and o.model_id.strip() == m_norm
            and (task_category is None or o.task_category == task_category)
        ]
        count = len(matches)
        if count == 0:
            return ModelPerformanceStats(
                provider=provider,
                model_id=model_id,
                observations=0,
                sufficient_data=False,
            )

        successes = sum(1 for o in matches if o.success)
        fallbacks = sum(1 for o in matches if o.fallback_used)
        qualities = [o.quality_score for o in matches if o.quality_score is not None]
        latencies = [o.latency_ms for o in matches if o.latency_ms is not None]

        return ModelPerformanceStats(
            provider=provider,
            model_id=model_id,
            observations=count,
            success_rate=round(successes / count, 4),
            avg_quality_score=round(sum(qualities) / len(qualities), 4) if qualities else None,
            avg_latency_ms=round(sum(latencies) / len(latencies), 2) if latencies else None,
            fallback_rate=round(fallbacks / count, 4),
            sufficient_data=count >= self._min_observations,
        )

    def list_outcomes(self) -> list[ModelOutcome]:
        return list(self._outcomes)
