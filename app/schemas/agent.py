"""AgentSpec schema describing a dynamically instantiated runtime agent."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AgentModelConfig(BaseModel):
    """Model selection and generation settings for an agent."""

    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(default=None, description="Preferred LLM provider identifier.")
    model_id: str | None = Field(default=None, description="Preferred model identifier.")
    temperature: float | None = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, gt=0)
    extra_params: dict[str, Any] = Field(default_factory=dict)


class ExecutionLimits(BaseModel):
    """Resource and safety boundaries for an agent execution."""

    model_config = ConfigDict(extra="forbid")

    max_steps: int = Field(default=10, gt=0)
    timeout_seconds: float = Field(default=120.0, gt=0.0)
    max_tokens_total: int | None = Field(default=None, gt=0)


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

    This schema does not implement agent execution; it defines what a future
    Agent Factory and Runtime need to instantiate an agent for a specific task.
    """

    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    id: str = Field(..., min_length=1, description="Unique agent specification ID.")
    role: str = Field(..., min_length=1, description="Role or specialization of the agent.")
    objective: str = Field(..., min_length=1, description="Primary objective of the agent.")
    instructions: str = Field(default="", description="System/task instructions for the agent.")
    model_config_spec: AgentModelConfig = Field(
        default_factory=AgentModelConfig,
        description="Model configuration for this agent.",
    )
    tool_permissions: list[str] = Field(
        default_factory=list,
        description="Explicit allowlist of tool identifiers permitted for this agent.",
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
    dependencies: list[str] = Field(
        default_factory=list,
        description="Task or agent IDs this agent depends on.",
    )
    execution_limits: ExecutionLimits = Field(default_factory=ExecutionLimits)
    retry_policy: RetryPolicy = Field(default_factory=RetryPolicy)

    @field_validator("id", "role", "objective")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped
