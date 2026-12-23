# DAG Versioning (Phase 7)

`DAGRevisionManager` (`app/validation/dag_revision.py`) maintains an immutable, append-only chain of validated `DAGRevision` records.

- Records `revision_id`, `parent_revision_id`, `revision_number`, `reason`, `source_failure_ids`, `added_tasks`, `removed_or_superseded_tasks`, `retained_tasks`, `invalidated_tasks`, and SHA-256 `dag_checksum`.
- Never overwrites an earlier revision.
- Validates structure (`DAG.validate_structure()`) before persisting or activating any revision.
- Persists to `dag_revisions` indexed by `execution_id`.
