# Planning Engine (Phase 2)

The Planning Engine transforms a `ProjectRequest` into a validated, dependency-aware `PlanningResult` without executing code or modifying the target repository.

```mermaid
flowchart TD
    Req["ProjectRequest"] --> Repo["RepositoryContextAnalyzer (read-only)"]
    Req --> ReqA["RequirementAnalyzer"]
    Repo --> ReqA
    ReqA --> LLM["PlanningLLM (LLMProvider)"]
    Repo --> LLM
    LLM --> Decomp["TaskDecomposer"]
    Decomp --> Tasks["Task & TaskContract Lists"]
    Tasks --> DAGGen["DAGGenerator"]
    DAGGen --> DAGVal["DAG.validate_structure()"]
    DAGVal --> QVal["PlanningQualityValidator"]
    QVal --> Out["PlanningResult"]
```

## Components

- **`RepositoryContextAnalyzer`**: Read-only inspection of structure, languages, frameworks, manifests, entry points, tests, docs, and Git status. Excludes secrets (`.env`, `.pem`, `.key`, etc.), virtual environments, and oversized files. Never executes repo scripts.
- **`RequirementAnalyzer`**: Separates request requirements, repository facts, conflicts, ambiguities, missing information, and assumptions.
- **`PlanningLLM`**: Calls any `LLMProvider` using separate prompt templates (`app/planning/prompts.py`), validates output against `PlannerOutput`, and performs bounded schema retries.
- **`TaskDecomposer`**: Converts task drafts into `Task` and `TaskContract` objects without hardcoded specialist agent classes.
- **`DAGGenerator`**: Builds a versioned `DAG`, runs `DAG.validate_structure()`, and computes parallelizable execution levels.
- **`PlanningQualityValidator`**: Checks acceptance criteria, requirement coverage, artifact producer lineage, contract consistency, and unresolved questions.
- **`PlanningEngine`**: Public facade returning a serializable `PlanningResult`.
