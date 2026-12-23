"""Offline tests for ValidationEngine, ProvenanceManager, syntax, test runner & conflicts."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.execution.policy import ExecutionPolicy
from app.execution.runtime import UnifiedExecutionRuntime
from app.execution.workspace import WorkspaceManager
from app.schemas.planning import TaskContract
from app.storage.sqlite import SQLiteStorage
from app.validation.acceptance_evaluator import AcceptanceEvaluator
from app.validation.provenance import ProvenanceManager
from app.validation.schemas import ValidationRequest, ValidationStatus
from app.validation.validation_engine import ValidationEngine
from app.validation.validators import detect_integration_conflicts


def test_validation_engine_pass_syntax_fail_and_missing_artifact(tmp_path: Path) -> None:
    async def _run() -> None:
        storage = SQLiteStorage("sqlite:///:memory:")
        storage.initialize()
        try:
            wm = WorkspaceManager(tmp_path / "sandboxes", persistence=storage)
            ws = wm.create_workspace(project_id="p1", workspace_id="ws-v1")
            (Path(ws.path) / "good.py").write_text("def f():\n    return 1\n", encoding="utf-8")

            engine = ValidationEngine(wm, persistence=storage)

            # Scenario A: Valid artifact + syntax passes
            req_ok = ValidationRequest(
                project_id="p1",
                execution_id="exec-1",
                task_id="t1",
                workspace_id=ws.workspace_id,
                task_contract=TaskContract(
                    task_id="t1",
                    objective="Create good.py",
                    expected_outputs=["good.py"],
                    acceptance_criteria=["good.py is valid Python"],
                ),
            )
            res_ok = await engine.validate(req_ok)
            assert res_ok.status == ValidationStatus.PASSED
            assert len(res_ok.provenance_records) == 1
            assert len(storage.list_validation_results("exec-1")) == 1

            # Syntax error detected
            (Path(ws.path) / "bad.py").write_text("def broken(:\n", encoding="utf-8")
            req_bad = ValidationRequest(
                project_id="p1",
                execution_id="exec-1",
                task_id="t2",
                workspace_id=ws.workspace_id,
                task_contract=TaskContract(
                    task_id="t2",
                    objective="Create bad.py",
                    expected_outputs=["bad.py"],
                    acceptance_criteria=["bad.py parses"],
                ),
            )
            res_bad = await engine.validate(req_bad)
            assert res_bad.status == ValidationStatus.FAILED
            assert "syntax:bad.py" in res_bad.failed_checks

            # Missing artifact detected
            req_miss = ValidationRequest(
                project_id="p1",
                execution_id="exec-1",
                task_id="t3",
                workspace_id=ws.workspace_id,
                task_contract=TaskContract(
                    task_id="t3",
                    objective="Create missing.py",
                    expected_outputs=["missing.py"],
                ),
            )
            res_miss = await engine.validate(req_miss)
            assert res_miss.status == ValidationStatus.FAILED
            assert "struct:missing.py" in res_miss.failed_checks
        finally:
            storage.close()

    asyncio.run(_run())


def test_optional_tool_unavailable_is_skipped_and_llm_never_overrides(tmp_path: Path) -> None:
    async def _run() -> None:
        wm = WorkspaceManager(tmp_path / "sandboxes")
        ws = wm.create_workspace(project_id="p1", workspace_id="ws-tool")
        rt = UnifiedExecutionRuntime(wm, policy=ExecutionPolicy(allow_shell=True))
        engine = ValidationEngine(wm, execution_runtime=rt)
        res = await engine.validate(
            ValidationRequest(
                project_id="p1",
                execution_id="exec-2",
                task_id="t1",
                workspace_id=ws.workspace_id,
                task_contract=TaskContract(task_id="t1", objective="Check optional tool"),
                test_command_args=["nonexistent-orqestra-linter-xyz"],
                check_python_syntax=False,
            )
        )
        assert res.checks[0].status == ValidationStatus.SKIPPED

        # LLM note cannot override a failed deterministic check
        failed_det = AcceptanceEvaluator().evaluate(
            TaskContract(
                task_id="t1",
                objective="Obj",
                expected_outputs=["a.py"],
                acceptance_criteria=["a.py exists"],
            ),
            structural_checks=[res.checks[0].model_copy(update={"status": ValidationStatus.FAILED})],
            code_checks=[],
            test_checks=[],
            llm_notes="Looks great to me!",
        )
        assert any(c.status == ValidationStatus.FAILED for c in failed_det)
        llm_check = next(c for c in failed_det if c.is_llm_assisted)
        assert llm_check.status == ValidationStatus.WARNING

    asyncio.run(_run())


def test_provenance_hash_verification_invalidation_and_conflicts(tmp_path: Path) -> None:
    wm = WorkspaceManager(tmp_path / "sandboxes")
    ws1 = wm.create_workspace(project_id="p1", workspace_id="ws-a")
    ws2 = wm.create_workspace(project_id="p1", workspace_id="ws-b")
    f1 = Path(ws1.path) / "shared.py"
    f2 = Path(ws2.path) / "shared.py"
    f1.write_text("x = 1\n", encoding="utf-8")
    f2.write_text("x = 2\n", encoding="utf-8")

    # Integration conflict detected while preserving both outputs
    conflicts = detect_integration_conflicts(wm, ["ws-a", "ws-b"], ["shared.py"])
    assert conflicts == {"shared.py": ["ws-a", "ws-b"]}
    assert f1.exists() and f2.exists()

    # Provenance hash & invalidation lineage
    pm = ProvenanceManager()
    pm.register_artifact(
        artifact_id="art:base",
        project_id="p1",
        execution_id="exec-1",
        task_id="t1",
        workspace_id="ws-a",
        workspace_manager=wm,
        file_path="shared.py",
    )
    ok, _ = pm.verify_artifact("art:base", wm)
    assert ok is True

    # Tampered content detected
    f1.write_text("x = 999\n", encoding="utf-8")
    ok_after, msg = pm.verify_artifact("art:base", wm)
    assert ok_after is False
    assert "hash mismatch" in msg

    derived = Path(ws1.path) / "derived.py"
    derived.write_text("y = 2\n", encoding="utf-8")
    pm.register_artifact(
        artifact_id="art:derived",
        project_id="p1",
        execution_id="exec-1",
        task_id="t2",
        workspace_id="ws-a",
        workspace_manager=wm,
        file_path="derived.py",
        source_artifacts=["art:base"],
    )
    inv = pm.invalidate_artifact("art:base")
    assert inv == {"art:base", "art:derived"}
    assert pm.tasks_depending_on_artifacts({"art:base"}) == {"t2"}
