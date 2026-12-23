"""Single-process registry for active dynamic agent instances."""

from __future__ import annotations

from app.agents.lifecycle import AgentLifecycleState
from app.agents.runtime import AgentRuntime
from app.core.exceptions import ValidationError


class AgentRegistry:
    """Tracks instantiated `AgentRuntime` objects by unique agent ID."""

    def __init__(self) -> None:
        self._agents: dict[str, AgentRuntime] = {}

    def register(self, agent: AgentRuntime) -> None:
        if agent.agent_id in self._agents:
            raise ValidationError(
                f"Duplicate agent runtime ID '{agent.agent_id}' already registered."
            )
        self._agents[agent.agent_id] = agent

    def get(self, agent_id: str) -> AgentRuntime | None:
        return self._agents.get(agent_id)

    def require(self, agent_id: str) -> AgentRuntime:
        agent = self._agents.get(agent_id)
        if agent is None:
            raise ValidationError(f"Agent '{agent_id}' is not registered.")
        return agent

    def list_agents(self) -> list[AgentRuntime]:
        return list(self._agents.values())

    def get_state(self, agent_id: str) -> AgentLifecycleState:
        return self.require(agent_id).state

    def remove(self, agent_id: str) -> bool:
        return self._agents.pop(agent_id, None) is not None
