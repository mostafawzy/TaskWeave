"""NVIDIA NIM provider adapter using a thin OpenAI-compatible HTTP client.

Why a thin httpx adapter instead of LiteLLM?
- Keeps the core dependency footprint minimal and Windows/Python 3.14 friendly.
- Avoids coupling the application to LiteLLM internals.
- Gives explicit control over error classification, retries, timeouts, and secret redaction.
"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from app.config.settings import LLMSettings, NvidiaSettings
from app.core.logging import get_logger, redact_secrets
from app.llm.base import LLMRequest, LLMResponse, TokenUsage
from app.llm.exceptions import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderModelError,
    ProviderNetworkError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)

logger = get_logger("llm.providers.nvidia")


class NvidiaNIMProvider:
    """Adapter for NVIDIA NIM OpenAI-compatible chat completion endpoints."""

    def __init__(
        self,
        nvidia_settings: NvidiaSettings,
        llm_settings: LLMSettings | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = nvidia_settings
        self._llm_settings = llm_settings or LLMSettings()
        self._client = client

    @property
    def provider_id(self) -> str:
        return "nvidia"

    def is_configured(self) -> bool:
        """Return True only when API key, base URL, and model ID are configured."""
        return self._settings.is_configured

    def get_metadata(self) -> dict[str, Any]:
        """Return non-sensitive provider and model metadata."""
        return {
            "provider": self.provider_id,
            "configured": self.is_configured(),
            "base_url": self._settings.nvidia_base_url,
            "default_model": self._settings.nvidia_model,
            "timeout_seconds": self._llm_settings.llm_timeout,
            "max_retries": self._llm_settings.llm_max_retries,
        }

    def _endpoint_url(self) -> str:
        base = (self._settings.nvidia_base_url or "").rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    def _ensure_configured(self) -> tuple[str, str, str]:
        if not self.is_configured():
            missing = ", ".join(self._settings.missing_fields())
            raise ProviderNotConfiguredError(
                f"NVIDIA NIM provider is not configured. Missing: {missing}."
            )
        api_key = self._settings.nvidia_api_key.get_secret_value()  # type: ignore[union-attr]
        base_url = self._settings.nvidia_base_url or ""
        model = self._settings.nvidia_model or ""
        return api_key, base_url, model

    def _classify_http_error(self, response: httpx.Response, model: str) -> ProviderError:
        status = response.status_code
        body_text = redact_secrets(response.text[:300]) if response.text else ""
        if status in (401, 403):
            return ProviderAuthenticationError(
                f"NVIDIA authentication failed (HTTP {status}). Verify NVIDIA_API_KEY."
            )
        if status == 429:
            return ProviderRateLimitError(
                f"NVIDIA rate limit exceeded (HTTP 429) for model '{model}'."
            )
        if status in (400, 404, 422):
            return ProviderModelError(
                f"NVIDIA rejected request for model '{model}' (HTTP {status}): {body_text}"
            )
        return ProviderError(
            f"NVIDIA API error (HTTP {status}) for model '{model}': {body_text}"
        )

    def _build_payload(
        self,
        request: LLMRequest,
        model: str,
        schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": [msg.model_dump() for msg in request.messages],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "structured_output", "schema": schema},
            }
        elif request.response_format is not None:
            payload["response_format"] = request.response_format
        return payload

    def _execute(
        self,
        request: LLMRequest,
        schema: dict[str, Any] | None = None,
    ) -> LLMResponse:
        api_key, _base_url, default_model = self._ensure_configured()
        model = request.model or default_model
        url = self._endpoint_url()
        timeout = request.timeout or self._llm_settings.llm_timeout
        max_retries = self._llm_settings.llm_max_retries
        payload = self._build_payload(request, model, schema=schema)
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        last_error: ProviderError | None = None
        client = self._client or httpx.Client()
        owns_client = self._client is None

        try:
            for attempt in range(max_retries + 1):
                start = time.perf_counter()
                try:
                    response = client.post(url, json=payload, headers=headers, timeout=timeout)
                    latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

                    if response.status_code >= 400:
                        err = self._classify_http_error(response, model)
                        if response.status_code in (429, 502, 503, 504) and attempt < max_retries:
                            last_error = err
                            logger.warning(
                                "Transient error from NVIDIA (HTTP %d); retrying attempt %d/%d",
                                response.status_code,
                                attempt + 1,
                                max_retries,
                                extra={"event": "nvidia_retry", "error_category": err.category},
                            )
                            continue
                        raise err

                    try:
                        data = response.json()
                    except ValueError as exc:
                        raise ProviderError(
                            f"NVIDIA returned invalid JSON for model '{model}': "
                            f"{redact_secrets(response.text[:200])}"
                        ) from exc
                    return self._normalize_response(
                        data=data,
                        model=model,
                        latency_ms=latency_ms,
                        expect_json=schema is not None,
                    )
                except httpx.TimeoutException as exc:
                    last_error = ProviderTimeoutError(
                        f"NVIDIA request timed out after {timeout}s for model '{model}'."
                    )
                    if attempt < max_retries:
                        logger.warning(
                            "Timeout from NVIDIA; retrying attempt %d/%d",
                            attempt + 1,
                            max_retries,
                            extra={
                                "event": "nvidia_retry",
                                "error_category": last_error.category,
                            },
                        )
                        continue
                    raise last_error from exc
                except httpx.RequestError as exc:
                    last_error = ProviderNetworkError(
                        f"Network error contacting NVIDIA endpoint: {redact_secrets(str(exc))}"
                    )
                    if attempt < max_retries:
                        logger.warning(
                            "Network error from NVIDIA; retrying attempt %d/%d",
                            attempt + 1,
                            max_retries,
                            extra={
                                "event": "nvidia_retry",
                                "error_category": last_error.category,
                            },
                        )
                        continue
                    raise last_error from exc
        finally:
            if owns_client:
                client.close()

        raise last_error or ProviderError("NVIDIA request failed without a specific error.")

    def _normalize_response(
        self,
        data: dict[str, Any],
        model: str,
        latency_ms: float,
        expect_json: bool = False,
    ) -> LLMResponse:
        choices = data.get("choices") or []
        first_choice = choices[0] if choices else {}
        message = first_choice.get("message") or {}
        content = message.get("content") or ""
        finish_reason = first_choice.get("finish_reason")

        usage_raw = data.get("usage")
        usage = None
        if isinstance(usage_raw, dict):
            usage = TokenUsage(
                prompt_tokens=usage_raw.get("prompt_tokens"),
                completion_tokens=usage_raw.get("completion_tokens"),
                total_tokens=usage_raw.get("total_tokens"),
            )

        structured_output = None
        if expect_json and isinstance(content, str) and content.strip():
            try:
                parsed = json.loads(content)
                if isinstance(parsed, dict):
                    structured_output = parsed
            except json.JSONDecodeError:
                structured_output = None

        return LLMResponse(
            content=content,
            provider=self.provider_id,
            model=data.get("model") or model,
            usage=usage,
            latency_ms=latency_ms,
            finish_reason=finish_reason,
            request_id=data.get("id"),
            structured_output=structured_output,
            provider_metadata={
                "object": data.get("object"),
                "created": data.get("created"),
            },
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Generate a text completion via NVIDIA NIM."""
        return self._execute(request, schema=None)

    def generate_structured(
        self,
        request: LLMRequest,
        schema: dict[str, Any],
    ) -> LLMResponse:
        """Generate a structured JSON completion via NVIDIA NIM."""
        return self._execute(request, schema=schema)
