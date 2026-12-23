# Model Intelligence, Registry & Dynamic Routing (Phase 4)

## 1. Model Registry Architecture

`app/models/registry.py` re-exports the single `ModelRegistry` from `app/llm/registry.py` (no duplicate registry).

```mermaid
flowchart TD
    Catalog["NVIDIA Candidate Catalog\n(Unverified)"] --> Reg["ModelRegistry\n(single source of truth)"]
    Manual["Verified ModelProfiles\n(any provider)"] --> Reg
    Reg --> DB["SQLiteStorage\n(model_profiles)"]
    Reg --> Matcher["CapabilityMatcher"]
```

## 2. Model Selection Lifecycle

```mermaid
flowchart TD
    Req["TaskContract / AgentSpec\n+ ModelRequirements"] --> Router["ModelRouter"]
    Reg["ModelRegistry"] --> Router
    Router --> Override{"Manual override?"}
    Override -- "Yes" --> Hard["Hard Eligibility Filter\n(category, availability, capabilities)"]
    Override -- "No" --> Hard
    Hard --> Empty{"Eligible candidates?"}
    Empty -- "No" --> NoModel["ModelSelectionResult\n(selected=False)"]
    Empty -- "Yes" --> Score["Deterministic Scoring\n(quality, capability, reliability, latency, cost)"]
    Score --> Policy["RoutingPolicy\n(balanced / quality_first / latency_first / cost_aware / reliability_first)"]
    Policy --> Selected["ModelSelectionResult\n(selected=True, explainable breakdown)"]
    Selected --> Factory["AgentFactory / AgentRuntime"]
```

## 3. Fallback Lifecycle

```mermaid
flowchart TD
    Fail["Model Failure"] --> Cat["Classify FailureCategory"]
    Cat --> NonRetry{"Auth / Context\nfailure?"}
    NonRetry -- "Yes" --> Abort["Abort (no blind retry)"]
    NonRetry -- "No" --> Retry{"Transient & retries\nremaining?"}
    Retry -- "Yes" --> Same["retry_same_model\n(respect Retry-After)"]
    Retry -- "No" --> ReSelect["ModelRouter.select()\nexcluding failed model(s)"]
    ReSelect --> Found{"Eligible fallback?"}
    Found -- "Yes" --> Switch["switch_model\n(preserve hard requirements)"]
    Found -- "No" --> Abort
```

## 4. Benchmarking Pipeline

```mermaid
flowchart LR
    DS["BenchmarkDataset\n(versioned)"] --> Runner["BenchmarkRunner"]
    Prov["LLMProvider"] --> Runner
    Runner --> Eval["Deterministic Evaluator"]
    Eval --> Metrics["BenchmarkMetrics\n(no fabricated values)"]
    Metrics --> Report["Markdown Report"]
    Runner --> Store["SQLiteStorage\n(benchmark_runs)"]
```

## Candidate Catalog Verification Notice
- All supplied NVIDIA model IDs in `app/models/catalog.py` are registered with:
  - `availability_status = UNVERIFIED`
  - `access_classification = UNKNOWN`
  - `context_window = None`
  - `tool_calling_support = None`
  - `structured_output_support = None`
- No model is claimed to be free, available, or benchmarked until verified with live credentials (`$env:RUN_NVIDIA_INTEGRATION_TESTS="1"; pytest -m integration`).

## Deferred
- DAG scheduling/execution, LangGraph orchestration, tool execution runtime, replanning, FastAPI dashboard, React UI, and the NTI website benchmark task.
