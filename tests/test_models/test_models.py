"""Offline tests for Phase 4 — Catalog, CapabilityMatcher, Router, Fallback, Performance, Persistence."""

from __future__ import annotations

from typing import Any

import pytest

from app.agents.factory import AgentFactory
from app.core.exceptions import ValidationError
from app.llm.base import LLMRequest, LLMResponse
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.models.capability_matcher import CapabilityMatcher
from app.models.catalog import build_nvidia_candidate_catalog, register_nvidia_candidate_catalog
from app.models.fallback import FailureCategory, FallbackManager
from app.models.performance import ModelOutcome, ModelPerformanceTracker
from app.models.policies import TaskComplexity, classify_task_complexity, get_policy
from app.models.router import ModelRouter
from app.schemas.agent import AgentModelConfig, AgentSpec, ModelRequirements
from app.schemas.model import (
    AccessClassification,
    AvailabilityStatus,
    CapabilityLevel,
    CapabilityStatus,
    ModelCategory,
    ModelProfile,
)
from app.schemas.planning import TaskContract
from app.storage.sqlite import SQLiteStorage


class _DummyProvider:
    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(content="ok", provider="mock", model=request.model or "m1")

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return LLMResponse(
            content='{"ok": true}',
            provider="mock",
            model=request.model or "m1",
            structured_output={"ok": True},
        )

    def get_metadata(self) -> dict[str, Any]:
        return {}


def _build_verified_registry() -> ModelRegistry:
    reg = ModelRegistry()
    reg.register(
        ModelProfile(
            model_id="fast-free",
            provider="mock",
            display_name="Fast Free Model",
            category=ModelCategory.GENERAL_LLM,
            coding_capability=CapabilityLevel.MEDIUM,
            reasoning_capability=CapabilityLevel.MEDIUM,
            structured_output_support=True,
            tool_calling_support=False,
            context_window=16_000,
            access_classification=AccessClassification.FREE_ENDPOINT,
            availability_status=AvailabilityStatus.AVAILABLE,
            capabilities={"code_generation": CapabilityStatus.SUPPORTED_VERIFIED},
        )
    )
    reg.register(
        ModelProfile(
            model_id="quality-pro",
            provider="mock",
            display_name="Quality Pro Model",
            category=ModelCategory.CODING_LLM,
            coding_capability=CapabilityLevel.VERY_HIGH,
            reasoning_capability=CapabilityLevel.VERY_HIGH,
            structured_output_support=True,
            tool_calling_support=True,
            context_window=128_000,
            access_classification=AccessClassification.PAID_ENDPOINT,
            input_token_price=3.0,
            output_token_price=9.0,
            availability_status=AvailabilityStatus.AVAILABLE,
            capabilities={
                "code_generation": CapabilityStatus.SUPPORTED_VERIFIED,
                "planning": CapabilityStatus.SUPPORTED_VERIFIED,
            },
        )
    )
    reg.register(
        ModelProfile(
            model_id="embed-only",
            provider="mock",
            display_name="Embedding Model",
            category=ModelCategory.EMBEDDING,
            output_modalities=["embedding"],
            availability_status=AvailabilityStatus.AVAILABLE,
        )
    )
    reg.register(
        ModelProfile(
            model_id="unverified-model",
            provider="mock",
            display_name="Unverified Model",
            category=ModelCategory.GENERAL_LLM,
            availability_status=AvailabilityStatus.UNVERIFIED,
        )
    )
    return reg


def test_nvidia_candidate_catalog_marked_unverified() -> None:
    entries = build_nvidia_candidate_catalog()
    assert len(entries) >= 33
    assert all(e.availability_status == AvailabilityStatus.UNVERIFIED for e in entries)
    assert all(e.access_classification == AccessClassification.UNKNOWN for e in entries)
    assert all(e.context_window is None for e in entries)

    reg = ModelRegistry()
    count = register_nvidia_candidate_catalog(reg)
    assert count == len(entries)
    assert reg.get("nvidia", "bigcode/starcoder2-15b") is not None
    assert reg.get("nvidia", "nvidia/embed-qa-4").category == ModelCategory.EMBEDDING  # type: ignore[union-attr]


def test_capability_matcher_excludes_embedding_and_unknowns() -> None:
    reg = _build_verified_registry()
    matcher = CapabilityMatcher()
    res = matcher.match(
        reg.list_models(),
        requirements=ModelRequirements(requires_tool_calling=True, min_context_window=64_000),
    )
    assert [p.model_id for p in res.eligible] == ["quality-pro"]
    rejected_ids = {r.model_id for r in res.rejected}
    assert {"fast-free", "embed-only", "unverified-model"} == rejected_ids


def test_router_policies_and_no_eligible_model() -> None:
    reg = _build_verified_registry()
    tracker = ModelPerformanceTracker(min_observations=3)
    for _ in range(3):
        tracker.record(
            ModelOutcome(
                provider="mock",
                model_id="fast-free",
                success=True,
                quality_score=0.6,
                latency_ms=250.0,
            )
        )
        tracker.record(
            ModelOutcome(
                provider="mock",
                model_id="quality-pro",
                success=True,
                quality_score=0.95,
                latency_ms=4000.0,
            )
        )

    router = ModelRouter(reg, performance_tracker=tracker)

    q_res = router.select(policy="quality_first")
    assert q_res.selected is True
    assert q_res.model_id == "quality-pro"

    l_res = router.select(policy="latency_first")
    assert l_res.selected is True
    assert l_res.model_id == "fast-free"

    c_res = router.select(policy="cost_aware")
    assert c_res.selected is True
    assert c_res.model_id == "fast-free"

    r_res = router.select(policy="reliability_first")
    assert r_res.selected is True

    none_res = router.select(requirements=ModelRequirements(min_context_window=1_000_000))
    assert none_res.selected is False
    assert none_res.selected_model is None


def test_router_manual_override_and_invalid_override() -> None:
    reg = _build_verified_registry()
    router = ModelRouter(reg)

    ok = router.select(override_provider="mock", override_model_id="fast-free")
    assert ok.selected is True
    assert ok.override_applied is True
    assert ok.model_id == "fast-free"

    bad = router.select(override_provider="mock", override_model_id="nonexistent")
    assert bad.selected is False
    assert bad.override_applied is True

    incompat = router.select(
        override_provider="mock",
        override_model_id="fast-free",
        requirements=ModelRequirements(requires_tool_calling=True),
    )
    assert incompat.selected is False


def test_fallback_manager_retry_switch_and_abort() -> None:
    reg = _build_verified_registry()
    router = ModelRouter(reg)
    fm = FallbackManager(router, max_same_model_retries=1, max_fallback_switches=1)

    auth_abort = fm.handle_failure(
        provider="mock",
        model_id="quality-pro",
        failure_category=FailureCategory.AUTH_FAILURE.value,
    )
    assert auth_abort.action == "abort"

    retry = fm.handle_failure(
        provider="mock",
        model_id="quality-pro",
        failure_category=FailureCategory.RATE_LIMIT.value,
        attempts_on_current_model=1,
        retry_after_seconds=2.0,
    )
    assert retry.action == "retry_same_model"
    assert retry.retry_after_seconds == 2.0

    switch = fm.handle_failure(
        provider="mock",
        model_id="quality-pro",
        failure_category=FailureCategory.RATE_LIMIT.value,
        attempts_on_current_model=2,
        switches_used=0,
    )
    assert switch.action == "switch_model"
    assert switch.selected_model_id == "fast-free"

    no_fb = fm.handle_failure(
        provider="mock",
        model_id="quality-pro",
        failure_category=FailureCategory.TIMEOUT.value,
        attempts_on_current_model=2,
        requirements=ModelRequirements(requires_tool_calling=True),
    )
    assert no_fb.action == "abort"


def test_task_complexity_classification() -> None:
    simple = TaskContract(task_id="t1", objective="Small fix")
    assert classify_task_complexity(simple) == TaskComplexity.LOW

    complex_task = TaskContract(
        task_id="t2",
        objective="Major refactor",
        requirement_ids=["FR-1", "FR-2", "FR-3"],
        dependencies=["t0", "t1", "t1b"],
        expected_outputs=["a.py", "b.py"],
        acceptance_criteria=["AC1", "AC2"],
        requires_human_approval=True,
    )
    assert classify_task_complexity(complex_task) == TaskComplexity.CRITICAL


def test_agent_factory_with_model_router_and_persistence() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        providers = ProviderRegistry()
        providers.register(_DummyProvider())
        models = _build_verified_registry()
        router = ModelRouter(models, default_policy=get_policy("quality_first"))

        factory = AgentFactory(
            provider_registry=providers,
            model_registry=models,
            model_router=router,
            persistence=storage,
        )
        spec = AgentSpec(
            id="agent-routed-1",
            role="Dynamic Specialist",
            objective="Implement feature",
            task_id="t1",
            model_config_spec=AgentModelConfig(
                requirements=ModelRequirements(min_coding_capability=CapabilityLevel.HIGH)
            ),
        )
        runtime = factory.create(spec)
        assert runtime.spec.id == "agent-routed-1"
        assert runtime._resolved_model == "quality-pro"  # type: ignore[attr-defined]
        assert len(storage.list_routing_decisions("agent-routed-1")) == 1

        # Persistence round-trip for model profile
        storage.save_model_profile(models.get("mock", "fast-free"))
        assert storage.get_model_profile("mock", "fast-free") is not None

        # Incompatible manual override rejected
        bad_spec = AgentSpec(
            id="agent-bad",
            role="Specialist",
            objective="Obj",
            model_config_spec=AgentModelConfig(
                provider="mock",
                model_id="embed-only",
            ),
        )
        with pytest.raises(ValidationError):
            factory.create(bad_spec)
    finally:
        storage.close()
