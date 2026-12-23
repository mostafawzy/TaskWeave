"""Routing policies, score weights, and deterministic task complexity classification."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.planning import TaskContract


class TaskComplexity(str, Enum):
    """Normalized task complexity classification."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ScoreWeights(BaseModel):
    """Normalized weights applied when scoring eligible model candidates."""

    model_config = ConfigDict(extra="forbid")

    quality_weight: float = Field(default=0.30, ge=0.0)
    capability_weight: float = Field(default=0.25, ge=0.0)
    reliability_weight: float = Field(default=0.20, ge=0.0)
    latency_weight: float = Field(default=0.15, ge=0.0)
    cost_weight: float = Field(default=0.10, ge=0.0)


class RoutingPolicy(BaseModel):
    """Configurable routing policy (never maps roles directly to model IDs)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1)
    version: str = Field(default="1.0")
    weights: ScoreWeights = Field(default_factory=ScoreWeights)
    allow_unverified_availability: bool = Field(
        default=False,
        description="If False, only AVAILABLE models pass hard eligibility filtering.",
    )
    require_verified_capabilities: bool = Field(default=True)
    min_observations_for_history: int = Field(default=5, ge=1)


BUILTIN_POLICIES: dict[str, RoutingPolicy] = {
    "balanced": RoutingPolicy(
        name="balanced",
        weights=ScoreWeights(
            quality_weight=0.25,
            capability_weight=0.25,
            reliability_weight=0.20,
            latency_weight=0.15,
            cost_weight=0.15,
        ),
    ),
    "quality_first": RoutingPolicy(
        name="quality_first",
        weights=ScoreWeights(
            quality_weight=0.45,
            capability_weight=0.30,
            reliability_weight=0.15,
            latency_weight=0.05,
            cost_weight=0.05,
        ),
    ),
    "latency_first": RoutingPolicy(
        name="latency_first",
        weights=ScoreWeights(
            quality_weight=0.15,
            capability_weight=0.15,
            reliability_weight=0.20,
            latency_weight=0.45,
            cost_weight=0.05,
        ),
    ),
    "cost_aware": RoutingPolicy(
        name="cost_aware",
        weights=ScoreWeights(
            quality_weight=0.20,
            capability_weight=0.20,
            reliability_weight=0.15,
            latency_weight=0.10,
            cost_weight=0.35,
        ),
    ),
    "reliability_first": RoutingPolicy(
        name="reliability_first",
        weights=ScoreWeights(
            quality_weight=0.20,
            capability_weight=0.20,
            reliability_weight=0.45,
            latency_weight=0.10,
            cost_weight=0.05,
        ),
    ),
}


def get_policy(name: str) -> RoutingPolicy:
    """Retrieve a built-in routing policy by name."""
    key = name.strip().lower()
    if key not in BUILTIN_POLICIES:
        raise ValueError(
            f"Unknown routing policy '{name}'. Available: {sorted(BUILTIN_POLICIES.keys())}"
        )
    return BUILTIN_POLICIES[key].model_copy(deep=True)


def classify_task_complexity(
    contract: TaskContract,
    *,
    estimated_context_chars: int = 0,
) -> TaskComplexity:
    """Deterministically classify task complexity without calling an LLM."""
    score = 0
    score += min(3, len(contract.requirement_ids))
    score += min(3, len(contract.dependencies))
    score += min(2, len(contract.expected_outputs))
    score += min(2, len(contract.acceptance_criteria))
    if contract.requires_human_approval:
        score += 2
    if estimated_context_chars > 20_000:
        score += 2
    elif estimated_context_chars > 8_000:
        score += 1

    if score >= 9:
        return TaskComplexity.CRITICAL
    if score >= 6:
        return TaskComplexity.HIGH
    if score >= 3:
        return TaskComplexity.MEDIUM
    return TaskComplexity.LOW
