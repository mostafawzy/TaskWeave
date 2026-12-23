# Workspace Management (Phase 6)

`WorkspaceManager` (`app/execution/workspace.py`) provides isolated directories and Git worktrees keyed by `workspace_id` and bound to `project_id`, `execution_id`, and `task_id`.

## Isolation Strategies
- **`isolated_dir`** *(default for temporary task workspaces)*: Dedicated directory under `base_dir/<workspace_id>`. Prevents concurrent DAG tasks from overwriting each other's files.
- **`git_worktree`**: Creates an isolated Git worktree and branch (`orqestra/<workspace_id>`) from `base_repo_path` so parallel tasks operate on separate working trees of the same repository.
- **`shared`**: Explicit existing directory path (never marked temporary).

## Path Safety
Every relative path goes through `WorkspaceManager.resolve_path()`:
1. Rejects absolute paths.
2. Rejects `..` path traversal.
3. Calls `.resolve()` and verifies `.is_relative_to(root)` to block symlink escapes.

## Recovery & Cleanup
- Workspace metadata is persisted via `ExecutionRuntimeRepository` (`workspaces` table) so metadata survives restarts.
- Temporary workspaces and Git worktrees are cleaned up by `OrchestrationEngine` in a `finally` block upon task completion, failure, or cancellation.
- Future integration of isolated task worktrees into a target branch belongs to Phase 7 (validation/integration) or explicit Git merge workflows.
