# Unified Execution Runtime (Phase 6)

`UnifiedExecutionRuntime` provides a single policy-checked execution interface for dynamically instantiated agents to interact with an assigned workspace.

```mermaid
flowchart TD
    Req["ExecutionRequest"] --> RT["UnifiedExecutionRuntime"]
    RT --> Perm["1. PermissionsManager\n(capability authorization)"]
    Perm --> WS["2. WorkspaceManager\n(ownership & path safety)"]
    WS --> Pol["3. ExecutionPolicy\n(default-deny policy)"]
    Pol --> Disp["4. Operation Dispatcher"]
    Disp --> FS["FilesystemExecutor"]
    Disp --> PY["PythonExecutor\n(isolated subprocess)"]
    Disp --> SH["ShellExecutor\n(PowerShell arg list)"]
    Disp --> GIT["GitExecutor\n(no push / force-push)"]
    FS --> Out["ExecutionOperationResult\n+ Artifacts + Audit Events"]
    PY --> Out
    SH --> Out
    GIT --> Out
```

## Components
- **`app/execution/schemas.py`**: `ExecutionDomain`, `ExecutionOutcomeStatus`, `IsolationMode`, `WorkspaceRecord`, `ExecutionRequest`, `ExecutionOperationResult`, `ExecutionAuditEvent`.
- **`app/execution/policy.py`**: Default-deny `ExecutionPolicy`, command classification, secret path protection, and `build_sanitized_env()`.
- **`app/execution/workspace.py`**: `WorkspaceManager` (task-level isolation, symlink-escape rejection, cleanup, persistence recovery).
- **`app/execution/filesystem.py`**: `FilesystemExecutor` (`list_dir`, `read_file`, `create_file`, `update_file`, `delete_file`, `create_dir`, `search_files`, `search_contents`, `stat`).
- **`app/execution/python_executor.py`**: Subprocess `PythonExecutor` with `-I`, sanitized env, timeout, cancellation, and artifact detection.
- **`app/execution/shell_executor.py`**: Explicit PowerShell `ShellExecutor` on Windows with argument-list execution and command classification.
- **`app/execution/git_executor.py`**: Boundary-checked `GitExecutor` (blocks remote push/force-push, requires approval for destructive history ops, preserves configured repo identity).
- **`app/execution/runtime.py`**: `UnifiedExecutionRuntime` central async dispatcher.

## Deferred Work
- Phase 7 validation and replanning.
- FastAPI dashboard, React UI, WebSocket/SSE.
- Container/VM/OS-level sandboxing beyond subprocess isolation.
