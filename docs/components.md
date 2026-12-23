# Components

## Phases 1–5 (Closed)
- Foundation (`app/config/`, `app/core/`, `app/schemas/`, `app/llm/`, `app/storage/`).
- Planning Engine (`app/planning/`).
- Dynamic Agent Factory & Runtime (`app/agents/`).
- Model Intelligence, Routing & Benchmarking (`app/models/`, `app/benchmarks/`).
- DAG Orchestration Engine (`app/orchestration/`).

## Phase 6 — Unified Execution Runtime
- `app/execution/schemas.py`: Request, result, workspace, and audit schemas.
- `app/execution/policy.py`: Default-deny `ExecutionPolicy`, secret protection, sanitized env, shell command classifier.
- `app/execution/workspace.py`: `WorkspaceManager` (`isolated_dir`, `git_worktree`, `shared`, path/symlink protection, cleanup, recovery).
- `app/execution/filesystem.py`: `FilesystemExecutor`.
- `app/execution/python_executor.py`: Isolated subprocess `PythonExecutor`.
- `app/execution/shell_executor.py`: Explicit PowerShell `ShellExecutor`.
- `app/execution/git_executor.py`: Controlled `GitExecutor` (no push/force-push, repo identity required).
- `app/execution/runtime.py`: `UnifiedExecutionRuntime`.
- Backward-compatible hooks in `app/agents/permissions.py`, `app/agents/runtime.py`, `app/agents/factory.py`, `app/orchestration/engine.py`, `app/storage/interfaces.py`, `app/storage/sqlite.py`.

## Deferred
- Validation & replanning (Phase 7), FastAPI & React UI (Phase 8), OS/container sandboxing, NTI benchmark.
