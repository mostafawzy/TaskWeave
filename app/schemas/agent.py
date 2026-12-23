"""AgentSpec schema describing a dynamically instantiated runtime agent."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.model import CapabilityLevel


class ModelRequirements(BaseModel):
    """Minimum capability requirements declared for an agent's model."""

    model_config = ConfigDict(extra="forbid")

    min_coding_capability: CapabilityLevel | None = None
    min_reasoning_capability: CapabilityLevel | None = None
    requires_structured_output: bool = False
    requires_tool_calling: bool = False
    min_context_window: int | None = Field(default=None, gt=0)


class AgentModelConfig(BaseModel):
    """Model selection and generation settings for an agent."""

    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(default=None, description="Preferred LLM provider identifier.")
    model_id: str | None = Field(default=None, description="Preferred model identifier.")
    temperature: float | None = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, gt=0)
    requirements: ModelRequirements | None = Field(
        default=None,
        description="Optional capability requirements validated against ModelProfile.",
    )
    extra_params: dict[str, Any] = Field(default_factory=dict)


class ExecutionLimits(BaseModel):
    """Resource and safety boundaries for an agent execution."""

    model_config = ConfigDict(extra="forbid")

    max_steps: int = Field(default=10, gt=0)
    timeout_seconds: float = Field(default=120.0, gt=0.0)
    max_tokens_total: int | None = Field(default=None, gt=0)
    max_llm_requests: int = Field(default=5, gt=0)
    max_output_chars: int = Field(default=50_000, gt=0)
    max_context_chars: int = Field(default=32_000, gt=0)
    max_concurrent_ops: int = Field(default=1, gt=0)


class RetryPolicy(BaseModel):
    """Retry behavior for transient agent execution failures."""

    model_config = ConfigDict(extra="forbid")

    max_retries: int = Field(default=2, ge=0, le=10)
    backoff_seconds: float = Field(default=1.0, ge=0.0)
    retryable_errors: list[str] = Field(
        default_factory=lambda: [
            "provider_timeout",
            "provider_rate_limit",
            "provider_network_error",
        ]
    )


class AgentSpec(BaseModel):
    """Data contract describing a dynamically generated runtime agent.

    Compatible with Phase 1 serialization and extended with optional Phase 3
    traceability fields (`task_id`, `project_id`, `acceptance_criteria`,
    `requirement_ids`, `requires_human_approval`).
    """

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    id: str = Field(..., min_length=1, description="Unique agent specification ID.")
    role: str = Field(..., min_length=1, description="Descriptive role or specialization.")
    objective: str = Field(..., min_length=1, description="Primary objective of the agent.")
    instructions: str = Field(default="", description="System/task instructions for the agent.")
    task_id: str | None = Field(default=None, description="Originating task ID for traceability.")
    project_id: str | None = Field(default=None, description="Owning project ID for traceability.")
    model_config_spec: AgentModelConfig = Field(
        default_factory=AgentModelConfig,
        description="Model configuration for this agent.",
    )
    tool_permissions: list[str] = Field(
        default_factory=list,
        description="Explicit allowlist of capability/tool identifiers permitted for this agent.",
    )
    required_capabilities: list[str] = Field(
        default_factory=list,
        description="Capabilities required by the originating task.",
    )
    input_context_refs: list[str] = Field(
        default_factory=list,
        description="References to upstream context entries.",
    )
    input_artifacts: list[str] = Field(
        default_factory=list,
        description="Identifiers or paths of input artifacts.",
    )
    expected_outputs: list[str] = Field(
        default_factory=list,
        description="Expected output artifacts or deliverables.",
    )
    acceptance_criteria: list[str] = Field(
        default_factory=list,
        description="Acceptance criteria preserved from the TaskContract.",
    )
    requirement_ids: list[str] = Field(
        default_factory=list,
        description="Requirement IDs traced to this agent.",
    )
    dependencies: list[str] = Field(
        default_factory=list,
        description="Task or agent IDs this agent depends on.",
    )
    execution_limits: ExecutionLimits = Field(default_factory=ExecutionLimits)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)
    requires_human_approval: bool = Field(
        default=False,
        description="If True, execution is refused until human approval is provided.",
    )

    @field_validator("id", "role", "objective")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped
