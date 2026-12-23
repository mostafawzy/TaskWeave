"""Phase 4 — Model Intelligence, Catalog, Routing, Fallback, and Performance."""

from app.models.capability_matcher import (
    DEFAULT_GENERATION_CATEGORIES,
    CandidateEvaluation,
    CapabilityMatchResult,
    CapabilityMatcher,
)
from app.models.catalog import (
    build_nvidia_candidate_catalog,
    register_nvidia_candidate_catalog,
)
from app.models.fallback import (
    FailureCategory,
    FallbackDecision,
    FallbackManager,
)
from app.models.performance import (
    ModelOutcome,
    ModelPerformanceStats,
    ModelPerformanceTracker,
)
from app.models.policies import (
    BUILTIN_POLICIES,
    RoutingPolicy,
    ScoreWeights,
    TaskComplexity,
    classify_task_complexity,
    get_policy,
)
from app.models.registry import ModelRegistry
from app.models.router import ModelRouter, ModelSelectionResult
from app.models.scoring import ScoreBreakdown, score_candidate

__all__ = [
    "BUILTIN_POLICIES",
    "CandidateEvaluation",
    "CapabilityMatchResult",
    "CapabilityMatcher",
    "DEFAULT_GENERATION_CATEGORIES",
    "FailureCategory",
    "FallbackDecision",
    "FallbackManager",
    "ModelOutcome",
    "ModelPerformanceStats",
    "ModelPerformanceTracker",
    "ModelRegistry",
    "ModelRouter",
    "ModelSelectionResult",
    "RoutingPolicy",
    "ScoreBreakdown",
    "ScoreWeights",
    "TaskComplexity",
    "build_nvidia_candidate_catalog",
    "classify_task_complexity",
    "get_policy",
    "register_nvidia_candidate_catalog",
    "score_candidate",
]
