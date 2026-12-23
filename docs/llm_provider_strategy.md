# LLM Provider Strategy

## Hybrid Multi-Provider Design

Both Phase 1 infrastructure and the Phase 2 `PlanningLLM` depend exclusively on the provider-independent `LLMProvider` protocol (`app/llm/base.py`). Adding a second provider requires no changes to the Planning Engine or core schemas.

## NVIDIA NIM Integration

`NvidiaNIMProvider` uses a thin OpenAI-compatible `httpx` client:
- Minimal dependencies compatible with Python 3.12+ / 3.14 on Windows.
- Classifies authentication (`401/403`), rate-limit (`429`), model/request (`400/404/422`), invalid JSON, timeout, and network errors.
- Retries transient errors (`429`, `502`, `503`, `504`, timeouts, network errors) up to `LLM_MAX_RETRIES`.
- Never logs or exposes `NVIDIA_API_KEY`.

Models are discovered dynamically at https://build.nvidia.com/models?filters=nimType%3Anim_type_preview. Do not assume all listed models are free or support structured outputs.

## Planning Engine Integration

`PlanningLLM` calls `provider.generate_structured(request, schema)` and validates the returned payload with Pydantic (`PlannerOutput`). If a provider returns invalid JSON or an incomplete schema, `PlanningLLM` performs bounded retries (`max_schema_retries`) before raising `ValidationError`.
