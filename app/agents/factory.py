"""Dynamic AgentFactory instantiating generic `AgentRuntime` objects from `AgentSpec`."""

from __future__ import annotations

from typing import Any

from app.agents.context import ContextEntry, ContextManager
from app.agents.lifecycle import AgentLifecycleState, LifecycleManager
from app.agents.permissions import PermissionsManager
from app.agents.registry import AgentRegistry
from app.agents.runtime import AgentRuntime
from app.core.exceptions import ValidationError
from app.llm.registry import ModelRegistry, ProviderRegistry
from app.schemas.agent import AgentSpec, ExecutionLimits, ModelRequirements
from app.schemas.model import CapabilityLevel, ModelProfile

_CAPABILITY_RANK: dict[CapabilityLevel, int] = {
    CapabilityLevel.UNKNOWN: -1,
    CapabilityLevel.LOW: 1,
    CapabilityLevel.MEDIUM: 2,
    CapabilityLevel.HIGH: 3,
    CapabilityLevel.VERY_HIGH: 4,
}


def _validate_model_compatibility(
    profile: ModelProfile,
    requirements: ModelRequirements | None,
) -> None:
    if requirements is None:
        return
    if requirements.requires_structured_output and profile.structured_output_support is not True:
        raise ValidationError(
            f"Model '{profile.model_id}' does not have verified structured_output_support."
        )
    if requirements.requires_tool_calling and profile.tool_calling_support is not True:
        raise ValidationError(
            f"Model '{profile.model_id}' does not have verified tool_calling_support."
        )
    if requirements.min_context_window is not None:
        if profile.context_window is None or profile.context_window < requirements.min_context_window:
            raise ValidationError(
                f"Model '{profile.model_id}' context window ({profile.context_window}) "
                f"does not meet minimum requirement ({requirements.min_context_window})."
            )
    if requirements.min_coding_capability is not None:
        if _CAPABILITY_RANK[profile.coding_capability] < _CAPABILITY_RANK[requirements.min_coding_capability]:
            raise ValidationError(
                f"Model '{profile.model_id}' coding capability ({profile.coding_capability.value}) "
                f"does not meet minimum ({requirements.min_coding_capability.value})."
            )
    if requirements.min_reasoning_capability is not None:
        if (
            _CAPABILITY_RANK[profile.reasoning_capability]
            < _CAPABILITY_RANK[requirements.min_reasoning_capability]
        ):
            raise ValidationError(
                f"Model '{profile.model_id}' reasoning capability ({profile.reasoning_capability.value}) "
                f"does not meet minimum ({requirements.min_reasoning_capability.value})."
            )


class AgentFactory:
    """Creates, manages, terminates, and recreates dynamic `AgentRuntime` instances."""

    def __init__(
        self,
        provider_registry: ProviderRegistry,
        model_registry: ModelRegistry,
        agent_registry: AgentRegistry | None = None,
        *,
        default_provider: str | None = None,
        default_model: str | None = None,
        model_router: Any | None = None,
        execution_runtime: Any | None = None,
        persistence: Any | None = None,
    ) -> None:
        self._providers = provider_registry
        self._models = model_registry
        self._agents = agent_registry or AgentRegistry()
        self._default_provider = default_provider
        self._default_model = default_model
        self._router = model_router
        self._execution_runtime = execution_runtime
        self._persistence = persistence

    @property
    def registry(self) -> AgentRegistry:
        return self._agents

    def create(
        self,
        spec: AgentSpec,
        *,
        available_entries: list[ContextEntry] | None = None,
        approved_artifacts: set[str] | None = None,
        constraints: list[str] | None = None,
        require_model_profile: bool = True,
        routing_policy: Any | None = None,
        workspace_id: str | None = None,
    ) -> AgentRuntime:
        """Instantiate and register a runtime agent without executing its task."""
        if self._agents.get(spec.id) is not None:
            raise ValidationError(f"Agent '{spec.id}' already exists; duplicate ID rejected.")

        provider_id = spec.model_config_spec.provider or self._default_provider
        model_id = spec.model_config_spec.model_id or self._default_model

        # Optional Phase 4 ModelRouter integration (never duplicates routing logic).
        if self._router is not None:
            has_explicit_override = bool(
                spec.model_config_spec.provider and spec.model_config_spec.model_id
            )
            selection = self._router.select(
                requirements=spec.model_config_spec.requirements,
                policy=routing_policy,
                override_provider=spec.model_config_spec.provider if has_explicit_override else None,
                override_model_id=spec.model_config_spec.model_id if has_explicit_override else None,
                task_id=spec.task_id,
                agent_id=spec.id,
            )
            if self._persistence is not None and hasattr(self._persistence, "save_routing_decision"):
                self._persistence.save_routing_decision(selection, agent_id=spec.id, task_id=spec.task_id)
            if not selection.selected or not selection.provider or not selection.model_id:
                raise ValidationError(
                    f"ModelRouter could not assign a model for agent '{spec.id}': "
                    f"{selection.selection_reason}"
                )
            provider_id = selection.provider
            model_id = selection.model_id

        if not provider_id:
            raise ValidationError(
                f"No LLM provider specified for agent '{spec.id}' and no default configured."
            )
        provider = self._providers.get(provider_id)

        if require_model_profile:
            if not model_id:
                raise ValidationError(
                    f"No model_id specified for agent '{spec.id}' and no default configured."
                )
            profile = self._models.get(provider_id, model_id)
            if profile is None:
                raise ValidationError(
                    f"Unknown model '{model_id}' for provider '{provider_id}'."
                )
            _validate_model_compatibility(profile, spec.model_config_spec.requirements)

        permissions = PermissionsManager(
            agent_id=spec.id,
            granted_capabilities=spec.tool_permissions,
            require_human_approval=spec.requires_human_approval,
            enable_execution_runtime=self._execution_runtime is not None,
        )
        context_manager = ContextManager(max_context_chars=spec.execution_limits.max_context_chars)
        context = context_manager.assemble(
            spec,
            available_entries=available_entries,
            approved_artifacts=approved_artifacts,
            constraints=constraints,
        )
        lifecycle = LifecycleManager(spec.id)
        runtime = AgentRuntime(
            spec=spec,
            provider=provider,
            context=context,
            permissions=permissions,
            lifecycle=lifecycle,
            resolved_model=model_id,
            execution_runtime=self._execution_runtime,
            workspace_id=workspace_id,
        )
        self._agents.register(runtime)

        if self._persistence is not None:
            if spec.project_id:
                self._persistence.save_agent_spec(spec.project_id, spec)
            self._persistence.save_agent_state(spec.id, runtime.state.value)
            for event in runtime.lifecycle.events:
                self._persistence.save_lifecycle_event(event)

        return runtime

    def get(self, agent_id: str) -> AgentRuntime | None:
        return self._agents.get(agent_id)

    def list_agents(self) -> list[AgentRuntime]:
        return self._agents.list_agents()

    def get_state(self, agent_id: str) -> AgentLifecycleState:
        return self._agents.get_state(agent_id)

    def update_limits(self, agent_id: str, limits: ExecutionLimits) -> AgentRuntime:
        agent = self._agents.require(agent_id)
        if agent.state in (AgentLifecycleState.RUNNING, AgentLifecycleState.TERMINATED):
            raise ValidationError(
                f"Cannot update limits for agent '{agent_id}' in state {agent.state.value}."
            )
        agent.spec.execution_limits = limits
        return agent

    def terminate(self, agent_id: str, *, reason: str = "Terminated by factory") -> None:
        agent = self._agents.require(agent_id)
        event = agent.terminate(reason=reason)
        if self._persistence is not None:
            self._persistence.save_agent_state(agent_id, agent.state.value)
            self._persistence.save_lifecycle_event(event)

    def recreate(
        self,
        agent_id: str,
        spec: AgentSpec | None = None,
        *,
        available_entries: list[ContextEntry] | None = None,
        approved_artifacts: set[str] | None = None,
        constraints: list[str] | None = None,
        require_model_profile: bool = True,
    ) -> AgentRuntime:
        existing = self._agents.require(agent_id)
        target_spec = spec or existing.spec
        if existing.state != AgentLifecycleState.TERMINATED:
            self.terminate(agent_id, reason="Recreated by factory")
        self._agents.remove(agent_id)
        return self.create(
            target_spec,
            available_entries=available_entries,
            approved_artifacts=approved_artifacts,
            constraints=constraints,
            require_model_profile=require_model_profile,
        )
