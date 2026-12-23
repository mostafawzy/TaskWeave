"""Provider-independent ModelProfile schema."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AccessClassification(str, Enum):
    """Classification of how a model endpoint is accessed."""

    FREE_ENDPOINT = "FREE_ENDPOINT"
    DOWNLOADABLE = "DOWNLOADABLE"
    PARTNER_ENDPOINT = "PARTNER_ENDPOINT"
    PAID_OR_TRIAL = "PAID_OR_TRIAL"
    PREVIEW = "PREVIEW"
    UNKNOWN = "UNKNOWN"


class CapabilityLevel(str, Enum):
    """Qualitative capability rating when known."""

    UNKNOWN = "UNKNOWN"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    VERY_HIGH = "VERY_HIGH"


class ModelProfile(BaseModel):
    """Provider-independent metadata describing an LLM model.

    Unknown fields must remain None or UNKNOWN rather than being fabricated.
    """

    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(..., min_length=1, description="Exact provider model identifier.")
    provider: str = Field(..., min_length=1, description="Provider identifier (e.g., nvidia).")
    display_name: str = Field(..., min_length=1, description="Human-readable model name.")
    model_family: str | None = Field(default=None, description="Model family if known.")
    context_window: int | None = Field(
        default=None,
        gt=0,
        description="Maximum context window in tokens when documented.",
    )
    coding_capability: CapabilityLevel = Field(default=CapabilityLevel.UNKNOWN)
    reasoning_capability: CapabilityLevel = Field(default=CapabilityLevel.UNKNOWN)
    tool_calling_support: bool | None = Field(
        default=None,
        description="True/False only when verified; None if unknown.",
    )
    structured_output_support: bool | None = Field(
        default=None,
        description="True/False only when verified; None if unknown.",
    )
    supported_modalities: list[str] = Field(
        default_factory=lambda: ["text"],
        description="Supported input/output modalities (e.g., text, image).",
    )
    access_classification: AccessClassification = Field(default=AccessClassification.UNKNOWN)
    availability: str | None = Field(
        default=None,
        description="Availability status or notes (e.g., preview, rate-limited).",
    )
    latency_notes: str | None = Field(
        default=None,
        description="Observed latency characteristics when known.",
    )
    pricing_notes: str | None = Field(
        default=None,
        description="Pricing or free-tier details when known.",
    )
    limitations: list[str] = Field(
        default_factory=list,
        description="Known rate, context, or capability limitations.",
    )
    endpoint_url: str | None = Field(
        default=None,
        description="Endpoint URL or configuration reference.",
    )
    last_verified: date | None = Field(
        default=None,
        description="Date the model metadata was last verified.",
    )
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("model_id", "provider", "display_name")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped
