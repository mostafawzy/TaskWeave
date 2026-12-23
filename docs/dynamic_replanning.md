# Dynamic Partial DAG Replanning (Phase 7)

`Replanner` (`app/validation/replanner.py`) replaces only the affected subgraph while preserving valid completed tasks and artifact provenance.

```mermaid
flowchart LR
    A["A (PRESERVED)"] --> B["B (FAILED)"]
    B --> D["D (INVALIDATED)"]
    A --> C["C (PRESERVED)"]
    C --> E["E (PRESERVED)"]
```

When `B` fails:
1. `compute_affected_subgraph()` finds `B` plus all transitive edge and artifact dependents (`{B, D}`).
2. Independent completed tasks (`{A, C, E}`) are retained untouched.
3. Replacement tasks are merged with retained tasks and checked for duplicate IDs, missing dependencies, and cycles.
4. Invalid proposed graphs are rejected; the previous valid DAG revision remains active.
