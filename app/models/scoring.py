"""Deterministic, normalized scoring for eligible model candidates."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.models.performance import ModelPerformanceStats
from app.models.policies import ScoreWeights
from app.schemas.model import AccessClassification, CapabilityLevel, ModelProfile

_LEVEL_QUALITY: dict[CapabilityLevel, float] = {
    CapabilityLevel.UNKNOWN: 0.0,
    CapabilityLevel.LOW: 0.25,
    CapabilityLevel.MEDIUM: 0.50,
    CapabilityLevel.HIGH: 0.75,
    CapabilityLevel.VERY_HIGH: 1.0,
}


class ScoreBreakdown(BaseModel):
    """Transparent component scores for a single candidate model."""

    model_config = ConfigDict(extra="forbid")

    quality_score: float = Field(ge=0.0, le=1.0)
    capability_score: float = Field(ge=0.0, le=1.0)
    reliability_score: float = Field(ge=0.0, le=1.0)
    latency_score: float = Field(ge=0.0, le=1.0)
    cost_score: float = Field(ge=0.0, le=1.0)
    total_score: float = Field(ge=0.0, le=1.0)
    used_historical_data: bool = False


def _latency_to_score(avg_latency_ms: float | None) -> float:
    """Map latency in ms to [0, 1]; unknown receives a conservative neutral 0.3."""
    if avg_latency_ms is None:
        return 0.3
    if avg_latency_ms <= 500:
        return 1.0
    if avg_latency_ms <= 2_000:
        return 0.8
    if avg_latency_ms <= 5_000:
        return 0.5
    if avg_latency_ms <= 15_000:
        return 0.25
    return 0.1


def _cost_to_score(profile: ModelProfile) -> float:
    """Map verified pricing/access classification to [0, 1]; unknown gets 0.25."""
    if profile.access_classification == AccessClassification.FREE_ENDPOINT:
        return 1.0
    if profile.access_classification == AccessClassification.LOCAL:
        return 0.95
    if profile.access_classification == AccessClassification.TRIAL_ENDPOINT:
        return 0.8
    if profile.input_token_price is not None and profile.output_token_price is not None:
        combined = profile.input_token_price + profile.output_token_price
        if combined == 0:
            return 1.0
        if combined <= 1.0:
            return 0.8
        if combined <= 5.0:
            return 0.5
        return 0.2
    return 0.25


def score_candidate(
    profile: ModelProfile,
    *,
    capability_score: float,
    weights: ScoreWeights,
    stats: ModelPerformanceStats | None = None,
) -> ScoreBreakdown:
    """Compute a deterministic weighted score for an eligible candidate.

    Missing historical performance NEVER defaults to 1.0 (perfect).
    """
    use_history = stats is not None and stats.sufficient_data

    # Quality: prefer sufficient historical quality, else verified profile levels (unknown -> 0.0)
    if use_history and stats is not None and stats.avg_quality_score is not None:
        quality = stats.avg_quality_score
    else:
        levels = [
            _LEVEL_QUALITY[profile.coding_capability],
            _LEVEL_QUALITY[profile.reasoning_capability],
        ]
        quality = round(sum(levels) / len(levels), 4)

    # Reliability: only trusted when sufficient observations exist; else conservative 0.4
    if use_history and stats is not None and stats.success_rate is not None:
        reliability = stats.success_rate
    else:
        reliability = 0.4

    # Latency: only trusted when sufficient observations exist
    avg_latency = stats.avg_latency_ms if use_history and stats is not None else None
    latency = _latency_to_score(avg_latency)

    cost = _cost_to_score(profile)

    weight_sum = (
        weights.quality_weight
        + weights.capability_weight
        + weights.reliability_weight
        + weights.latency_weight
        + weights.cost_weight
    )
    if weight_sum <= 0:
        total = 0.0
    else:
        raw_total = (
            weights.quality_weight * quality
            + weights.capability_weight * capability_score
            + weights.reliability_weight * reliability
            + weights.latency_weight * latency
            + weights.cost_weight * cost
        )
        total = round(raw_total / weight_sum, 4)

    return ScoreBreakdown(
        quality_score=round(quality, 4),
        capability_score=round(capability_score, 4),
        reliability_score=round(reliability, 4),
        latency_score=round(latency, 4),
        cost_score=round(cost, 4),
        total_score=total,
        used_historical_data=use_history,
    )
