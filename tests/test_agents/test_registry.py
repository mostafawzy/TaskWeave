"""Tests for AgentRegistry."""

from __future__ import annotations

from typing import Any

import pytest

from app.agents.context import AgentContext
from app.agents.permissions import PermissionsManager
from app.agents.registry import AgentRegistry
from app.agents.runtime import AgentRuntime
from app.core.exceptions import ValidationError
from app.llm.base import LLMRequest, LLMResponse
from app.schemas.agent import AgentSpec


class _DummyProvider:
    @property
    def provider_id(self) -> str:
        return "dummy"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(content="ok", provider="dummy", model="m1")

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return LLMResponse(content='{"ok": true}', provider="dummy", model="m1", structured_output={"ok": True})

    def get_metadata(self) -> dict[str, Any]:
        return {}


def test_registry_register_duplicate_and_remove() -> None:
    spec = AgentSpec(id="a1", role="Specialist", objective="Obj")
    runtime = AgentRuntime(
        spec=spec,
        provider=_DummyProvider(),
        context=AgentContext(agent_id="a1", objective="Obj"),
        permissions=PermissionsManager("a1", ["llm_generation"]),
    )
    reg = AgentRegistry()
    reg.register(runtime)
    assert reg.get("a1") is runtime
    assert len(reg.list_agents()) == 1
    with pytest.raises(ValidationError, match="Duplicate agent runtime ID"):
        reg.register(runtime)
    assert reg.remove("a1") is True
    assert reg.get("a1") is None
