"""Lightweight ProviderRegistry and ModelRegistry foundations."""

from __future__ import annotations

from app.llm.base import LLMProvider
from app.llm.exceptions import UnknownProviderError
from app.schemas.model import ModelProfile


class ProviderRegistry:
    """Registry mapping provider IDs to LLMProvider instances."""

    def __init__(self) -> None:
        self._providers: dict[str, LLMProvider] = {}

    def register(self, provider: LLMProvider) -> None:
        """Register or replace a provider implementation."""
        key = provider.provider_id.strip().lower()
        if not key:
            raise ValueError("Provider ID must not be empty.")
        self._providers[key] = provider

    def get(self, provider_id: str) -> LLMProvider:
        """Retrieve a registered provider by ID or raise UnknownProviderError."""
        key = provider_id.strip().lower()
        if key not in self._providers:
            raise UnknownProviderError(
                f"Unknown LLM provider '{provider_id}'. "
                f"Registered providers: {sorted(self._providers.keys())}"
            )
        return self._providers[key]

    def is_configured(self, provider_id: str) -> bool:
        """Return True if the provider is registered and configured."""
        return self.get(provider_id).is_configured()

    def list_providers(self) -> list[dict[str, object]]:
        """Report registered providers and their configuration/availability status."""
        return [
            {
                "provider_id": pid,
                "configured": provider.is_configured(),
                "metadata": provider.get_metadata(),
            }
            for pid, provider in sorted(self._providers.items())
        ]


class ModelRegistry:
    """Provider-independent registry for ModelProfile metadata."""

    def __init__(self) -> None:
        self._models: dict[tuple[str, str], ModelProfile] = {}

    @staticmethod
    def _key(provider: str, model_id: str) -> tuple[str, str]:
        return (provider.strip().lower(), model_id.strip())

    def register(self, profile: ModelProfile) -> None:
        """Register or update a ModelProfile."""
        self._models[self._key(profile.provider, profile.model_id)] = profile

    def get(self, provider: str, model_id: str) -> ModelProfile | None:
        """Retrieve a ModelProfile by (provider, model_id), or None if absent."""
        return self._models.get(self._key(provider, model_id))

    def list_models(self, provider: str | None = None) -> list[ModelProfile]:
        """List all registered models, optionally filtered by provider."""
        if provider is None:
            return list(self._models.values())
        target = provider.strip().lower()
        return [p for p in self._models.values() if p.provider.strip().lower() == target]

    def remove(self, provider: str, model_id: str) -> bool:
        """Remove a ModelProfile if present. Returns True if removed."""
        return self._models.pop(self._key(provider, model_id), None) is not None
