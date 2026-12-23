"""Controlled workspace-confined filesystem operations."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from app.core.exceptions import ValidationError
from app.execution.policy import ExecutionPolicy, is_protected_secret_path
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOperationResult,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager
from app.schemas.execution import ArtifactReference


class FilesystemExecutor:
    """Executes safe, policy-checked filesystem operations inside an assigned workspace."""

    def __init__(self, workspace_manager: WorkspaceManager) -> None:
        self._workspaces = workspace_manager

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
            output: dict[str, Any] | None = None,
            artifacts: list[ArtifactReference] | None = None,
            error_category: str | None = None,
            error_message: str | None = None,
        ) -> ExecutionOperationResult:
            return ExecutionOperationResult(
                request_id=request.request_id,
                domain=ExecutionDomain.FILESYSTEM,
                operation=op,
                status=status,
                output=output or {},
                artifacts=artifacts or [],
                duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                error_category=error_category,
                error_message=error_message,
            )

        # Separate read / write / delete policy enforcement
        if op in {"list_dir", "read_file", "search_files", "search_contents", "stat"}:
            if not policy.allow_filesystem_read:
                return _done(
                    ExecutionOutcomeStatus.DENIED,
                    error_category="policy_denied",
                    error_message="Filesystem read operations are disabled by ExecutionPolicy.",
                )
        elif op in {"create_file", "update_file", "create_dir"}:
            if not policy.allow_filesystem_write:
                return _done(
                    ExecutionOutcomeStatus.DENIED,
                    error_category="policy_denied",
                    error_message="Filesystem write operations are disabled by ExecutionPolicy.",
                )
        elif op == "delete_file":
            if not policy.allow_filesystem_delete:
                return _done(
                    ExecutionOutcomeStatus.DENIED,
                    error_category="policy_denied",
                    error_message="Filesystem delete operations are disabled by ExecutionPolicy.",
                )
        else:
            return _done(
                ExecutionOutcomeStatus.FAILED,
                error_category="unsupported_operation",
                error_message=f"Unsupported filesystem operation '{op}'.",
            )

        rel_path = str(payload.get("path", ""))
        try:
            target = self._workspaces.resolve_path(request.workspace_id, rel_path)
            ws_root = Path(self._workspaces.require(request.workspace_id).path).resolve()
        except ValidationError as exc:
            return _done(
                ExecutionOutcomeStatus.POLICY_VIOLATION,
                error_category="path_violation",
                error_message=str(exc),
            )

        if not policy.allow_secret_access and is_protected_secret_path(target):
            return _done(
                ExecutionOutcomeStatus.POLICY_VIOLATION,
                error_category="secret_protected",
                error_message=f"Access to protected secret file '{rel_path}' is denied.",
            )

        try:
            if op == "list_dir":
                if not target.exists():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="not_found",
                        error_message=f"Directory not found: '{rel_path}'.",
                    )
                if not target.is_dir():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="not_a_directory",
                        error_message=f"Path is not a directory: '{rel_path}'.",
                    )
                entries = sorted(
                    [
                        {
                            "name": p.name,
                            "is_dir": p.is_dir(),
                            "size_bytes": p.stat().st_size if p.is_file() else None,
                        }
                        for p in target.iterdir()
                        if policy.allow_secret_access or not is_protected_secret_path(p)
                    ],
                    key=lambda e: e["name"],
                )
                return _done(ExecutionOutcomeStatus.SUCCEEDED, output={"entries": entries})

            if op == "stat":
                if not target.exists():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="not_found",
                        error_message=f"Path not found: '{rel_path}'.",
                    )
                st = target.stat()
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    output={
                        "path": target.relative_to(ws_root).as_posix(),
                        "is_dir": target.is_dir(),
                        "is_file": target.is_file(),
                        "size_bytes": st.st_size,
                        "modified_ts": st.st_mtime,
                    },
                )

            if op == "read_file":
                if not target.exists() or not target.is_file():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="not_found",
                        error_message=f"File not found: '{rel_path}'.",
                    )
                size = target.stat().st_size
                if size > policy.max_file_size_bytes:
                    return _done(
                        ExecutionOutcomeStatus.POLICY_VIOLATION,
                        error_category="file_too_large",
                        error_message=(
                            f"File size ({size} bytes) exceeds limit "
                            f"({policy.max_file_size_bytes} bytes)."
                        ),
                    )
                content = target.read_text(encoding="utf-8")
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    output={"path": rel_path, "content": content, "size_bytes": size},
                )

            if op == "create_dir":
                target.mkdir(parents=True, exist_ok=True)
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    output={"path": target.relative_to(ws_root).as_posix()},
                )

            if op in {"create_file", "update_file"}:
                content = str(payload.get("content", ""))
                encoded_len = len(content.encode("utf-8"))
                if encoded_len > policy.max_file_size_bytes:
                    return _done(
                        ExecutionOutcomeStatus.POLICY_VIOLATION,
                        error_category="file_too_large",
                        error_message=(
                            f"Content size ({encoded_len} bytes) exceeds limit "
                            f"({policy.max_file_size_bytes} bytes)."
                        ),
                    )
                overwrite = bool(payload.get("overwrite", False))
                if op == "create_file" and target.exists():
                    if not (overwrite and policy.allow_overwrite):
                        return _done(
                            ExecutionOutcomeStatus.POLICY_VIOLATION,
                            error_category="overwrite_denied",
                            error_message=(
                                f"File '{rel_path}' already exists; overwrite is not authorized."
                            ),
                        )
                if op == "update_file" and not target.exists():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="not_found",
                        error_message=f"Cannot update missing file: '{rel_path}'.",
                    )
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                rel_posix = target.relative_to(ws_root).as_posix()
                artifact = ArtifactReference(
                    artifact_id=f"fs:{request.workspace_id}:{rel_posix}",
                    name=target.name,
                    artifact_type="file_modified" if op == "update_file" else "file_created",
                    path_or_uri=rel_posix,
                    metadata={"size_bytes": encoded_len, "operation": op},
                )
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    output={"path": rel_posix, "size_bytes": encoded_len},
                    artifacts=[artifact],
                )

            if op == "delete_file":
                if not target.exists() or not target.is_file():
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="not_found",
                        error_message=f"File not found: '{rel_path}'.",
                    )
                rel_posix = target.relative_to(ws_root).as_posix()
                target.unlink()
                artifact = ArtifactReference(
                    artifact_id=f"fs:{request.workspace_id}:{rel_posix}:deleted",
                    name=target.name,
                    artifact_type="file_deleted",
                    path_or_uri=rel_posix,
                    metadata={"operation": op},
                )
                return _done(
                    ExecutionOutcomeStatus.SUCCEEDED,
                    output={"path": rel_posix, "deleted": True},
                    artifacts=[artifact],
                )

            if op == "search_files":
                pattern = str(payload.get("pattern", "*"))
                matches: list[str] = []
                for p in sorted(target.rglob(pattern)):
                    if p.is_file() and (policy.allow_secret_access or not is_protected_secret_path(p)):
                        if p.resolve().is_relative_to(ws_root):
                            matches.append(p.relative_to(ws_root).as_posix())
                return _done(ExecutionOutcomeStatus.SUCCEEDED, output={"matches": matches})

            if op == "search_contents":
                query = str(payload.get("query", ""))
                if not query:
                    return _done(
                        ExecutionOutcomeStatus.FAILED,
                        error_category="invalid_query",
                        error_message="search_contents requires a non-empty 'query'.",
                    )
                hits: list[dict[str, Any]] = []
                for cur_root, _, files in os.walk(target):
                    for fname in sorted(files):
                        fp = Path(cur_root) / fname
                        if not fp.resolve().is_relative_to(ws_root):
                            continue
                        if not policy.allow_secret_access and is_protected_secret_path(fp):
                            continue
                        if fp.stat().st_size > policy.max_file_size_bytes:
                            continue
                        try:
                            text = fp.read_text(encoding="utf-8", errors="ignore")
                        except OSError:
                            continue
                        for line_no, line in enumerate(text.splitlines(), start=1):
                            if query in line:
                                hits.append(
                                    {
                                        "path": fp.relative_to(ws_root).as_posix(),
                                        "line": line_no,
                                        "text": line[:200],
                                    }
                                )
                return _done(ExecutionOutcomeStatus.SUCCEEDED, output={"hits": hits})
        except OSError as exc:
            return _done(
                ExecutionOutcomeStatus.FAILED,
                error_category="io_error",
                error_message=str(exc),
            )

        return _done(
            ExecutionOutcomeStatus.FAILED,
            error_category="unsupported_operation",
            error_message=f"Unsupported filesystem operation '{op}'.",
        )
