"""Offline tests for Phase 2 — Planning Engine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.llm.base import LLMRequest, LLMResponse, TokenUsage
from app.llm.exceptions import ProviderTimeoutError
from app.planning.dag_generator import DAGGenerator
from app.planning.engine import PlanningEngine
from app.planning.planner_llm import PlannedTaskDraft, PlannerOutput, PlanningLLM
from app.planning.quality_validator import PlanningQualityValidator
from app.planning.repository_analyzer import RepositoryContextAnalyzer
from app.planning.requirement_analyzer import RequirementAnalyzer
from app.planning.task_decomposer import TaskDecomposer
from app.schemas.planning import ProjectRequest


class _SequenceMockProvider:
    """Mock LLMProvider returning queued responses or raising queued exceptions."""

    def __init__(self, responses: list[LLMResponse | Exception]) -> None:
        self._responses = list(responses)
        self.calls = 0

    @property
    def provider_id(self) -> str:
        return "mock-planner"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        raise NotImplementedError

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        idx = min(self.calls, len(self._responses) - 1)
        self.calls += 1
        item = self._responses[idx]
        if isinstance(item, Exception):
            raise item
        return item

    def get_metadata(self) -> dict[str, Any]:
        return {"provider": self.provider_id, "configured": True}


def _sample_request(repo_path: str | None = None) -> ProjectRequest:
    return ProjectRequest(
        project_id="proj-demo",
        request_id="req-001",
        user_objective="Build a small CLI task tracker",
        project_description="Add commands to create and list tasks.",
        target_repository_path=repo_path,
        functional_requirements=["Create task items", "List task items"],
        non_functional_requirements=["Unit tests pass offline"],
        acceptance_criteria=["CLI creates and lists tasks accurately"],
    )


# --- ProjectRequest ---
def test_project_request_validation_and_serialization() -> None:
    req = _sample_request()
    raw = req.model_dump_json()
    restored = ProjectRequest.model_validate_json(raw)
    assert restored.project_id == "proj-demo"

    with pytest.raises(PydanticValidationError):
        ProjectRequest(project_id="   ", request_id="r1", user_objective="obj")
    with pytest.raises(PydanticValidationError):
        ProjectRequest(
            project_id="p1",
            request_id="r1",
            user_objective="obj",
            unexpected_field="nope",  # type: ignore[call-arg]
        )


# --- RepositoryContextAnalyzer ---
def test_repo_analyzer_empty_and_invalid_path(tmp_path: Path) -> None:
    analyzer = RepositoryContextAnalyzer()
    empty_ctx = analyzer.analyze(tmp_path)
    assert empty_ctx.is_empty is True

    with pytest.raises(ValidationError):
        analyzer.analyze(tmp_path / "does-not-exist")


def test_repo_analyzer_python_exclusions_and_readonly(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\ndependencies = ["pydantic"]\n', encoding="utf-8")
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_main.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (tmp_path / ".env").write_text("NVIDIA_API_KEY=nvapi-secret\n", encoding="utf-8")
    (tmp_path / "secret.pem").write_text("PRIVATE KEY", encoding="utf-8")
    venv_dir = tmp_path / ".venv"
    venv_dir.mkdir()
    (venv_dir / "ignored.py").write_text("x = 1\n", encoding="utf-8")

    # Large file exceeding max_file_size_bytes
    (tmp_path / "README.md").write_text("A" * 200, encoding="utf-8")

    analyzer = RepositoryContextAnalyzer(max_file_size_bytes=120)
    ctx = analyzer.analyze(tmp_path)

    assert ctx.is_empty is False
    assert "Python" in ctx.languages
    assert "Pydantic" in ctx.frameworks
    assert "pyproject.toml" in ctx.dependency_manifests
    assert "main.py" in ctx.entry_points
    assert "tests/test_main.py" in ctx.test_files
    assert ".env" not in ctx.directory_tree
    assert "secret.pem" not in ctx.directory_tree
    assert ".venv/ignored.py" not in ctx.directory_tree
    assert any(".env" in s for s in ctx.skipped_files)
    assert any("README.md" in s for s in ctx.skipped_files)
    # Confirm read-only: secret file untouched
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "NVIDIA_API_KEY=nvapi-secret\n"


def test_repo_analyzer_js_repo(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"dependencies": {"react": "^18.0.0"}}\n', encoding="utf-8")
    (tmp_path / "index.js").write_text("console.log('hi');\n", encoding="utf-8")
    ctx = RepositoryContextAnalyzer().analyze(tmp_path)
    assert "JavaScript" in ctx.languages
    assert "React" in ctx.frameworks
    assert "package.json" in ctx.dependency_manifests


# --- RequirementAnalyzer ---
def test_requirement_analyzer_ambiguity_assumption_and_conflict(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("pass\n", encoding="utf-8")
    repo_ctx = RepositoryContextAnalyzer().analyze(tmp_path)
    req = ProjectRequest(
        project_id="p1",
        request_id="r1",
        user_objective="Build API with appropriate caching, etc.",
        preferred_technologies=["go"],
    )
    analysis = RequirementAnalyzer().analyze(req, repo_ctx)
    assert len(analysis.functional_requirements) == 1
    assert analysis.assumptions  # Fell back to user_objective
    assert analysis.ambiguities  # Caught "appropriate" / "etc"
    assert analysis.conflicts  # Go requested vs Python repo
    assert analysis.missing_information  # No acceptance criteria


# --- PlanningLLM ---
def test_planning_llm_retry_then_valid() -> None:
    valid_payload = {
        "tasks": [
            {
                "id": "t1",
                "title": "Implement feature",
                "objective": "Create CLI module",
                "acceptance_criteria": ["CLI runs"],
                "requirement_ids": ["FR-1", "FR-2", "NFR-1"],
            }
        ],
        "assumptions": [],
        "unresolved_questions": [],
    }
    provider = _SequenceMockProvider(
        [
            LLMResponse(content="not json", provider="mock-planner", model="m1"),
            LLMResponse(
                content=json.dumps(valid_payload),
                provider="mock-planner",
                model="m1",
                structured_output=valid_payload,
                usage=TokenUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            ),
        ]
    )
    llm = PlanningLLM(provider=provider, max_schema_retries=1)
    req = _sample_request()
    repo_ctx = RepositoryContextAnalyzer().analyze(None)
    reqs = RequirementAnalyzer().analyze(req, repo_ctx)
    envelope = llm.generate_plan(req, repo_ctx, reqs)
    assert provider.calls == 2
    assert envelope.output.tasks[0].id == "t1"
    assert envelope.token_usage is not None and envelope.token_usage.total_tokens == 30


def test_planning_llm_retry_exhaustion_and_timeout() -> None:
    bad_provider = _SequenceMockProvider(
        [
            LLMResponse(content="", provider="mock-planner", model="m1"),
            LLMResponse(content="{}", provider="mock-planner", model="m1"),
        ]
    )
    req = _sample_request()
    repo_ctx = RepositoryContextAnalyzer().analyze(None)
    reqs = RequirementAnalyzer().analyze(req, repo_ctx)
    with pytest.raises(ValidationError):
        PlanningLLM(provider=bad_provider, max_schema_retries=1).generate_plan(req, repo_ctx, reqs)

    timeout_provider = _SequenceMockProvider([ProviderTimeoutError("timed out")])
    with pytest.raises(ProviderTimeoutError):
        PlanningLLM(provider=timeout_provider).generate_plan(req, repo_ctx, reqs)


# --- TaskDecomposer, DAGGenerator, PlanningQualityValidator ---
def test_decomposer_dag_and_parallel_groups() -> None:
    draft = PlannerOutput(
        tasks=[
            PlannedTaskDraft(
                id="t1",
                title="Model layer",
                objective="Create models",
                acceptance_criteria=["Models validate"],
                expected_outputs=["app/models.py"],
                requirement_ids=["FR-1"],
            ),
            PlannedTaskDraft(
                id="t2",
                title="Storage layer",
                objective="Create storage",
                acceptance_criteria=["Storage saves"],
                expected_outputs=["app/storage.py"],
                requirement_ids=["FR-2"],
            ),
            PlannedTaskDraft(
                id="t3",
                title="Integration tests",
                objective="Verify integration",
                acceptance_criteria=["All tests pass"],
                dependencies=["t1", "t2"],
                required_artifacts=["app/models.py", "app/storage.py"],
                requirement_ids=["NFR-1"],
            ),
        ]
    )
    tasks, contracts = TaskDecomposer().decompose(draft)
    dag, validation = DAGGenerator().generate(graph_id="g1", project_id="p1", tasks=tasks)
    assert validation.is_valid is True
    assert DAGGenerator.compute_parallel_groups(dag) == [["t1", "t2"], ["t3"]]
    assert len(contracts) == 3


def test_dag_generator_rejects_cycle() -> None:
    draft = PlannerOutput(
        tasks=[
            PlannedTaskDraft(id="a", title="A", objective="A", dependencies=["b"]),
            PlannedTaskDraft(id="b", title="B", objective="B", dependencies=["a"]),
        ]
    )
    tasks, _ = TaskDecomposer().decompose(draft)
    with pytest.raises(ValidationError):
        DAGGenerator().generate(graph_id="g1", project_id="p1", tasks=tasks)


def test_quality_validator_detects_gaps() -> None:
    draft = PlannerOutput(
        tasks=[
            PlannedTaskDraft(
                id="t1",
                title="Partial task",
                objective="Do something",
                acceptance_criteria=[],  # Missing AC
                required_artifacts=["missing.txt"],  # No producer
                requirement_ids=["FR-1"],  # FR-2 and NFR-1 uncovered
            )
        ]
    )
    tasks, contracts = TaskDecomposer().decompose(draft)
    dag, _ = DAGGenerator().generate(graph_id="g1", project_id="p1", tasks=tasks)
    req = _sample_request()
    repo_ctx = RepositoryContextAnalyzer().analyze(None)
    reqs = RequirementAnalyzer().analyze(req, repo_ctx)

    result = PlanningQualityValidator().validate(
        dag=dag,
        contracts=contracts,
        requirements=reqs,
        repo_context=repo_ctx,
        unresolved_questions=["Which storage format?"],
    )
    codes = {i.code for i in result.issues}
    assert result.is_valid is False
    assert "missing_acceptance_criteria" in codes
    assert "uncovered_requirement" in codes
    assert "missing_artifact_source" in codes
    assert "unresolved_question" in codes


# --- End-to-End PlanningEngine ---
def test_planning_engine_end_to_end(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("pass\n", encoding="utf-8")
    payload = {
        "tasks": [
            {
                "id": "t1",
                "title": "Add create command",
                "objective": "Support task creation",
                "acceptance_criteria": ["Creates task"],
                "expected_outputs": ["create.py"],
                "requirement_ids": ["FR-1"],
            },
            {
                "id": "t2",
                "title": "Add list command",
                "objective": "Support listing tasks",
                "acceptance_criteria": ["Lists tasks"],
                "expected_outputs": ["list.py"],
                "requirement_ids": ["FR-2"],
            },
            {
                "id": "t3",
                "title": "Add tests",
                "objective": "Verify commands",
                "acceptance_criteria": ["Offline tests pass"],
                "dependencies": ["t1", "t2"],
                "required_artifacts": ["create.py", "list.py"],
                "requirement_ids": ["NFR-1"],
            },
        ],
        "assumptions": ["Local JSON storage is sufficient"],
        "unresolved_questions": [],
    }
    provider = _SequenceMockProvider(
        [
            LLMResponse(
                content=json.dumps(payload),
                provider="mock-planner",
                model="mock-model",
                structured_output=payload,
                latency_ms=12.5,
            )
        ]
    )
    engine = PlanningEngine(provider=provider)
    result = engine.plan(_sample_request(str(tmp_path)))

    assert result.dag_validation.is_valid is True
    assert result.quality_result.is_valid is True
    assert result.quality_result.requirement_coverage_ratio == 1.0
    assert result.quality_result.parallelizable_groups == [["t1", "t2"], ["t3"]]
    assert result.provider == "mock-planner"
    # Serializable
    roundtrip = json.loads(result.model_dump_json())
    assert roundtrip["project_id"] == "proj-demo"
