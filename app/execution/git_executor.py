"""Controlled GitExecutor confined to a workspace repository.

- Never modifies global Git config.
- Blocks automatic push and force-push.
- Requires human approval for destructive history operations.
- Never commits with a hardcoded 'Developer' identity.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

from app.core.exceptions import ValidationError
from app.execution.policy import ExecutionPolicy
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOperationResult,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager
from app.schemas.execution import ArtifactReference

_BLOCKED_REMOTE_OPS = frozenset({"push", "force_push", "fetch", "pull"})
_DESTRUCTIVE_GIT_OPS = frozenset({"reset", "rebase", "clean", "filter_branch"})


class GitExecutor:
    """Executes safe, boundary-checked Git operations on a workspace repository."""

    def __init__(self, workspace_manager: WorkspaceManager) -> None:
        self._workspaces = workspace_manager

    def _run_git(self, repo_root: Path, args: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(repo_root), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    def execute(
        self,
        request: ExecutionRequest,
        policy: ExecutionPolicy,
    ) -> ExecutionOperationResult:
        start = time.perf_counter()
        op = request.operation.strip().lower()
        payload = request.payload

        def _done(
            status: ExecutionOutcomeStatus,
            *,
            exit_code: int | None = None,
            stdout: str = "",
            stderr: str = "",
            output: dict[str, Any] | None = None,
            artifacts: list[ArtifactReference] | None = None,
            error_category: str | None = None,
            error_message: str | None = None,
        ) -> ExecutionOperationResult:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.GIT,
                operation=op,
                status=status,
                exit_code=exit_code,
                stdout=stdout[: policy.max_output_chars],
                stderr=stderr[: policy.max_output_chars],
                output=output or {},
                artifacts=artifacts or [],
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category=error_category,
                error_message=error_message,
            )

        if not policy.allow_git:
            return _done(
                ExecutionOutcomeStatus.DENIED,
                error_category="policy_denied",
                error_message="Git operations are disabled by ExecutionPolicy.",
            )

        if op in _BLOCKED_REMOTE_OPS:
            return _done(
                ExecutionOutcomeStatus.POLICY_VIOLATION,
                error_category="remote_git_blocked",
                error_message=f"Remote Git operation '{op}' is blocked by policy (no auto push/force-push).",
            )

        if op in _DESTRUCTIVE_GIT_OPS:
            if policy.require_approval_for_destructive_git and not request.human_approved:
                return _done(
                    ExecutionOutcomeStatus.APPROVAL_REQUIRED,
                    error_category="approval_required",
                    error_message=f"Destructive Git operation '{op}' requires human approval.",
                )

        ws = self._workspaces.require(request.workspace_id, project_id=request.project_id)
        repo_root = Path(ws.path).resolve()
        if not (repo_root / ".git").exists():
            return _done(
                ExecutionOutcomeStatus.FAILED,
                error_category="invalid_repository",
                error_message=f"Workspace '{request.workspace_id}' is not a Git repository.",
            )

        timeout = policy.resolve_timeout(request.timeout_seconds)

        try:
            if op == "status":
                proc = self._run_git(repo_root, ["status", "--short"], timeout)
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                )

            if op == "diff":
                proc = self._run_git(repo_root, ["diff"], timeout)
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                )

            if op == "log":
                count = int(payload.get("limit", 10))
                proc = self._run_git(
                    repo_root,
                    ["log", f"-n{max(1, min(count, 100))}", "--oneline"],
                    timeout,
                )
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                )

            if op == "changed_files":
                proc = self._run_git(repo_root, ["status", "--porcelain"], timeout)
                files = [line[3:].strip() for line in proc.stdout.splitlines() if len(line) > 3]
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    output={"changed_files": files},
                )

            if op == "create_branch":
                branch = str(payload.get("branch_name", "")).strip()
                if not branch:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="invalid_argument",
                        error_message="create_branch requires 'branch_name'.",
                    )
                proc = self._run_git(repo_root, ["checkout", "-b", branch], timeout)
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    output={"branch_name": branch},
                )

            if op == "switch_branch":
                branch = str(payload.get("branch_name", "")).strip()
                if not branch:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="invalid_argument",
                        error_message="switch_branch requires 'branch_name'.",
                    )
                proc = self._run_git(repo_root, ["checkout", branch], timeout)
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    output={"branch_name": branch},
                )

            if op == "stage_files":
                files = payload.get("files")
                if not isinstance(files, list) or not files:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="invalid_argument",
                        error_message="stage_files requires a non-empty list 'files'.",
                    )
                safe_rels: list[str] = []
                for f in files:
                    resolved = self._workspaces.resolve_path(request.workspace_id, str(f))
                    safe_rels.append(resolved.relative_to(repo_root).as_posix())
                proc = self._run_git(repo_root, ["add", "--", *safe_rels], timeout)
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED if proc.returncode == 0 else ExecutionOutcomeStatus.FAILED,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    output={"staged_files": safe_rels},
                )

            if op == "commit":
                if not policy.allow_git_commit:
                    return _done(
                        ExecutionOutcomeStatus.DENIED,
                        error_category="policy_denied",
                        error_message="Git commit is disabled by ExecutionPolicy.",
                    )
                message = str(payload.get("message", "")).strip()
                if not message:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="invalid_argument",
                        error_message="commit requires a non-empty 'message'.",
                    )
                # Ensure repository identity is configured (never hardcode 'Developer')
                name_proc = self._run_git(repo_root, ["config", "--get", "user.name"], timeout)
                email_proc = self._run_git(repo_root, ["config", "--get", "user.email"], timeout)
                if not name_proc.stdout.strip() or not email_proc.stdout.strip():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="missing_git_identity",
                        error_message=(
                            "Repository Git identity (user.name / user.email) is not configured."
                        ),
                    )
                # Detect unexpected unstaged modifications when committing
                if not payload.get("allow_unstaged", False):
                    unstaged = self._run_git(repo_root, ["diff", "--name-only"], timeout)
                    if unstaged.stdout.strip():
                        return _done(
                            ExecutionOutcomeStatus.POLICY_VIOLATION,
                            error_category="unexpected_changes",
                            error_message=(
                                "Unexpected unstaged changes detected before commit: "
                                f"{unstaged.stdout.strip()}"
                            ),
                        )
                proc = self._run_git(repo_root, ["commit", "-m", message], timeout)
                if proc.returncode != 0:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        exit_code=proc.returncode,
                        stdout=proc.stdout,
                        stderr=proc.stderr,
                        error_category="git_commit_failed",
                        error_message=proc.stderr.strip() or "Git commit failed.",
                    )
                sha_proc = self._run_git(repo_root, ["rev-parse", "HEAD"], timeout)
                commit_sha = sha_proc.stdout.strip()
                artifact = ArtifactReference(
                    artifact_id=f"git:commit:{commit_sha[:12]}",
                    name=f"commit-{commit_sha[:7]}",
                    artifact_type="git_commit",
                    path_or_uri=commit_sha,
                    metadata={"message": message},
                )
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    exit_code=0,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                    output={"commit_sha": commit_sha, "message": message},
                    artifacts=[artifact],
                )

            if op == "commit_metadata":
                rev = str(payload.get("rev", "HEAD"))
                proc = self._run_git(
                    repo_root,
                    ["show", "--no-patch", "--format=%H%n%an%n%ae%n%s", rev],
                    timeout,
                )
                if proc.returncode != 0:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        exit_code=proc.returncode,
                        stderr=proc.stderr,
                        error_category="git_error",
                        error_message=proc.stderr.strip(),
                    )
                lines = proc.stdout.splitlines()
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    exit_code=0,
                    output={
                        "sha": lines[0] if len(lines) > 0 else "",
                        "author_name": lines[1] if len(lines) > 1 else "",
                        "author_email": lines[2] if len(lines) > 2 else "",
                        "subject": lines[3] if len(lines) > 3 else "",
                    },
                )
        except ValidationError as exc:
            return _done(
                ExecutionOutcomeStatus.POLICY_VIOLATION,
                error_category="path_violation",
                error_message=str(exc),
            )
        except subprocess.TimeoutExpired:
            return _done(
                ExecutionOutcomeStatus.TIMEOUT,
                error_category="execution_timeout",
                error_message=f"Git operation '{op}' timed out after {timeout}s.",
            )

        return _done(
            ExecutionOutcomeStatus.FAILED,
            error_category="unsupported_operation",
            error_message=f"Unsupported Git operation '{op}'.",
        )
