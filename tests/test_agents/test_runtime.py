"""Tests for AgentRuntime execution, limits, and failures."""

from __future__ import annotations

from typing import Any

from app.agents.context import AgentContext
from app.agents.lifecycle import AgentLifecycleState
from app.agents.permissions import AgentCapability, PermissionsManager
from app.agents.results import AgentResultStatus
from app.agents.runtime import AgentRuntime
from app.llm.base import LLMRequest, LLMResponse
from app.llm.exceptions import ProviderTimeoutError
from app.schemas.agent import AgentSpec, ExecutionLimits, RetryPolicy


class _MockProvider:
    def __init__(self, responses: list[LLMResponse | Exception]) -> None:
        self._responses = responses
        self.calls = 0

    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        item = self._responses[idx]
        if isinstance(item, Exception):
            raise item
        return item

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return self.generate(request)

    def get_metadata(self) -> dict[str, Any]:
        return {}


def _make_runtime(
    provider: _MockProvider,
    *,
    limits: ExecutionLimits | None = None,
    retries: int = 0,
    permissions: list[str] | None = None,
) -> AgentRuntime:
    spec = AgentSpec(
        id="a1",
        role="Specialist",
        objective="Generate output",
        task_id="t1",
        acceptance_criteria=["Output valid"],
        execution_limits=limits or ExecutionLimits(),
        retry_policy=RetryPolicy(max_retries=retries),
    )
    perms = PermissionsManager(
        "a1",
        permissions
        if permissions is not None
        else [AgentCapability.LLM_GENERATION.value, AgentCapability.STRUCTURED_OUTPUT.value],
    )
    return AgentRuntime(
        spec=spec,
        provider=provider,
        context=AgentContext(agent_id="a1", task_id="t1", objective="Generate output"),
        permissions=perms,
    )


def test_runtime_success_and_structured_output() -> None:
    runtime = _make_runtime(
        _MockProvider([LLMResponse(content='{"ok": true}', provider="mock", model="m1", structured_output={"ok": True})])
    )
    result = runtime.run_llm("hello", output_schema={"type": "object"})
    assert result.status == AgentResultStatus.SUCCEEDED
    assert result.structured_output == {"ok": True}
    assert runtime.state == AgentLifecycleState.COMPLETED


def test_runtime_invalid_structured_output_and_output_size_limit() -> None:
    rt1 = _make_runtime(_MockProvider([LLMResponse(content="not-json", provider="mock", model="m1")]))
    res1 = rt1.run_llm("hello", output_schema={"type": "object"})
    assert res1.status == AgentResultStatus.INVALID_STRUCTURED_OUTPUT
    assert rt1.state == AgentLifecycleState.FAILED

    rt2 = _make_runtime(
        _MockProvider([LLMResponse(content="x" * 100, provider="mock", model="m1")]),
        limits=ExecutionLimits(max_output_chars=10),
    )
    res2 = rt2.run_llm("hello")
    assert res2.status == AgentResultStatus.OUTPUT_VALIDATION_FAILURE


def test_runtime_timeout_and_terminated_rejection() -> None:
    rt = _make_runtime(_MockProvider([ProviderTimeoutError("timed out")]), retries=1)
    res = rt.run_llm("hello")
    assert res.status == AgentResultStatus.TIMEOUT
    assert rt.state == AgentLifecycleState.FAILED

    rt.terminate()
    res_term = rt.run_llm("hello")
    assert res_term.status == AgentResultStatus.TERMINATED
