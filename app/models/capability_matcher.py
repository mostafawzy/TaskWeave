"""Hard eligibility filtering and soft preference matching for models."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.agent import ModelRequirements
from app.schemas.model import (
    AvailabilityStatus,
    CapabilityLevel,
    CapabilityStatus,
    ModelCategory,
    ModelProfile,
)

_LEVEL_RANK: dict[CapabilityLevel, int] = {
    CapabilityLevel.UNKNOWN: -1,
    CapabilityLevel.LOW: 1,
    CapabilityLevel.MEDIUM: 2,
    CapabilityLevel.HIGH: 3,
    CapabilityLevel.VERY_HIGH: 4,
}

# Categories allowed for general/coding/reasoning agent text generation tasks.
DEFAULT_GENERATION_CATEGORIES: frozenset[ModelCategory] = frozenset(
    {
        ModelCategory.GENERAL_LLM,
        ModelCategory.REASONING_LLM,
        ModelCategory.CODING_LLM,
        ModelCategory.MULTIMODAL_LLM,
    }
)


class CandidateEvaluation(BaseModel):
    """Evaluation outcome for a single candidate model."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model_id: str
    eligible: bool
    exclusion_reasons: list[str] = Field(default_factory=list)
    matched_capabilities: list[str] = Field(default_factory=list)
    capability_score: float = Field(default=0.0, ge=0.0, le=1.0)


class CapabilityMatchResult(BaseModel):
    """Aggregate result of matching requirements against candidate profiles."""

    model_config = ConfigDict(extra="forbid")

    eligible: list[ModelProfile] = Field(default_factory=list)
    evaluations: list[CandidateEvaluation] = Field(default_factory=list)

    @property
    def rejected(self) -> list[CandidateEvaluation]:
        return [e for e in self.evaluations if not e.eligible]


class CapabilityMatcher:
    """Filters models by hard requirements and scores soft capability preferences."""

    def match(
        self,
        candidates: list[ModelProfile],
        *,
        requirements: ModelRequirements | None = None,
        allowed_categories: frozenset[ModelCategory] = DEFAULT_GENERATION_CATEGORIES,
        required_capabilities: list[str] | None = None,
        preferred_capabilities: list[str] | None = None,
        allow_unverified_availability: bool = False,
        require_verified_capabilities: bool = True,
    ) -> CapabilityMatchResult:
        reqs = requirements or ModelRequirements()
        eligible: list[ModelProfile] = []
        evaluations: list[CandidateEvaluation] = []
        req_caps = [c.strip().lower() for c in (required_capabilities or []) if c.strip()]
        pref_caps = [c.strip().lower() for c in (preferred_capabilities or []) if c.strip()]

        for profile in candidates:
            reasons: list[str] = []
            matched: list[str] = []

            # 1. Category compatibility check
            if profile.category not in allowed_categories:
                reasons.append(
                    f"Incompatible category '{profile.category.value}' "
                    f"(allowed: {sorted(c.value for c in allowed_categories)})."
                )

            # 2. Availability check
            if allow_unverified_availability:
                if profile.availability_status in (
                    AvailabilityStatus.UNAVAILABLE,
                ):
                    reasons.append(
                        f"Model availability status is '{profile.availability_status.value}'."
                    )
            else:
                if profile.availability_status != AvailabilityStatus.AVAILABLE:
                    reasons.append(
                        f"Model availability is '{profile.availability_status.value}' (requires AVAILABLE)."
                    )

            # 3. Hard requirements (unknown is NEVER treated as supported)
            if reqs.requires_structured_output:
                if profile.structured_output_support is not True:
                    reasons.append("Missing verified structured_output_support.")
                else:
                    matched.append("structured_output")

            if reqs.requires_tool_calling:
                if profile.tool_calling_support is not True:
                    reasons.append("Missing verified tool_calling_support.")
                else:
                    matched.append("tool_calling")

            if reqs.min_context_window is not None:
                if (
                    profile.context_window is None
                    or profile.context_window < reqs.min_context_window
                ):
                    reasons.append(
                        f"Context window ({profile.context_window}) < required ({reqs.min_context_window})."
                    )
                else:
                    matched.append("context_window")

            if reqs.min_coding_capability is not None:
                if _LEVEL_RANK[profile.coding_capability] < _LEVEL_RANK[reqs.min_coding_capability]:
                    reasons.append(
                        f"Coding capability ({profile.coding_capability.value}) < "
                        f"required ({reqs.min_coding_capability.value})."
                    )
                else:
                    matched.append("coding_capability")

            if reqs.min_reasoning_capability is not None:
                if (
                    _LEVEL_RANK[profile.reasoning_capability]
                    < _LEVEL_RANK[reqs.min_reasoning_capability]
                ):
                    reasons.append(
                        f"Reasoning capability ({profile.reasoning_capability.value}) < "
                        f"required ({reqs.min_reasoning_capability.value})."
                    )
                else:
                    matched.append("reasoning_capability")

            # 4. Explicit taxonomy hard capabilities
            accepted_statuses = (
                {CapabilityStatus.SUPPORTED_VERIFIED}
                if require_verified_capabilities
                else {CapabilityStatus.SUPPORTED_VERIFIED, CapabilityStatus.SUPPORTED_UNVERIFIED}
            )
            for cap in req_caps:
                status = profile.capabilities.get(cap, CapabilityStatus.UNKNOWN)
                if status not in accepted_statuses:
                    reasons.append(f"Capability '{cap}' status is '{status.value}'.")
                else:
                    matched.append(cap)

            # 5. Soft preference scoring
            cap_score_parts: list[float] = []
            if pref_caps:
                for cap in pref_caps:
                    status = profile.capabilities.get(cap, CapabilityStatus.UNKNOWN)
                    if status == CapabilityStatus.SUPPORTED_VERIFIED:
                        cap_score_parts.append(1.0)
                        matched.append(f"pref:{cap}")
                    elif status == CapabilityStatus.SUPPORTED_UNVERIFIED:
                        cap_score_parts.append(0.5)
                    else:
                        cap_score_parts.append(0.0)
            else:
                # Neutral baseline from verified qualitative levels (unknown -> 0.0)
                if profile.coding_capability != CapabilityLevel.UNKNOWN:
                    cap_score_parts.append(_LEVEL_RANK[profile.coding_capability] / 4.0)
                if profile.reasoning_capability != CapabilityLevel.UNKNOWN:
                    cap_score_parts.append(_LEVEL_RANK[profile.reasoning_capability] / 4.0)

            capability_score = (
                round(sum(cap_score_parts) / len(cap_score_parts), 4)
                if cap_score_parts
                else 0.0
            )

            is_eligible = len(reasons) == 0
            if is_eligible:
                eligible.append(profile)
            evaluations.append(
                CandidateEvaluation(
                    provider=profile.provider,
                    model_id=profile.model_id,
                    eligible=is_eligible,
                    exclusion_reasons=reasons,
                    matched_capabilities=matched,
                    capability_score=capability_score,
                )
            )

        return CapabilityMatchResult(eligible=eligible, evaluations=evaluations)
