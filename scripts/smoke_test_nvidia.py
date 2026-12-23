"""Optional smoke test for the configured NVIDIA NIM endpoint.

Never prints API keys and never sends repository contents.
"""

from __future__ import annotations

import sys

from app.config.settings import get_settings
from app.llm.base import LLMMessage, LLMRequest
from app.llm.exceptions import (
    ProviderAuthenticationError,
    ProviderError,
    ProviderNotConfiguredError,
    ProviderRateLimitError,
    ProviderTimeoutError,
)
from app.llm.providers.nvidia import NvidiaNIMProvider


def main() -> int:
    settings = get_settings()
    provider = NvidiaNIMProvider(
        nvidia_settings=settings.nvidia,
        llm_settings=settings.llm,
    )

    if not provider.is_configured():
        missing = ", ".join(settings.nvidia.missing_fields())
        print(f"NVIDIA NIM provider is not configured. Missing: {missing}")
        print("Set them in .env or environment variables and retry.")
        return 1

    request = LLMRequest(
        messages=[LLMMessage(role="user", content="Reply with the single word: OK")],
        max_tokens=16,
        temperature=0.0,
    )

    try:
        response = provider.generate(request)
    except ProviderNotConfiguredError as exc:
        print(f"[CONFIG ERROR] {exc}")
        return 1
    except ProviderAuthenticationError as exc:
        print(f"[AUTH ERROR] {exc}")
        return 2
    except ProviderRateLimitError as exc:
        print(f"[RATE LIMIT] {exc}")
        return 3
    except ProviderTimeoutError as exc:
        print(f"[TIMEOUT] {exc}")
        return 4
    except ProviderError as exc:
        print(f"[PROVIDER ERROR] {exc}")
        return 5

    print(f"Provider : {response.provider}")
    print(f"Model    : {response.model}")
    print(f"Latency  : {response.latency_ms} ms")
    print(f"Finish   : {response.finish_reason}")
    if response.usage:
        print(
            "Usage    : "
            f"prompt={response.usage.prompt_tokens}, "
            f"completion={response.usage.completion_tokens}, "
            f"total={response.usage.total_tokens}"
        )
    print(f"Response : {response.content.strip()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
