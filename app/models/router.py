"""Deterministic, explainable ModelRouter."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from app.core.logging import get_logger
from app.llm.registry import ModelRegistry
from app.models.capability_matcher import (
    DEFAULT_GENERATION_CATEGORIES,
    CandidateEvaluation,
    CapabilityMatcher,
)
from app.models.performance import ModelPerformanceTracker
from app.models.policies import RoutingPolicy, TaskComplexity, get_policy
from app.models.scoring import ScoreBreakdown, score_candidate
from app.schemas.agent import ModelRequirements
from app.schemas.model import ModelCategory, ModelProfile

logger = get_logger("models.router")


class ModelSelectionResult(BaseModel):
    """Explainable outcome of a single routing decision."""

    model_config = ConfigDict(extra="forbid")

    selected: bool
    selected_model: ModelProfile | None = None
    provider: str | None = None
    model_id: str | None = None
    selection_reason: str
    policy_name: str
    policy_version: str
    complexity: TaskComplexity | None = None
    override_applied: bool = False
    capability_matches: list[str] = Field(default_factory=list)
    score_breakdown: ScoreBreakdown | None = None
    candidate_scores: dict[str, ScoreBreakdown] = Field(default_factory=dict)
    rejected_candidates: list[CandidateEvaluation] = Field(default_factory=list)
    selection_duration_ms: float = Field(default=0.0, ge=0.0)
    selected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ModelRouter:
    """Selects eligible models deterministically using capabilities, policies, and history."""

    def __init__(
        self,
        registry: ModelRegistry,
        *,
        matcher: CapabilityMatcher | None = None,
        performance_tracker: ModelPerformanceTracker | None = None,
        default_policy: RoutingPolicy | None = None,
        allow_manual_override: bool = True,
    ) -> None:
        self._registry = registry
        self._matcher = matcher or CapabilityMatcher()
        self._tracker = performance_tracker
        self._default_policy = default_policy or get_policy("balanced")
        self._allow_manual_override = allow_manual_override

    def select(
        self,
        *,
        requirements: ModelRequirements | None = None,
        allowed_categories: frozenset[ModelCategory] = DEFAULT_GENERATION_CATEGORIES,
        required_capabilities: list[str] | None = None,
        preferred_capabilities: list[str] | None = None,
        policy: RoutingPolicy | str | None = None,
        complexity: TaskComplexity | None = None,
        override_provider: str | None = None,
        override_model_id: str | None = None,
        task_category: str | None = None,
        request_id: str | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
        exclude_models: set[tuple[str, str]] | None = None,
    ) -> ModelSelectionResult:
        start = time.perf_counter()
        active_policy = (
            get_policy(policy)
            if isinstance(policy, str)
            else (policy or self._default_policy)
        )
        all_models = self._registry.list_models()
        excluded = {(p.lower(), m) for p, m in (exclude_models or set())}
        candidates = [
            m for m in all_models if (m.provider.lower(), m.model_id) not in excluded
        ]

        override_applied = False
        if override_provider or override_model_id:
            if not self._allow_manual_override:
                return ModelSelectionResult(
                    selected=False,
                    selection_reason="Manual model overrides are disabled by policy.",
                    policy_name=active_policy.name,
                    policy_version=active_policy.version,
                    complexity=complexity,
                    selection_duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            if not (override_provider and override_model_id):
                return ModelSelectionResult(
                    selected=False,
                    selection_reason="Both override_provider and override_model_id are required.",
                    policy_name=active_policy.name,
                    policy_version=active_policy.version,
                    complexity=complexity,
                    selection_duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            override_profile = self._registry.get(override_provider, override_model_id)
            if override_profile is None:
                return ModelSelectionResult(
                    selected=False,
                    selection_reason=(
                        f"Override model '{override_provider}:{override_model_id}' "
                        "is not registered in ModelRegistry."
                    ),
                    policy_name=active_policy.name,
                    policy_version=active_policy.version,
                    complexity=complexity,
                    override_applied=True,
                    selection_duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            candidates = [override_profile]
            override_applied = True

        match_result = self._matcher.match(
            candidates,
            requirements=requirements,
            allowed_categories=allowed_categories,
            required_capabilities=required_capabilities,
            preferred_capabilities=preferred_capabilities,
            allow_unverified_availability=active_policy.allow_unverified_availability,
            require_verified_capabilities=active_policy.require_verified_capabilities,
        )

        if not match_result.eligible:
            duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
            result = ModelSelectionResult(
                selected=False,
                selection_reason=(
                    "Override model failed hard eligibility checks."
                    if override_applied
                    else "No eligible models satisfied hard requirements."
                ),
                policy_name=active_policy.name,
                policy_version=active_policy.version,
                complexity=complexity,
                override_applied=override_applied,
                rejected_candidates=match_result.rejected,
                selection_duration_ms=duration_ms,
            )
            logger.warning(
                "Model routing found no eligible model (policy=%s, request_id=%s, task_id=%s)",
                active_policy.name,
                request_id,
                task_id,
                extra={
                    "event": "model_routing_no_eligible",
                    "request_id": request_id,
                    "error_category": "no_eligible_model",
                },
            )
            return result

        eval_map = {(e.provider.lower(), e.model_id): e for e in match_result.evaluations}
        scored: list[tuple[float, str, str, ModelProfile, ScoreBreakdown, list[str]]] = []
        candidate_scores: dict[str, ScoreBreakdown] = {}

        for profile in match_result.eligible:
            ev = eval_map[(profile.provider.lower(), profile.model_id)]
            stats = (
                self._tracker.get_stats(
                    profile.provider,
                    profile.model_id,
                    task_category=task_category,
                )
                if self._tracker is not None
                else None
            )
            breakdown = score_candidate(
                profile,
                capability_score=ev.capability_score,
                weights=active_policy.weights,
                stats=stats,
            )
            candidate_scores[profile.resolved_internal_id] = breakdown
            scored.append(
                (
                    breakdown.total_score,
                    profile.provider.lower(),
                    profile.model_id,
                    profile,
                    breakdown,
                    ev.matched_capabilities,
                )
            )

        # Deterministic tie-breaking: highest score, then alphabetical provider/model_id
        scored.sort(key=lambda item: (-item[0], item[1], item[2]))
        top_score, _, _, winner, winner_breakdown, winner_caps = scored[0]
        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
        reason = (
            f"Manual override '{winner.provider}:{winner.model_id}' passed hard checks."
            if override_applied
            else f"Selected '{winner.provider}:{winner.model_id}' with score {top_score} "
            f"under policy '{active_policy.name}'."
        )

        result = ModelSelectionResult(
            selected=True,
            selected_model=winner,
            provider=winner.provider,
            model_id=winner.model_id,
            selection_reason=reason,
            policy_name=active_policy.name,
            policy_version=active_policy.version,
            complexity=complexity,
            override_applied=override_applied,
            capability_matches=winner_caps,
            score_breakdown=winner_breakdown,
            candidate_scores=candidate_scores,
            rejected_candidates=match_result.rejected,
            selection_duration_ms=duration_ms,
        )
        logger.info(
            "Selected model %s:%s (policy=%s, score=%s, agent_id=%s)",
            winner.provider,
            winner.model_id,
            active_policy.name,
            top_score,
            agent_id,
            extra={"event": "model_selected", "request_id": request_id},
        )
        return result
