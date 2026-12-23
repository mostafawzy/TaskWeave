"""Initial NVIDIA candidate model catalog.

IMPORTANT:
- All entries are recorded as UNVERIFIED candidate catalog items.
- Do NOT mark them AVAILABLE, FREE_ENDPOINT, or assign unverified context windows,
  pricing, or tool-calling claims.
- Live verification must be performed explicitly with valid account credentials.
"""

from __future__ import annotations

from app.llm.registry import ModelRegistry
from app.schemas.model import (
    AccessClassification,
    AvailabilityStatus,
    CapabilityLevel,
    ModelCategory,
    ModelProfile,
)

_UNVERIFIED_SOURCE = "candidate_catalog_unverified"
_UNVERIFIED_LIMITATION = (
    "Unverified catalog entry: endpoint access, pricing/free tier, context window, "
    "and structured-output/tool-calling support have not been live-verified."
)


def _entry(
    model_id: str,
    category: ModelCategory,
    *,
    input_modalities: list[str] | None = None,
    output_modalities: list[str] | None = None,
    group: str,
) -> ModelProfile:
    family, _, name = model_id.partition("/")
    display = name or model_id
    in_mod = input_modalities or ["text"]
    out_mod = output_modalities or ["text"]
    return ModelProfile(
        model_id=model_id,
        provider="nvidia",
        display_name=display,
        internal_id=f"nvidia:{model_id}",
        model_family=family or None,
        category=category,
        description=f"Unverified NVIDIA candidate catalog model ({group}).",
        coding_capability=CapabilityLevel.UNKNOWN,
        reasoning_capability=CapabilityLevel.UNKNOWN,
        tool_calling_support=None,
        structured_output_support=None,
        context_window=None,
        supported_modalities=sorted(set(in_mod + out_mod)),
        input_modalities=in_mod,
        output_modalities=out_mod,
        access_classification=AccessClassification.UNKNOWN,
        availability_status=AvailabilityStatus.UNVERIFIED,
        availability="Unverified (requires live endpoint check).",
        limitations=[_UNVERIFIED_LIMITATION],
        metadata_source=_UNVERIFIED_SOURCE,
        last_verified=None,
        metadata={"catalog_group": group},
    )


def build_nvidia_candidate_catalog() -> list[ModelProfile]:
    """Return the initial list of unverified NVIDIA candidate ModelProfiles."""
    return [
        # General-purpose and coding candidates
        _entry("bigcode/starcoder2-15b", ModelCategory.CODING_LLM, group="general_and_coding"),
        _entry("google/gemma-3-12b-it", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("google/gemma-3-4b-it", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("minimaxai/minimax-m3.1-flash", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("moonshotai/kimi-k3.1-pro", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("qwen/qwen4-35b-a3b", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("stepfun-ai/step-5-preview", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("thinkingmachines/inkling-2-mini", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("thinkingmachines/inkling-2-small", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("z-ai/glm-5.3-flash", ModelCategory.GENERAL_LLM, group="general_and_coding"),
        _entry("poolside/laguna-xs-2.1", ModelCategory.CODING_LLM, group="general_and_coding"),
        # NVIDIA reasoning and multimodal candidates
        _entry("nvidia/cosmos-reason2-8b", ModelCategory.REASONING_LLM, group="reasoning_and_multimodal"),
        _entry(
            "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
            ModelCategory.MULTIMODAL_LLM,
            input_modalities=["text", "image", "audio"],
            output_modalities=["text"],
            group="reasoning_and_multimodal",
        ),
        _entry("nvidia/nemotron-3-ultra-550b-a55b", ModelCategory.REASONING_LLM, group="reasoning_and_multimodal"),
        _entry("nvidia/nemotron-3.5-bolt-e4b", ModelCategory.GENERAL_LLM, group="reasoning_and_multimodal"),
        _entry("nvidia/nemotron-3.5-decision-8b", ModelCategory.CLASSIFICATION, group="reasoning_and_multimodal"),
        _entry("nvidia/nemotron-3.5-lightning-30b-a3b", ModelCategory.GENERAL_LLM, group="reasoning_and_multimodal"),
        _entry(
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            ModelCategory.MULTIMODAL_LLM,
            input_modalities=["text", "image"],
            output_modalities=["text"],
            group="reasoning_and_multimodal",
        ),
        # Embedding and retrieval models
        _entry("nvidia/embed-qa-4", ModelCategory.EMBEDDING, output_modalities=["embedding"], group="embedding_and_retrieval"),
        _entry(
            "nvidia/llama-3.2-nv-embedqa-1b-v1",
            ModelCategory.EMBEDDING,
            output_modalities=["embedding"],
            group="embedding_and_retrieval",
        ),
        _entry("nvidia/nemotron-3.5-embed-1b", ModelCategory.EMBEDDING, output_modalities=["embedding"], group="embedding_and_retrieval"),
        _entry("nvidia/nemotron-3.5-embed-8b", ModelCategory.EMBEDDING, output_modalities=["embedding"], group="embedding_and_retrieval"),
        _entry("nvidia/nv-embedqa-mistral-7b-v2", ModelCategory.EMBEDDING, output_modalities=["embedding"], group="embedding_and_retrieval"),
        _entry(
            "nvidia/nvclip",
            ModelCategory.EMBEDDING,
            input_modalities=["text", "image"],
            output_modalities=["embedding"],
            group="embedding_and_retrieval",
        ),
        _entry("snowflake/arctic-embed-l", ModelCategory.EMBEDDING, output_modalities=["embedding"], group="embedding_and_retrieval"),
        _entry(
            "nvidia/llama-3.2-nemoretriever-1b-vlm-embed-v1",
            ModelCategory.EMBEDDING,
            input_modalities=["text", "image"],
            output_modalities=["embedding"],
            group="embedding_and_retrieval",
        ),
        # Safety, translation and specialized models
        _entry("fastino/gliner2-pii", ModelCategory.SPECIALIZED, group="safety_translation_specialized"),
        _entry(
            "nvidia/ai-synthetic-video-detector",
            ModelCategory.CLASSIFICATION,
            input_modalities=["video"],
            output_modalities=["classification"],
            group="safety_translation_specialized",
        ),
        _entry("nvidia/llama-3.1-nemoguard-8b-topic-control", ModelCategory.SAFETY, group="safety_translation_specialized"),
        _entry("nvidia/llama-3.1-nemotron-safety-guard-8b-v3", ModelCategory.SAFETY, group="safety_translation_specialized"),
        _entry("nvidia/riva-translate-4b-instruct-v2", ModelCategory.TRANSLATION, group="safety_translation_specialized"),
        _entry("nvidia/ising-calibration-1.5-31b", ModelCategory.SPECIALIZED, group="safety_translation_specialized"),
        _entry("perplexity-ai/pplx-decider-v1.3", ModelCategory.CLASSIFICATION, group="safety_translation_specialized"),
    ]


def register_nvidia_candidate_catalog(registry: ModelRegistry) -> int:
    """Register all unverified NVIDIA candidate models into `registry`."""
    entries = build_nvidia_candidate_catalog()
    for profile in entries:
        registry.register(profile)
    return len(entries)
