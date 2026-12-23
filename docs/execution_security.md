# Execution Security & Threat Model (Phase 6)

## Three Distinct Layers
1. **Agent capability authorization (`PermissionsManager`)**: Least-privilege, default-deny allowlist checked at execution time. Phase 6 execution capabilities (`filesystem_write`, `shell_execution`, `git_operations`) are only enabled when explicitly opted in (`enable_execution_runtime=True`).
2. **Execution policy validation (`ExecutionPolicy`)**: Separate read/write/delete flags, overwrite protection, file-size and output-size limits, command classification (`allowed` / `approval_required` / `denied`), protected secret files (`.env`, `.pem`, `.key`, etc.), blocked remote Git operations (`push`, `force_push`, `fetch`, `pull`), and approval-gated destructive Git operations.
3. **Process isolation**: Python and Shell commands run in separate subprocesses with sanitized environments (`build_sanitized_env()` strips `*KEY*`, `*SECRET*`, `*TOKEN*`, `*PASSWORD*`), Python isolated mode (`-I`), explicit timeouts, and kill-on-cancel/timeout.

## Honest Limitations (Not a Full OS Sandbox)
- Application-level policy checks and Python subprocesses are **not** equivalent to a hardened OS container, VM, or microVM sandbox.
- A permitted Python script or command can still consume CPU/memory/disk within host limits (Windows lacks POSIX `rlimit`).
- Residual risks remain for approved executables and scripts; untrusted code should be run in a dedicated container/VM in future deployments.
- Network access is disabled by policy and common download utilities (`curl`, `wget`, `Invoke-WebRequest`, etc.) are denied, though a raw Python script is not blocked at the OS firewall level.
