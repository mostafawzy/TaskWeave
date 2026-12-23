# Artifact Provenance (Phase 7)

`ProvenanceManager` (`app/validation/provenance.py`) tracks append-only artifact versions with SHA-256 content hashes and source lineage.

```mermaid
flowchart TD
    Base["art:base (v1, sha256)"] --> Derived["art:derived (v1, source=art:base)"]
    Base -- "tampered / invalidated" --> Inv["invalidate_artifact()"]
    Inv --> Mark1["art:base invalidated=True"]
    Inv --> Mark2["art:derived invalidated=True"]
    Mark2 --> Tasks["tasks_depending_on_artifacts() -> replan seeds"]
```

- Verifies both workspace containment (`WorkspaceManager.resolve_path()`) and exact SHA-256 match.
- Never overwrites prior artifact version records.
- Persists to `artifact_provenance` indexed by `artifact_id`.
