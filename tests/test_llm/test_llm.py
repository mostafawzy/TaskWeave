"""LLM provider abstraction, registry, and NVIDIA NIM adapter tests."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.config.settings import LLMSettings, NvidiaSettings
from app.llm.base import LLMMessage, LLMProvider, LLMRequest, LLMResponse
from app.llm.exceptions import (
    ProviderAuthenticationError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    UnknownProviderError,
)
from app.llm.providers.nvidia import NvidiaNIMProvider
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.schemas.model import ModelProfile


class _MockProvider:
    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            content="mock reply",
            provider="mock",
            model=request.model or "mock-model",
        )

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return LLMResponse(
            content='{"ok": true}',
            provider="mock",
            model=request.model or "mock-model",
            structured_output={"ok": True},
        )

    def get_metadata(self) -> dict[str, Any]:
        return {"provider": "mock", "configured": True}


def test_provider_registry_and_unknown_provider() -> None:
    registry = ProviderRegistry()
    mock = _MockProvider()
    assert isinstance(mock, LLMProvider)

    registry.register(mock)
    assert registry.get("mock").provider_id == "mock"
    assert registry.is_configured("mock") is True

    with pytest.raises(UnknownProviderError):
        registry.get("does-not-exist")


def test_model_registry_crud() -> None:
    registry = ModelRegistry()
    profile = ModelProfile(
        model_id="meta/llama-3.1-8b-instruct",
        provider="nvidia",
        display_name="Llama 3.1 8B Instruct",
    )
    registry.register(profile)
    assert registry.get("nvidia", "meta/llama-3.1-8b-instruct") == profile
    assert len(registry.list_models(provider="nvidia")) == 1
    assert registry.remove("nvidia", "meta/llama-3.1-8b-instruct") is True
    assert registry.get("nvidia", "meta/llama-3.1-8b-instruct") is None


def test_nvidia_not_configured_raises() -> None:
    provider = NvidiaNIMProvider(nvidia_settings=NvidiaSettings(_env_file=None))
    assert provider.is_configured() is False
    request = LLMRequest(messages=[LLMMessage(role="user", content="ping")])
    with pytest.raises(ProviderNotConfiguredError):
        provider.generate(request)


def _configured_nvidia(transport: httpx.MockTransport, max_retries: int = 0) -> NvidiaNIMProvider:
    settings = NvidiaSettings(
        _env_file=None,
        nvidia_api_key="nvapi-test-key-123456",
        nvidia_base_url="https://integrate.api.nvidia.com/v1",
        nvidia_model="test/model",
    )
    llm_settings = LLMSettings(_env_file=None, llm_timeout=5.0, llm_max_retries=max_retries)
    return NvidiaNIMProvider(
        nvidia_settings=settings,
        llm_settings=llm_settings,
        client=httpx.Client(transport=transport),
    )


def test_nvidia_normalized_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "req-123",
                "object": "chat.completion",
                "created": 1234567890,
                "model": "test/model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "Hello!"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 2,
                    "total_tokens": 7,
                },
            },
        )

    provider = _configured_nvidia(httpx.MockTransport(handler))
    resp = provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))
    assert resp.content == "Hello!"
    assert resp.provider == "nvidia"
    assert resp.model == "test/model"
    assert resp.request_id == "req-123"
    assert resp.usage is not None and resp.usage.total_tokens == 7
    assert resp.finish_reason == "stop"


def test_nvidia_structured_output() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "req-struct",
                "model": "test/model",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": json.dumps({"answer": 42})},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    provider = _configured_nvidia(httpx.MockTransport(handler))
    resp = provider.generate_structured(
        LLMRequest(messages=[LLMMessage(role="user", content="Give JSON")]),
        schema={"type": "object", "properties": {"answer": {"type": "integer"}}},
    )
    assert resp.structured_output == {"answer": 42}


def test_nvidia_auth_error_classification() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized")

    provider = _configured_nvidia(httpx.MockTransport(handler))
    with pytest.raises(ProviderAuthenticationError):
        provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))


def test_nvidia_rate_limit_error_classification() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="Too Many Requests")

    provider = _configured_nvidia(httpx.MockTransport(handler), max_retries=1)
    with pytest.raises(ProviderRateLimitError):
        provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))


def test_nvidia_timeout_handling() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("Request timed out")

    provider = _configured_nvidia(httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(ProviderTimeoutError):
        provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))


def test_nvidia_invalid_json_response_classified() -> None:
    from app.llm.exceptions import ProviderError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json-body")

    provider = _configured_nvidia(httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match="invalid JSON"):
        provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))


def test_nvidia_network_error_classification() -> None:
    from app.llm.exceptions import ProviderNetworkError

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    provider = _configured_nvidia(httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(ProviderNetworkError):
        provider.generate(LLMRequest(messages=[LLMMessage(role="user", content="Hi")]))
