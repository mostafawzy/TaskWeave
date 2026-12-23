# LLM Provider Strategy

## Hybrid Multi-Provider Design

The rest of the application depends only on `LLMProvider`, `LLMRequest`, and `LLMResponse` (`app/llm/base.py`). Provider-specific details stay inside adapters and `LLMResponse.provider_metadata`.

## Why a Thin `httpx` Adapter for NVIDIA NIM?

Instead of introducing LiteLLM as a hard dependency in Phase 1, `NvidiaNIMProvider` uses `httpx` against NVIDIA's OpenAI-compatible chat completions endpoint:

- Minimal dependencies and clean compatibility with Python 3.12+ / 3.14 on Windows.
- Explicit classification of authentication (`401/403`), rate-limit (`429`), model/request (`400/404/422`), timeout, and network errors.
- Bounded retries for transient failures (`429`, timeouts, network errors).
- Strict secret redaction so API keys never appear in logs or exceptions.

## Configuration & Free Endpoint Limitations

Models are discovered dynamically from https://build.nvidia.com/models?filters=nimType%3Anim_type_preview.

- Do not assume all listed models are free, stable, or support tool calling / structured output.
- No universal endpoint or model ID is hardcoded; set `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, and `NVIDIA_MODEL` in `.env`.
- The app starts and all unit tests pass without an NVIDIA API key.

## Adding a Future Provider

1. Create `app/llm/providers/<provider>.py` implementing the `LLMProvider` protocol.
2. Add provider-specific settings in `app/config/settings.py`.
3. Register the provider instance with `ProviderRegistry`.
4. Register any known `ModelProfile` entries in `ModelRegistry`.
