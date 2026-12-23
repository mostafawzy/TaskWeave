"""Tests for AgentLifecycleState and LifecycleManager."""

from __future__ import annotations

import pytest

from app.agents.lifecycle import AgentLifecycleState, LifecycleManager
from app.core.exceptions import ValidationError


def test_valid_transitions_and_events() -> None:
    mgr = LifecycleManager("a1")
    assert mgr.state == AgentLifecycleState.CREATED
    mgr.transition(AgentLifecycleState.INITIALIZING)
    mgr.transition(AgentLifecycleState.READY)
    mgr.transition(AgentLifecycleState.RUNNING)
    mgr.transition(AgentLifecycleState.COMPLETED)
    mgr.transition(AgentLifecycleState.TERMINATING)
    mgr.transition(AgentLifecycleState.TERMINATED)
    assert len(mgr.events) == 7


def test_invalid_and_duplicate_transitions_rejected() -> None:
    mgr = LifecycleManager("a1")
    with pytest.raises(ValidationError, match="Duplicate transition"):
        mgr.transition(AgentLifecycleState.CREATED)
    with pytest.raises(ValidationError, match="Invalid lifecycle transition"):
        mgr.transition(AgentLifecycleState.COMPLETED)
