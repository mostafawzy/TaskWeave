"""Centralized Pydantic Settings configuration.

Separates general application settings from provider-specific settings
and ensures secrets are never exposed in logs or string representations.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
AppEnv = Literal["development", "testing", "staging", "production"]


class AppSettings(BaseSettings):
    """General application runtime settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = Field(default="development", description="Application environment.")
    log_level: LogLevel = Field(default="INFO", description="Logging severity level.")
    database_url: str = Field(
        default="sqlite:///./workspace/agent.db",
        description="Database connection URL.",
    )

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.upper()
        return value

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: object) -> object:
        if isinstance(value, str):
            return value.lower()
        return value


class LLMSettings(BaseSettings):
    """Provider-agnostic LLM runtime settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    llm_default_provider: str = Field(
        default="nvidia",
        description="Identifier of the default LLM provider.",
    )
    llm_timeout: float = Field(
        default=60.0,
        gt=0.0,
        le=600.0,
        description="Request timeout in seconds.",
    )
    llm_max_retries: int = Field(
        default=2,
        ge=0,
        le=10,
        description="Maximum number of retries for transient errors.",
    )


class NvidiaSettings(BaseSettings):
    """NVIDIA NIM provider-specific settings.

    No universal endpoint or model ID is hardcoded; values must be supplied
    explicitly via environment variables or configuration.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    nvidia_api_key: SecretStr | None = Field(
        default=None,
        description="NVIDIA NIM API key.",
    )
    nvidia_base_url: str | None = Field(
        default=None,
        description="Model/provider base URL from NVIDIA API Catalog instructions.",
    )
    nvidia_model: str | None = Field(
        default=None,
        description="Exact NVIDIA model identifier.",
    )

    @field_validator("nvidia_api_key", mode="before")
    @classmethod
    def _empty_key_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("nvidia_base_url", "nvidia_model", mode="before")
    @classmethod
    def _empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @property
    def is_configured(self) -> bool:
        """Return True only when all required NVIDIA settings are present."""
        has_key = self.nvidia_api_key is not None and bool(
            self.nvidia_api_key.get_secret_value().strip()
        )
        return has_key and bool(self.nvidia_base_url) and bool(self.nvidia_model)

    def missing_fields(self) -> list[str]:
        """Return names of required NVIDIA fields that are missing."""
        missing: list[str] = []
        if self.nvidia_api_key is None or not self.nvidia_api_key.get_secret_value().strip():
            missing.append("NVIDIA_API_KEY")
        if not self.nvidia_base_url:
            missing.append("NVIDIA_BASE_URL")
        if not self.nvidia_model:
            missing.append("NVIDIA_MODEL")
        return missing


class RoutingSettings(BaseSettings):
    """Configurable defaults for model routing, fallback, and benchmarking."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    routing_default_policy: str = Field(default="balanced")
    routing_enable_fallback: bool = Field(default=True)
    routing_max_fallback_attempts: int = Field(default=2, ge=0, le=5)
    routing_min_observations: int = Field(default=5, ge=1)
    routing_availability_cache_seconds: int = Field(default=300, ge=0)
    routing_allow_manual_override: bool = Field(default=True)


class OrchestrationSettings(BaseSettings):
    """Configurable defaults for Phase 5 DAG orchestration."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    orchestration_max_concurrent_tasks: int = Field(default=4, ge=1, le=64)
    orchestration_failure_policy: str = Field(default="continue_independent")
    orchestration_max_task_retries: int = Field(default=1, ge=0, le=5)
    orchestration_retry_backoff_seconds: float = Field(default=0.0, ge=0.0, le=60.0)


class Settings(BaseSettings):
    """Aggregate settings container for the application."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app: AppSettings = Field(default_factory=AppSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    nvidia: NvidiaSettings = Field(default_factory=NvidiaSettings)
    routing: RoutingSettings = Field(default_factory=RoutingSettings)
    orchestration: OrchestrationSettings = Field(default_factory=OrchestrationSettings)

    def safe_summary(self) -> dict[str, object]:
        """Return a log-safe dictionary summary with secrets redacted."""
        return {
            "app_env": self.app.app_env,
            "log_level": self.app.log_level,
            "database_url": self.app.database_url,
            "llm_default_provider": self.llm.llm_default_provider,
            "llm_timeout": self.llm.llm_timeout,
            "llm_max_retries": self.llm.llm_max_retries,
            "nvidia_configured": self.nvidia.is_configured,
            "nvidia_api_key": "***REDACTED***" if self.nvidia.nvidia_api_key else None,
            "nvidia_base_url": self.nvidia.nvidia_base_url,
            "nvidia_model": self.nvidia.nvidia_model,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance loaded from the environment/.env."""
    return Settings()
