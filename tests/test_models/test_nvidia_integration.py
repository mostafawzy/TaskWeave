"""Optional live NVIDIA NIM integration test (skipped by default offline)."""

from __future__ import annotations

import os

import pytest

from app.config.settings import get_settings
from app.llm.base import LLMMessage, LLMRequest
from app.llm.providers.nvidia import NvidiaNIMProvider


@pytest.mark.integration
def test_nvidia_live_basic_generation() -> None:
    if os.getenv("RUN_NVIDIA_INTEGRATION_TESTS") != "1":
        pytest.skip("Set RUN_NVIDIA_INTEGRATION_TESTS=1 to run live NVIDIA integration tests.")

    settings = get_settings()
    provider = NvidiaNIMProvider(
        nvidia_settings=settings.nvidia,
        llm_settings=settings.llm,
    )
    if not provider.is_configured():
        pytest.skip("NVIDIA credentials not configured in environment/.env.")

    resp = provider.generate(
        LLMRequest(
            messages=[LLMMessage(role="user", content="Reply with OK")],
            max_tokens=16,
            temperature=0.0,
        )
    )
    assert resp.provider == "nvidia"
    assert resp.content.strip() != ""
