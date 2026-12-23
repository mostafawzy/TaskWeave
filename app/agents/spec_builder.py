"""Dynamic AgentSpecBuilder transforming TaskContracts into AgentSpecs.

No hardcoded specialist agent classes are used; role/specialization is
descriptive metadata derived dynamically from the TaskContract.
"""

from __future__ import annotations

from app.agents.permissions import AgentCapability, PHASE3_SUPPORTED_CAPABILITIES
from app.core.exceptions import ValidationError
from app.schemas.agent import (
    AgentModelConfig,
    AgentSpec,
    ExecutionLimits,
    RetryPolicy,
)
from app.schemas.planning import PlanningResult, TaskContract

AGENT_INSTRUCTION_TEMPLATE = """Objective:
{objective}

Scope:
{scope}

Context References:
{context_refs}

Expected Outputs:
{expected_outputs}

Acceptance Criteria:
{acceptance_criteria}

Constraints & Restrictions:
{constraints}
- Produce artifacts/proposals as text or structured output only.
- Do NOT claim code has been executed or verified unless a validator reports it.
- Do NOT introduce requirements absent from the task contract.
"""


def _format_bullets(items: list[str], empty_label: str = "None specified") -> str:
    if not items:
        return f"- {empty_label}"
    return "\n".join(f"- {item}" for item in items)


def _derive_specialization(contract: TaskContract) -> str:
    if contract.required_specialization and contract.required_specialization.strip():
        return contract.required_specialization.strip()
    if contract.required_capabilities:
        return f"Dynamic Specialist ({', '.join(contract.required_capabilities[:3])})"
    return "General Task Specialist"


class AgentSpecBuilder:
    """Builds validated `AgentSpec` records from Phase 2 `TaskContract` objects."""

    def __init__(
        self,
        *,
        default_provider: str | None = None,
        default_model_id: str | None = None,
        default_limits: ExecutionLimits | None = None,
        default_retry_policy: RetryPolicy | None = None,
        max_agents_per_plan: int = 20,
    ) -> None:
        self._default_provider = default_provider
        self._default_model_id = default_model_id
        self._default_limits = default_limits or ExecutionLimits()
        self._default_retry_policy = default_retry_policy or RetryPolicy()
        self._max_agents_per_plan = max(1, max_agents_per_plan)

    def build_instructions(self, contract: TaskContract) -> str:
        constraint_lines = [f"{k}: {v}" for k, v in contract.constraints.items()]
        return AGENT_INSTRUCTION_TEMPLATE.format(
            objective=contract.objective,
            scope=contract.scope or "As defined by objective",
            context_refs=_format_bullets(contract.context_refs),
            expected_outputs=_format_bullets(contract.expected_outputs),
            acceptance_criteria=_format_bullets(contract.acceptance_criteria),
            constraints=_format_bullets(constraint_lines),
        ).strip()

    def build_from_contract(
        self,
        contract: TaskContract,
        *,
        project_id: str | None = None,
        agent_id: str | None = None,
        model_config: AgentModelConfig | None = None,
        permissions: list[str] | None = None,
        execution_limits: ExecutionLimits | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> AgentSpec:
        resolved_id = (agent_id or f"agent-{project_id or 'default'}-{contract.task_id}").strip()
        if not resolved_id:
            raise ValidationError("Generated agent_id must not be empty.")

        # Default Phase 3 safe permissions (least privilege)
        if permissions is None:
            resolved_permissions = [
                AgentCapability.LLM_GENERATION.value,
                AgentCapability.STRUCTURED_OUTPUT.value,
                AgentCapability.ARTIFACT_READ.value,
                AgentCapability.ARTIFACT_CREATE.value,
            ]
        else:
            resolved_permissions = []
            for p in permissions:
                norm = p.strip().lower()
                if norm not in PHASE3_SUPPORTED_CAPABILITIES:
                    raise ValidationError(
                        f"Capability '{p}' is not supported in Phase 3 and cannot be granted."
                    )
                resolved_permissions.append(norm)

        resolved_model = model_config or AgentModelConfig(
            provider=self._default_provider,
            model_id=self._default_model_id,
        )

        return AgentSpec(
            id=resolved_id,
            role=_derive_specialization(contract),
            objective=contract.objective,
            instructions=self.build_instructions(contract),
            task_id=contract.task_id,
            project_id=project_id,
            model_config_spec=resolved_model,
            tool_permissions=resolved_permissions,
            required_capabilities=list(contract.required_capabilities),
            input_context_refs=list(contract.context_refs),
            input_artifacts=list(contract.inputs),
            expected_outputs=list(contract.expected_outputs),
            acceptance_criteria=list(contract.acceptance_criteria),
            requirement_ids=list(contract.requirement_ids),
            dependencies=list(contract.dependencies),
            execution_limits=execution_limits or self._default_limits.model_copy(),
            retry_policy=retry_policy or self._default_retry_policy.model_copy(),
            requires_human_approval=contract.requires_human_approval,
        )

    def build_from_plan(
        self,
        plan: PlanningResult,
        *,
        skip_task_ids: set[str] | None = None,
    ) -> list[AgentSpec]:
        if not plan.dag_validation.is_valid:
            raise ValidationError("Cannot build AgentSpecs from a plan with an invalid DAG.")

        skip = skip_task_ids or set()
        specs: list[AgentSpec] = []
        seen_ids: set[str] = set()

        for contract in plan.task_contracts:
            if contract.task_id in skip:
                continue
            if len(specs) >= self._max_agents_per_plan:
                raise ValidationError(
                    f"Plan exceeds max_agents_per_plan limit ({self._max_agents_per_plan})."
                )
            spec = self.build_from_contract(contract, project_id=plan.project_id)
            if spec.id in seen_ids:
                raise ValidationError(f"Duplicate AgentSpec ID generated: '{spec.id}'.")
            seen_ids.add(spec.id)
            specs.append(spec)

        return specs
