"""Default-deny capability and permission model for Phase 3 agents."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ValidationError


class AgentCapability(str, Enum):
    """Defined agent capabilities (not all are executable in Phase 3)."""

    LLM_GENERATION = "llm_generation"
    STRUCTURED_OUTPUT = "structured_output"
    REPOSITORY_INSPECTION = "repository_inspection"
    ARTIFACT_READ = "artifact_read"
    ARTIFACT_CREATE = "artifact_create"
    FILESYSTEM_WRITE = "filesystem_write"
    SHELL_EXECUTION = "shell_execution"
    GIT_OPERATIONS = "git_operations"
    NETWORK_ACCESS = "network_access"


# Capabilities actually implemented and safe in Phase 3.
PHASE3_SUPPORTED_CAPABILITIES: frozenset[str] = frozenset(
    {
        AgentCapability.LLM_GENERATION.value,
        AgentCapability.STRUCTURED_OUTPUT.value,
        AgentCapability.REPOSITORY_INSPECTION.value,
        AgentCapability.ARTIFACT_READ.value,
        AgentCapability.ARTIFACT_CREATE.value,
    }
)

# Capabilities explicitly NOT executable in Phase 3 (future Execution Runtime).
UNSUPPORTED_PHASE3_CAPABILITIES: frozenset[str] = frozenset(
    {
        AgentCapability.FILESYSTEM_WRITE.value,
        AgentCapability.SHELL_EXECUTION.value,
        AgentCapability.GIT_OPERATIONS.value,
        AgentCapability.NETWORK_ACCESS.value,
    }
)


# Capabilities implemented in Phase 6 UnifiedExecutionRuntime (opt-in only).
PHASE6_EXECUTION_CAPABILITIES: frozenset[str] = frozenset(
    {
        AgentCapability.FILESYSTEM_WRITE.value,
        AgentCapability.SHELL_EXECUTION.value,
        AgentCapability.GIT_OPERATIONS.value,
    }
)


class PermissionDecision(BaseModel):
    """Traceable permission evaluation result."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str
    capability: str
    allowed: bool
    status: Literal["allowed", "denied", "unsupported", "approval_required"]
    reason: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class PermissionsManager:
    """Enforces least-privilege, default-deny permissions for a single agent."""

    def __init__(
        self,
        agent_id: str,
        granted_capabilities: list[str] | None = None,
        *,
        approval_required_capabilities: set[str] | None = None,
        require_human_approval: bool = False,
        enable_execution_runtime: bool = False,
    ) -> None:
        self._agent_id = agent_id
        self._granted: set[str] = set()
        self._approval_required: set[str] = set(approval_required_capabilities or ())
        self._require_human_approval = require_human_approval
        self._enable_execution_runtime = enable_execution_runtime
        self._decisions: list[PermissionDecision] = []

        allowed_pool = (
            PHASE3_SUPPORTED_CAPABILITIES | PHASE6_EXECUTION_CAPABILITIES
            if enable_execution_runtime
            else PHASE3_SUPPORTED_CAPABILITIES
        )

        for cap in granted_capabilities or []:
            normalized = cap.strip().lower()
            if normalized not in allowed_pool:
                if normalized in UNSUPPORTED_PHASE3_CAPABILITIES:
                    raise ValidationError(
                        f"Capability '{cap}' is not supported or executable in Phase 3 "
                        f"and cannot be granted to agent '{agent_id}'."
                    )
                raise ValidationError(
                    f"Unknown or unsupported capability '{cap}' for agent '{agent_id}'."
                )
            self._granted.add(normalized)

    @property
    def granted_capabilities(self) -> frozenset[str]:
        return frozenset(self._granted)

    @property
    def decisions(self) -> list[PermissionDecision]:
        return list(self._decisions)

    def check(self, capability: str | AgentCapability) -> PermissionDecision:
        cap = capability.value if isinstance(capability, AgentCapability) else capability.strip().lower()

        supported_now = (
            PHASE3_SUPPORTED_CAPABILITIES | PHASE6_EXECUTION_CAPABILITIES
            if self._enable_execution_runtime
            else PHASE3_SUPPORTED_CAPABILITIES
        )
        if cap not in supported_now:
            decision = PermissionDecision(
                agent_id=self._agent_id,
                capability=cap,
                allowed=False,
                status="unsupported",
                reason=f"Capability '{cap}' is not implemented in the current runtime mode.",
            )
        elif cap not in self._granted:
            decision = PermissionDecision(
                agent_id=self._agent_id,
                capability=cap,
                allowed=False,
                status="denied",
                reason=f"Default deny: agent '{self._agent_id}' lacks permission '{cap}'.",
            )
        elif self._require_human_approval or cap in self._approval_required:
            decision = PermissionDecision(
                agent_id=self._agent_id,
                capability=cap,
                allowed=False,
                status="approval_required",
                reason=f"Operation '{cap}' requires human approval before execution.",
            )
        else:
            decision = PermissionDecision(
                agent_id=self._agent_id,
                capability=cap,
                allowed=True,
                status="allowed",
                reason=f"Explicitly granted to agent '{self._agent_id}'.",
            )

        self._decisions.append(decision)
        return decision

    def require(self, capability: str | AgentCapability) -> None:
        """Assert capability is allowed or raise ValidationError."""
        decision = self.check(capability)
        if not decision.allowed:
            raise ValidationError(decision.reason)

    def update(self, granted_capabilities: list[str]) -> None:
        """Explicitly replace granted capabilities after validation."""
        validated: set[str] = set()
        for cap in granted_capabilities:
            normalized = cap.strip().lower()
            if normalized in UNSUPPORTED_PHASE3_CAPABILITIES or normalized not in PHASE3_SUPPORTED_CAPABILITIES:
                raise ValidationError(
                    f"Cannot grant unsupported capability '{cap}' to agent '{self._agent_id}'."
                )
            validated.add(normalized)
        self._granted = validated
