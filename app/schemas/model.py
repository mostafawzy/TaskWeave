"""Provider-independent ModelProfile schema and capability enums."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AccessClassification(str, Enum):
    """Classification of how a model endpoint is accessed."""

    FREE_ENDPOINT = "FREE_ENDPOINT"
    TRIAL_ENDPOINT = "TRIAL_ENDPOINT"
    PAID_ENDPOINT = "PAID_ENDPOINT"
    DOWNLOADABLE = "DOWNLOADABLE"
    PARTNER_ENDPOINT = "PARTNER_ENDPOINT"
    PAID_OR_TRIAL = "PAID_OR_TRIAL"
    PREVIEW = "PREVIEW"
    LOCAL = "LOCAL"
    UNKNOWN = "UNKNOWN"


class CapabilityLevel(str, Enum):
    """Qualitative capability rating when known."""

    UNKNOWN = "UNKNOWN"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    VERY_HIGH = "VERY_HIGH"


class ModelCategory(str, Enum):
    """High-level functional category of a model."""

    GENERAL_LLM = "GENERAL_LLM"
    REASONING_LLM = "REASONING_LLM"
    CODING_LLM = "CODING_LLM"
    MULTIMODAL_LLM = "MULTIMODAL_LLM"
    EMBEDDING = "EMBEDDING"
    RERANKING = "RERANKING"
    TRANSLATION = "TRANSLATION"
    CLASSIFICATION = "CLASSIFICATION"
    SAFETY = "SAFETY"
    SPECIALIZED = "SPECIALIZED"
    UNKNOWN = "UNKNOWN"


class AvailabilityStatus(str, Enum):
    """Operational availability status of a model endpoint."""

    AVAILABLE = "AVAILABLE"
    DEGRADED = "DEGRADED"
    UNAVAILABLE = "UNAVAILABLE"
    UNVERIFIED = "UNVERIFIED"
    UNKNOWN = "UNKNOWN"


class CapabilityStatus(str, Enum):
    """Confidence/verification status for a specific model capability."""

    SUPPORTED_VERIFIED = "SUPPORTED_VERIFIED"
    SUPPORTED_UNVERIFIED = "SUPPORTED_UNVERIFIED"
    UNSUPPORTED = "UNSUPPORTED"
    UNKNOWN = "UNKNOWN"


class ModelProfile(BaseModel):
    """Provider-independent metadata describing an LLM or specialized model.

    Unknown fields must remain None or UNKNOWN rather than being fabricated.
    Backward compatible with Phase 1–3 serialized records.
    """

    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(..., min_length=1, description="Exact provider model identifier.")
    provider: str = Field(..., min_length=1, description="Provider identifier (e.g., nvidia).")
    display_name: str = Field(..., min_length=1, description="Human-readable model name.")
    internal_id: str | None = Field(
        default=None,
        description="Optional internal identifier (defaults to provider:model_id).",
    )
    model_family: str | None = Field(default=None, description="Model family if known.")
    category: ModelCategory = Field(
        default=ModelCategory.GENERAL_LLM,
        description="Functional model category for eligibility filtering.",
    )
    description: str | None = Field(default=None)
    capabilities: dict[str, CapabilityStatus] = Field(
        default_factory=dict,
        description="Explicit capability taxonomy map with verification status.",
    )
    context_window: int | None = Field(
        default=None,
        gt=0,
        description="Maximum context window in tokens when documented.",
    )
    max_output_tokens: int | None = Field(
        default=None,
        gt=0,
        description="Maximum output tokens when verified.",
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
        description="Supported modalities (legacy summary field).",
    )
    input_modalities: list[str] = Field(default_factory=lambda: ["text"])
    output_modalities: list[str] = Field(default_factory=lambda: ["text"])
    access_classification: AccessClassification = Field(default=AccessClassification.UNKNOWN)
    availability_status: AvailabilityStatus = Field(default=AvailabilityStatus.UNKNOWN)
    availability: str | None = Field(
        default=None,
        description="Human-readable availability notes.",
    )
    latency_notes: str | None = Field(default=None)
    pricing_notes: str | None = Field(default=None)
    input_token_price: float | None = Field(default=None, ge=0.0)
    output_token_price: float | None = Field(default=None, ge=0.0)
    rate_limit_notes: str | None = Field(default=None)
    quota_notes: str | None = Field(default=None)
    limitations: list[str] = Field(default_factory=list)
    endpoint_url: str | None = Field(default=None)
    model_version: str | None = Field(default=None)
    metadata_source: str = Field(default="manual")
    last_verified: date | None = Field(default=None)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("model_id", "provider", "display_name")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be empty or whitespace-only.")
        return stripped

    @property
    def resolved_internal_id(self) -> str:
        return self.internal_id or f"{self.provider.lower()}:{self.model_id}"
