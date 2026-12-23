"""Agent lifecycle state machine and event tracking.

Separate from `TaskStatus` and LLM request state so each lifecycle stays explicit.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ValidationError


class AgentLifecycleState(str, Enum):
    """Explicit lifecycle states of a dynamic runtime agent."""

    CREATED = "CREATED"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    RUNNING = "RUNNING"
    WAITING = "WAITING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TERMINATING = "TERMINATING"
    TERMINATED = "TERMINATED"


VALID_TRANSITIONS: dict[AgentLifecycleState, frozenset[AgentLifecycleState]] = {
    AgentLifecycleState.CREATED: frozenset(
        {
            AgentLifecycleState.INITIALIZING,
            AgentLifecycleState.TERMINATING,
            AgentLifecycleState.TERMINATED,
        }
    ),
    AgentLifecycleState.INITIALIZING: frozenset(
        {
            AgentLifecycleState.READY,
            AgentLifecycleState.FAILED,
            AgentLifecycleState.TERMINATING,
        }
    ),
    AgentLifecycleState.READY: frozenset(
        {
            AgentLifecycleState.RUNNING,
            AgentLifecycleState.WAITING,
            AgentLifecycleState.TERMINATING,
        }
    ),
    AgentLifecycleState.RUNNING: frozenset(
        {
            AgentLifecycleState.WAITING,
            AgentLifecycleState.COMPLETED,
            AgentLifecycleState.FAILED,
            AgentLifecycleState.TERMINATING,
        }
    ),
    AgentLifecycleState.WAITING: frozenset(
        {
            AgentLifecycleState.RUNNING,
            AgentLifecycleState.FAILED,
            AgentLifecycleState.TERMINATING,
        }
    ),
    AgentLifecycleState.COMPLETED: frozenset(
        {
            AgentLifecycleState.TERMINATING,
            AgentLifecycleState.TERMINATED,
        }
    ),
    AgentLifecycleState.FAILED: frozenset(
        {
            AgentLifecycleState.TERMINATING,
            AgentLifecycleState.TERMINATED,
        }
    ),
    AgentLifecycleState.TERMINATING: frozenset(
        {
            AgentLifecycleState.TERMINATED,
        }
    ),
    AgentLifecycleState.TERMINATED: frozenset(),
}


class LifecycleEvent(BaseModel):
    """Audit record for an agent lifecycle transition."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str
    from_state: AgentLifecycleState | None
    to_state: AgentLifecycleState
    reason: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class LifecycleManager:
    """Tracks valid lifecycle state transitions and emits lifecycle events."""

    def __init__(self, agent_id: str, initial_state: AgentLifecycleState = AgentLifecycleState.CREATED) -> None:
        self._agent_id = agent_id
        self._state = initial_state
        self._events: list[LifecycleEvent] = [
            LifecycleEvent(
                agent_id=agent_id,
                from_state=None,
                to_state=initial_state,
                reason="Agent created",
            )
        ]

    @property
    def agent_id(self) -> str:
        return self._agent_id

    @property
    def state(self) -> AgentLifecycleState:
        return self._state

    @property
    def events(self) -> list[LifecycleEvent]:
        return list(self._events)

    def can_transition(self, target: AgentLifecycleState) -> bool:
        return target in VALID_TRANSITIONS[self._state]

    def transition(
        self,
        target: AgentLifecycleState,
        *,
        reason: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> LifecycleEvent:
        if target == self._state:
            raise ValidationError(
                f"Duplicate transition rejected for agent '{self._agent_id}': already in state {target.value}."
            )
        if not self.can_transition(target):
            raise ValidationError(
                f"Invalid lifecycle transition for agent '{self._agent_id}': "
                f"{self._state.value} -> {target.value}."
            )
        previous = self._state
        self._state = target
        event = LifecycleEvent(
            agent_id=self._agent_id,
            from_state=previous,
            to_state=target,
            reason=reason,
            metadata=metadata or {},
        )
        self._events.append(event)
        return event
