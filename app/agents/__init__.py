"""Phase 3 — Dynamic Agent Factory and reusable Agent Runtime package."""

from app.agents.context import AgentContext, ContextEntry, ContextManager
from app.agents.factory import AgentFactory
from app.agents.lifecycle import (
    AgentLifecycleState,
    LifecycleEvent,
    LifecycleManager,
)
from app.agents.permissions import (
    AgentCapability,
    PermissionDecision,
    PermissionsManager,
)
from app.agents.registry import AgentRegistry
from app.agents.results import AgentResult, AgentResultStatus
from app.agents.runtime import AgentRuntime
from app.agents.spec_builder import AgentSpecBuilder

__all__ = [
    "AgentCapability",
    "AgentContext",
    "AgentFactory",
    "AgentLifecycleState",
    "AgentRegistry",
    "AgentResult",
    "AgentResultStatus",
    "AgentRuntime",
    "AgentSpecBuilder",
    "ContextEntry",
    "ContextManager",
    "LifecycleEvent",
    "LifecycleManager",
    "PermissionDecision",
    "PermissionsManager",
]
