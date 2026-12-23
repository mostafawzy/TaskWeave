"""Configuration and secret redaction tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config.settings import AppSettings, LLMSettings, NvidiaSettings, Settings
from app.core.logging import redact_secrets


def test_default_settings_without_nvidia_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_BASE_URL", raising=False)
    monkeypatch.delenv("NVIDIA_MODEL", raising=False)

    settings = Settings(
        app=AppSettings(_env_file=None),
        llm=LLMSettings(_env_file=None),
        nvidia=NvidiaSettings(_env_file=None),
    )
    assert settings.app.app_env == "development"
    assert settings.app.log_level == "INFO"
    assert settings.llm.llm_default_provider == "nvidia"
    assert settings.nvidia.is_configured is False
    assert set(settings.nvidia.missing_fields()) == {
        "NVIDIA_API_KEY",
        "NVIDIA_BASE_URL",
        "NVIDIA_MODEL",
    }


def test_env_variable_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-secret-123456")
    monkeypatch.setenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
    monkeypatch.setenv("NVIDIA_MODEL", "meta/llama-3.1-8b-instruct")

    settings = Settings(
        app=AppSettings(_env_file=None),
        llm=LLMSettings(_env_file=None),
        nvidia=NvidiaSettings(_env_file=None),
    )
    assert settings.app.app_env == "testing"
    assert settings.app.log_level == "DEBUG"
    assert settings.nvidia.is_configured is True
    assert settings.nvidia.missing_fields() == []

    summary = settings.safe_summary()
    assert summary["nvidia_api_key"] == "***REDACTED***"
    assert "nvapi-test-secret-123456" not in str(summary)


def test_invalid_config_raises() -> None:
    with pytest.raises(ValidationError):
        AppSettings(_env_file=None, log_level="INVALID_LEVEL")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        LLMSettings(_env_file=None, llm_timeout=0)


def test_redact_secrets() -> None:
    raw = "Authorization: Bearer nvapi-abcdef1234567890 api_key=mysecretvalue"
    redacted = redact_secrets(raw)
    assert "nvapi-abcdef1234567890" not in redacted
    assert "mysecretvalue" not in redacted
    assert "***REDACTED***" in redacted


def test_structured_formatter_redacts_event_and_message() -> None:
    import json
    import logging
    from app.core.logging import StructuredJsonFormatter

    formatter = StructuredJsonFormatter()
    record = logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Using key nvapi-supersecret999999",
        args=(),
        exc_info=None,
    )
    rendered = formatter.format(record)
    parsed = json.loads(rendered)
    assert "nvapi-supersecret999999" not in parsed["event"]
    assert "nvapi-supersecret999999" not in parsed["message"]
    assert "***REDACTED***" in parsed["event"]
