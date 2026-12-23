"""Tests for PermissionsManager."""

from __future__ import annotations

import pytest

from app.agents.permissions import AgentCapability, PermissionsManager
from app.core.exceptions import ValidationError


def test_default_deny_and_allowed_capability() -> None:
    mgr = PermissionsManager("a1", [AgentCapability.LLM_GENERATION.value])
    assert mgr.check(AgentCapability.LLM_GENERATION).allowed is True
    denied = mgr.check(AgentCapability.ARTIFACT_READ)
    assert denied.allowed is False
    assert denied.status == "denied"


def test_unsupported_and_approval_required_capabilities() -> None:
    with pytest.raises(ValidationError, match="not supported"):
        PermissionsManager("a1", [AgentCapability.SHELL_EXECUTION.value])

    mgr = PermissionsManager(
        "a1",
        [AgentCapability.LLM_GENERATION.value],
        require_human_approval=True,
    )
    decision = mgr.check(AgentCapability.LLM_GENERATION)
    assert decision.allowed is False
    assert decision.status == "approval_required"
    assert mgr.check(AgentCapability.FILESYSTEM_WRITE).status == "unsupported"
