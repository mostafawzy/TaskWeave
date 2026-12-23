# Failure Analysis & Recovery Engine (Phase 7)

```mermaid
flowchart TD
    Fail["ValidationResult (FAILED / BLOCKED)"] --> FA["FailureAnalyzer"]
    FA --> Rec["FailureRecord\n(category, evidence, hypothesis, confidence)"]
    Rec --> RM["RecoveryManager\n(RecoveryPolicy budgets)"]
    RM --> H{"Human approval\ncategory?"}
    H -- "Yes" --> Esc["ESCALATE_HUMAN"]
    H -- "No" --> B{"Budget\nremaining?"}
    B -- "Yes (transient)" --> Retry["RETRY_TASK\n(exponential backoff)"]
    B -- "Yes (repairable)" --> Repair["REPAIR_TASK\n(scoped repair context)"]
    B -- "No" --> Replan{"allow_replan?"}
    Replan -- "Yes" --> RP["REPLAN"]
    Replan -- "No" --> Abort["ABORT_FAILED"]
```

- Distinguishes verified evidence from `root_cause_hypothesis` (with confidence score).
- Enforces both `max_attempts_per_task` and `max_total_execution_retries`.
- Never retries indefinitely or silently alters task objectives.
