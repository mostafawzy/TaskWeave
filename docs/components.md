# Components

## Phase 1–3 (Closed)
- Foundation (`app/config/`, `app/core/`, `app/schemas/`, `app/llm/`, `app/storage/`).
- Planning Engine (`app/planning/`).
- Dynamic Agent Factory & Runtime (`app/agents/`).

## Phase 4 — Model Intelligence & Dynamic Routing
- `app/models/registry.py`: Re-exports `ModelRegistry` (single source of truth).
- `app/models/catalog.py`: 33 unverified NVIDIA candidate models categorized across general/coding, reasoning/multimodal, embedding/retrieval, and safety/translation/specialized.
- `app/models/policies.py`: `RoutingPolicy`, `ScoreWeights`, `TaskComplexity`, `BUILTIN_POLICIES`, `classify_task_complexity`.
- `app/models/capability_matcher.py`: Hard eligibility filtering & soft preference scoring (unknown never treated as supported).
- `app/models/scoring.py`: Deterministic normalized scoring (missing history never treated as perfect).
- `app/models/performance.py`: `ModelOutcome`, `ModelPerformanceStats`, `ModelPerformanceTracker`.
- `app/models/router.py`: `ModelRouter`, `ModelSelectionResult` with structured JSON logging.
- `app/models/fallback.py`: `FailureCategory`, `FallbackDecision`, `FallbackManager`.
- `app/benchmarks/`: `dataset.py`, `evaluator.py`, `metrics.py`, `runner.py`, `reports.py`.
- `app/agents/factory.py`: Optional `model_router` dependency injection preserving manual overrides.
- `app/storage/sqlite.py`: Additive tables `model_profiles`, `routing_decisions`, `model_outcomes`, `benchmark_runs`.

## Deferred
- DAG scheduling/execution, LangGraph orchestration, execution tools, replanning, FastAPI, React UI, NTI benchmark.
