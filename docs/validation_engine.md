# Validation Engine (Phase 7)

`ValidationEngine` (`app/validation/validation_engine.py`) verifies actual workspace state rather than trusting an agent's self-reported success.

```mermaid
flowchart TD
    Req["ValidationRequest"] --> Struct["Structural Checks\n(expected artifacts inside workspace)"]
    Struct --> Prov["ProvenanceManager\n(register SHA-256 hashes)"]
    Prov --> Code["Python AST Syntax Checks\n(no arbitrary exec)"]
    Code --> Tests["RuntimeTestRunner\n(via UnifiedExecutionRuntime)"]
    Tests --> Acc["AcceptanceEvaluator\n(deterministic; LLM notes never override)"]
    Acc --> Res["ValidationResult\n(PASSED / FAILED / WARNING / BLOCKED / SKIPPED)"]
```

- Missing optional CLI tools produce `SKIPPED` (never a false pass).
- `ValidationStatus` is kept distinct from `TaskStatus`, `TaskExecutionStatus`, and `AgentLifecycleState`.
- Persists results in `validation_results` table via `ValidationRepository`.
