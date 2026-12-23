"""Deterministic structural, Python syntax, and workspace integration-conflict validators."""

from __future__ import annotations

import ast
import time
from pathlib import Path

from app.core.exceptions import ValidationError
from app.execution.workspace import WorkspaceManager
from app.validation.provenance import compute_file_sha256
from app.validation.schemas import ValidationCheck, ValidationStatus


def validate_expected_artifacts(
    workspace_manager: WorkspaceManager,
    workspace_id: str,
    expected_paths: list[str],
) -> list[ValidationCheck]:
    """Verify every expected artifact exists inside the assigned workspace."""
    checks: list[ValidationCheck] = []
    for rel in expected_paths:
        start = time.perf_counter()
        try:
            resolved = workspace_manager.resolve_path(workspace_id, rel)
            exists = resolved.exists()
            checks.append(
                ValidationCheck(
                    check_id=f"struct:{rel}",
                    check_type="structural",
                    description=f"Verify expected artifact '{rel}' exists in workspace.",
                    status=ValidationStatus.PASSED if exists else ValidationStatus.FAILED,
                    validator_id="structural_artifact_exists",
                    expected_result="exists",
                    actual_result="exists" if exists else "missing",
                    error_details=None if exists else f"Missing expected artifact: '{rel}'.",
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            )
        except ValidationError as exc:
            checks.append(
                ValidationCheck(
                    check_id=f"struct:{rel}",
                    check_type="structural",
                    description=f"Verify expected artifact '{rel}' is inside workspace.",
                    status=ValidationStatus.FAILED,
                    validator_id="structural_path_safety",
                    expected_result="inside_workspace",
                    actual_result="outside_or_invalid",
                    error_details=str(exc),
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            )
    return checks


def validate_python_syntax(
    workspace_manager: WorkspaceManager,
    workspace_id: str,
    file_paths: list[str] | None = None,
) -> list[ValidationCheck]:
    """Validate Python syntax using `ast.parse` without executing target code."""
    ws = workspace_manager.require(workspace_id)
    root = Path(ws.path).resolve()

    targets: list[str]
    if file_paths is not None:
        targets = [p for p in file_paths if p.lower().endswith(".py")]
    else:
        targets = sorted(
            p.relative_to(root).as_posix()
            for p in root.rglob("*.py")
            if p.is_file() and ".git" not in p.parts
        )

    checks: list[ValidationCheck] = []
    for rel in targets:
        start = time.perf_counter()
        try:
            resolved = workspace_manager.resolve_path(workspace_id, rel)
            if not resolved.exists():
                checks.append(
                    ValidationCheck(
                        check_id=f"syntax:{rel}",
                        check_type="code",
                        description=f"Python syntax check for '{rel}'.",
                        status=ValidationStatus.SKIPPED,
                        validator_id="python_ast_syntax",
                        error_details=f"File not found: '{rel}'.",
                        duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                    )
                )
                continue
            source = resolved.read_text(encoding="utf-8")
            ast.parse(source, filename=rel)
            checks.append(
                ValidationCheck(
                    check_id=f"syntax:{rel}",
                    check_type="code",
                    description=f"Python syntax check for '{rel}'.",
                    status=ValidationStatus.PASSED,
                    validator_id="python_ast_syntax",
                    expected_result="valid_python_syntax",
                    actual_result="valid_python_syntax",
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            )
        except SyntaxError as exc:
            checks.append(
                ValidationCheck(
                    check_id=f"syntax:{rel}",
                    check_type="code",
                    description=f"Python syntax check for '{rel}'.",
                    status=ValidationStatus.FAILED,
                    validator_id="python_ast_syntax",
                    expected_result="valid_python_syntax",
                    actual_result="syntax_error",
                    error_details=f"SyntaxError at line {exc.lineno}: {exc.msg}",
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            )
        except ValidationError as exc:
            checks.append(
                ValidationCheck(
                    check_id=f"syntax:{rel}",
                    check_type="code",
                    description=f"Python syntax check for '{rel}'.",
                    status=ValidationStatus.FAILED,
                    validator_id="python_ast_syntax",
                    error_details=str(exc),
                    duration_ms=round((time.perf_counter() - start) * 1000.0, 2),
                )
            )
    return checks


def detect_integration_conflicts(
    workspace_manager: WorkspaceManager,
    workspace_ids: list[str],
    relative_paths: list[str],
) -> dict[str, list[str]]:
    """Detect conflicting modifications to the same file across isolated task workspaces.

    Returns mapping of `rel_path -> [workspace_ids]` for files with differing hashes.
    """
    conflicts: dict[str, list[str]] = {}
    for rel in relative_paths:
        hashes: dict[str, str] = {}
        for wid in workspace_ids:
            try:
                resolved = workspace_manager.resolve_path(wid, rel)
            except ValidationError:
                continue
            if resolved.exists() and resolved.is_file():
                hashes[wid] = compute_file_sha256(resolved)
        if len(set(hashes.values())) > 1:
            conflicts[rel] = sorted(hashes.keys())
    return conflicts
