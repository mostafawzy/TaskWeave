"""Tests for FilesystemExecutor, path safety, secret protection, and size limits."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.execution.policy import ExecutionPolicy
from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.schemas import (
    ExecutionDomain,
    ExecutionOutcomeStatus,
    ExecutionRequest,
)
from app.execution.workspace import WorkspaceManager


def _run(coro: object) -> object:
    return asyncio.run(coro)  # type: ignore[arg-type]


def test_filesystem_crud_search_and_artifacts(tmp_path: Path) -> None:
    wm = WorkspaceManager(tmp_path / "sandboxes")
    ws = wm.create_workspace(project_id="p1", workspace_id="ws-1")
    policy = ExecutionPolicy(
        allow_filesystem_read=True,
        allow_filesystem_write=True,
        allow_filesystem_delete=True,
    )
    rt = UnifiedExecutionRuntime(wm, policy=policy)

    create_res = _run(
        rt.execute(
            ExecutionRequest(
                request_id="r1",
                domain=ExecutionDomain.FILESYSTEM,
                operation="create_file",
                payload={"path": "src/hello.py", "content": "print('hello')\n"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert create_res.status == ExecutionOutcomeStatus.SUCCEEDED  # type: ignore[attr-defined]
    assert len(create_res.artifacts) == 1  # type: ignore[attr-defined]

    # Overwrite blocked unless allowed
    ow_res = _run(
        rt.execute(
            ExecutionRequest(
                request_id="r2",
                domain=ExecutionDomain.FILESYSTEM,
                operation="create_file",
                payload={"path": "src/hello.py", "content": "new", "overwrite": True},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert ow_res.status == ExecutionOutcomeStatus.POLICY_VIOLATION  # type: ignore[attr-defined]

    read_res = _run(
        rt.execute(
            ExecutionRequest(
                request_id="r3",
                domain=ExecutionDomain.FILESYSTEM,
                operation="read_file",
                payload={"path": "src/hello.py"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert read_res.status == ExecutionOutcomeStatus.SUCCEEDED  # type: ignore[attr-defined]
    assert "hello" in read_res.output["content"]  # type: ignore[attr-defined]

    search_res = _run(
        rt.execute(
            ExecutionRequest(
                request_id="r4",
                domain=ExecutionDomain.FILESYSTEM,
                operation="search_contents",
                payload={"path": "", "query": "hello"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert len(search_res.output["hits"]) == 1  # type: ignore[attr-defined]

    upd_res = _run(
        rt.execute(
            ExecutionRequest(
                request_id="r5",
                domain=ExecutionDomain.FILESYSTEM,
                operation="update_file",
                payload={"path": "src/hello.py", "content": "print('updated')\n"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert upd_res.status == ExecutionOutcomeStatus.SUCCEEDED  # type: ignore[attr-defined]

    del_res = _run(
        rt.execute(
            ExecutionRequest(
                request_id="r6",
                domain=ExecutionDomain.FILESYSTEM,
                operation="delete_file",
                payload={"path": "src/hello.py"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert del_res.status == ExecutionOutcomeStatus.SUCCEEDED  # type: ignore[attr-defined]


def test_filesystem_security_traversal_secrets_and_size_limit(tmp_path: Path) -> None:
    wm = WorkspaceManager(tmp_path / "sandboxes")
    ws = wm.create_workspace(project_id="p1", workspace_id="ws-sec")
    (Path(ws.path) / ".env").write_text("SECRET=abc", encoding="utf-8")
    policy = ExecutionPolicy(
        allow_filesystem_read=True,
        allow_filesystem_write=True,
        max_file_size_bytes=20,
    )
    rt = UnifiedExecutionRuntime(wm, policy=policy)

    # Path traversal rejected
    trav = _run(
        rt.execute(
            ExecutionRequest(
                request_id="t1",
                domain=ExecutionDomain.FILESYSTEM,
                operation="read_file",
                payload={"path": "../escape.txt"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert trav.status == ExecutionOutcomeStatus.POLICY_VIOLATION  # type: ignore[attr-defined]

    # Secret file protected
    sec = _run(
        rt.execute(
            ExecutionRequest(
                request_id="t2",
                domain=ExecutionDomain.FILESYSTEM,
                operation="read_file",
                payload={"path": ".env"},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert sec.status == ExecutionOutcomeStatus.POLICY_VIOLATION  # type: ignore[attr-defined]
    assert sec.error_category == "secret_protected"  # type: ignore[attr-defined]

    # Oversized file rejected
    big = _run(
        rt.execute(
            ExecutionRequest(
                request_id="t3",
                domain=ExecutionDomain.FILESYSTEM,
                operation="create_file",
                payload={"path": "big.txt", "content": "X" * 100},
                workspace_id=ws.workspace_id,
                project_id="p1",
            )
        )
    )
    assert big.status == ExecutionOutcomeStatus.POLICY_VIOLATION  # type: ignore[attr-defined]
    assert big.error_category == "file_too_large"  # type: ignore[attr-defined]
