"""Controlled model fallback strategy preserving hard requirements."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.models.policies import RoutingPolicy
from app.models.router import ModelRouter, ModelSelectionResult
from app.schemas.agent import ModelRequirements


class FailureCategory(str, Enum):
    """Normalized failure categories for retry vs fallback decisions."""

    AUTH_FAILURE = "provider_auth_error"
    MODEL_UNAVAILABLE = "model_unavailable"
    ENDPOINT_UNAVAILABLE = "endpoint_unavailable"
    RATE_LIMIT = "provider_rate_limit"
    TIMEOUT = "provider_timeout"
    NETWORK_FAILURE = "provider_network_error"
    PROVIDER_ERROR = "provider_error"
    INVALID_RESPONSE = "invalid_response"
    STRUCTURED_OUTPUT_FAILURE = "invalid_structured_output"
    CONTEXT_LENGTH_FAILURE = "context_length_exceeded"


# Failures that should NOT be retried blindly on the same model.
NON_RETRYABLE_FAILURES: frozenset[str] = frozenset(
    {
        FailureCategory.AUTH_FAILURE.value,
        FailureCategory.CONTEXT_LENGTH_FAILURE.value,
    }
)

# Failures eligible for retry on the same model first.
RETRYABLE_SAME_MODEL_FAILURES: frozenset[str] = frozenset(
    {
        FailureCategory.RATE_LIMIT.value,
        FailureCategory.TIMEOUT.value,
        FailureCategory.NETWORK_FAILURE.value,
    }
)


class FallbackDecision(BaseModel):
    """Explicit, auditable retry/fallback decision."""

    model_config = ConfigDict(extra="forbid")

    action: str  # "retry_same_model" | "switch_model" | "abort"
    reason: str
    failure_category: str
    original_provider: str
    original_model_id: str
    selected_provider: str | None = None
    selected_model_id: str | None = None
    retry_after_seconds: float | None = None
    fallback_result: ModelSelectionResult | None = None
    decided_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class FallbackManager:
    """Decides between same-model retry, compliant fallback switch, or abort."""

    def __init__(
        self,
        router: ModelRouter,
        *,
        max_same_model_retries: int = 1,
        max_fallback_switches: int = 2,
    ) -> None:
        self._router = router
        self._max_same_model_retries = max(0, max_same_model_retries)
        self._max_fallback_switches = max(0, max_fallback_switches)
        self._history: list[FallbackDecision] = []

    @property
    def history(self) -> list[FallbackDecision]:
        return list(self._history)

    def handle_failure(
        self,
        *,
        provider: str,
        model_id: str,
        failure_category: str,
        attempts_on_current_model: int = 1,
        switches_used: int = 0,
        excluded_models: set[tuple[str, str]] | None = None,
        requirements: ModelRequirements | None = None,
        policy: RoutingPolicy | str | None = None,
        retry_after_seconds: float | None = None,
    ) -> FallbackDecision:
        category = failure_category.strip().lower()

        if category in NON_RETRYABLE_FAILURES:
            decision = FallbackDecision(
                action="abort",
                reason=f"Non-retryable failure '{category}'; refusing blind retry or silent switch.",
                failure_category=category,
                original_provider=provider,
                original_model_id=model_id,
            )
            self._history.append(decision)
            return decision

        if (
            category in RETRYABLE_SAME_MODEL_FAILURES
            and attempts_on_current_model <= self._max_same_model_retries
        ):
            decision = FallbackDecision(
                action="retry_same_model",
                reason=(
                    f"Transient failure '{category}' eligible for retry on "
                    f"'{provider}:{model_id}'."
                ),
                failure_category=category,
                original_provider=provider,
                original_model_id=model_id,
                selected_provider=provider,
                selected_model_id=model_id,
                retry_after_seconds=retry_after_seconds,
            )
            self._history.append(decision)
            return decision

        if switches_used >= self._max_fallback_switches:
            decision = FallbackDecision(
                action="abort",
                reason=f"Fallback switch limit ({self._max_fallback_switches}) exhausted.",
                failure_category=category,
                original_provider=provider,
                original_model_id=model_id,
            )
            self._history.append(decision)
            return decision

        exclude = set(excluded_models or set())
        exclude.add((provider.lower(), model_id))
        selection = self._router.select(
            requirements=requirements,
            policy=policy,
            exclude_models=exclude,
        )
        if not selection.selected or selection.provider is None or selection.model_id is None:
            decision = FallbackDecision(
                action="abort",
                reason=(
                    f"No eligible fallback model satisfied hard requirements after '{category}'."
                ),
                failure_category=category,
                original_provider=provider,
                original_model_id=model_id,
                fallback_result=selection,
            )
            self._history.append(decision)
            return decision

        decision = FallbackDecision(
            action="switch_model",
            reason=(
                f"Switching from '{provider}:{model_id}' to "
                f"'{selection.provider}:{selection.model_id}' after '{category}'."
            ),
            failure_category=category,
            original_provider=provider,
            original_model_id=model_id,
            selected_provider=selection.provider,
            selected_model_id=selection.model_id,
            fallback_result=selection,
        )
        self._history.append(decision)
        return decision
