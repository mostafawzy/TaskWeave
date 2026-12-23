"""Application exception hierarchy."""

from __future__ import annotations

from typing import Any


class AgentBaseError(Exception):
    """Base exception for all application errors."""

    category: str = "application_error"

    def __init__(
        self,
        message: str,
        *,
        category: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if category is not None:
            self.category = category
        self.details = details or {}

    def __str__(self) -> str:
        return self.message


class ConfigurationError(AgentBaseError):
    """Raised when application or provider configuration is invalid or missing."""

    category = "configuration_error"


class ValidationError(AgentBaseError):
    """Raised when domain schema or DAG validation fails."""

    category = "validation_error"


class PersistenceError(AgentBaseError):
    """Raised when database initialization or storage operations fail."""

    category = "persistence_error"


class ProviderError(AgentBaseError):
    """Base exception for LLM provider errors."""

    category = "provider_error"


class ProviderNotConfiguredError(ProviderError):
    """Raised when a requested provider is missing required credentials or config."""

    category = "provider_not_configured"


class UnknownProviderError(ProviderError):
    """Raised when a provider identifier is not registered."""

    category = "unknown_provider"


class ProviderAuthenticationError(ProviderError):
    """Raised when provider authentication fails (e.g., invalid/expired API key)."""

    category = "provider_auth_error"


class ProviderRateLimitError(ProviderError):
    """Raised when a provider returns a rate-limit response (HTTP 429)."""

    category = "provider_rate_limit"


class ProviderTimeoutError(ProviderError):
    """Raised when a provider request exceeds the configured timeout."""

    category = "provider_timeout"


class ProviderNetworkError(ProviderError):
    """Raised when a network/connection error occurs while contacting a provider."""

    category = "provider_network_error"


class ProviderModelError(ProviderError):
    """Raised when a provider rejects the model or request payload."""

    category = "provider_model_error"
