"""Provider-independent LLM interface and normalized request/response schemas."""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field


class LLMMessage(BaseModel):
    """Normalized chat message."""

    model_config = ConfigDict(extra="forbid")

    role: Literal["system", "user", "assistant", "tool"]
    content: str


class LLMRequest(BaseModel):
    """Normalized request payload sent to any LLMProvider."""

    model_config = ConfigDict(extra="forbid")

    messages: list[LLMMessage] = Field(..., min_length=1)
    model: str | None = Field(default=None, description="Optional override model identifier.")
    temperature: float | None = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, gt=0)
    timeout: float | None = Field(default=None, gt=0.0)
    response_format: dict[str, Any] | None = Field(
        default=None,
        description="Optional structured output schema/format directive.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Provider-agnostic request metadata (e.g., request_id, execution_id).",
    )


class TokenUsage(BaseModel):
    """Normalized token usage metrics when reported by a provider."""

    model_config = ConfigDict(extra="forbid")

    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class LLMResponse(BaseModel):
    """Normalized response returned by any LLMProvider."""

    model_config = ConfigDict(extra="forbid")

    content: str
    provider: str
    model: str
    usage: TokenUsage | None = None
    latency_ms: float | None = Field(default=None, ge=0.0)
    finish_reason: str | None = None
    request_id: str | None = None
    structured_output: dict[str, Any] | None = None
    provider_metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Provider-specific fields isolated from the rest of the application.",
    )


@runtime_checkable
class LLMProvider(Protocol):
    """Common contract for all LLM providers."""

    @property
    def provider_id(self) -> str:
        """Unique provider identifier (e.g., 'nvidia')."""
        ...

    def is_configured(self) -> bool:
        """Return True if the provider has the credentials/config it needs."""
        ...

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate a text completion and return a normalized LLMResponse."""
        ...

    def generate_structured(
        self,
        request: LLMRequest,
        schema: dict[str, Any],
    ) -> LLMResponse:
        """Generate a structured output matching `schema` where supported."""
        ...

    def get_metadata(self) -> dict[str, Any]:
        """Return non-sensitive provider and default model metadata."""
        ...
