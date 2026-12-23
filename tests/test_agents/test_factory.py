"""Tests for AgentFactory creation, compatibility, lifecycle, and persistence."""

from __future__ import annotations

from typing import Any

import pytest

from app.agents.factory import AgentFactory
from app.agents.lifecycle import AgentLifecycleState
from app.agents.permissions import AgentCapability
from app.core.exceptions import ValidationError
from app.llm.base import LLMRequest, LLMResponse
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.schemas.agent import AgentModelConfig, AgentSpec, ModelRequirements
from app.schemas.model import CapabilityLevel, ModelProfile
from app.storage.sqlite import SQLiteStorage


class _MockProvider:
    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(content="ok", provider="mock", model="m1")

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return LLMResponse(content='{"ok": true}', provider="mock", model="m1", structured_output={"ok": True})

    def get_metadata(self) -> dict[str, Any]:
        return {}


def _setup_factory(storage: SQLiteStorage | None = None) -> AgentFactory:
    providers = ProviderRegistry()
    providers.register(_MockProvider())
    models = ModelRegistry()
    models.register(
        ModelProfile(
            model_id="m1",
            provider="mock",
            display_name="Mock Model",
            coding_capability=CapabilityLevel.HIGH,
            structured_output_support=True,
            context_window=8192,
        )
    )
    return AgentFactory(
        provider_registry=providers,
        model_registry=models,
        default_provider="mock",
        default_model="m1",
        persistence=storage,
    )


def test_factory_create_duplicate_terminate_recreate_with_persistence() -> None:
    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        factory = _setup_factory(storage=storage)
        spec = AgentSpec(
            id="agent-1",
            role="Dynamic Builder",
            objective="Build module",
            project_id="proj-1",
            task_id="t1",
            tool_permissions=[AgentCapability.LLM_GENERATION.value],
        )
        runtime = factory.create(spec)
        assert runtime.state == AgentLifecycleState.CREATED
        assert storage.get_agent_state("agent-1") == "CREATED"
        assert len(storage.list_lifecycle_events("agent-1")) == 1

        with pytest.raises(ValidationError, match="already exists"):
            factory.create(spec)

        factory.terminate("agent-1")
        assert factory.get_state("agent-1") == AgentLifecycleState.TERMINATED
        assert storage.get_agent_state("agent-1") == "TERMINATED"

        recreated = factory.recreate("agent-1")
        assert recreated.state == AgentLifecycleState.CREATED
    finally:
        storage.close()


def test_factory_rejects_unknown_and_incompatible_model() -> None:
    factory = _setup_factory()
    unknown_spec = AgentSpec(
        id="agent-x",
        role="Specialist",
        objective="Obj",
        model_config_spec=AgentModelConfig(provider="mock", model_id="missing"),
    )
    with pytest.raises(ValidationError, match="Unknown model"):
        factory.create(unknown_spec)

    incompat_spec = AgentSpec(
        id="agent-y",
        role="Specialist",
        objective="Obj",
        model_config_spec=AgentModelConfig(
            provider="mock",
            model_id="m1",
            requirements=ModelRequirements(requires_tool_calling=True),
        ),
    )
    with pytest.raises(ValidationError, match="tool_calling_support"):
        factory.create(incompat_spec)
