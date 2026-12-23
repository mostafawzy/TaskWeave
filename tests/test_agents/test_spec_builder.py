"""Tests for AgentSpecBuilder."""

from __future__ import annotations

import pytest

from app.agents.spec_builder import AgentSpecBuilder
from app.core.exceptions import ValidationError
from app.schemas.dag import DAG, DAGValidationResult
from app.schemas.planning import (
    PlanningQualityResult,
    PlanningResult,
    RepositoryContext,
    RequirementAnalysis,
    TaskContract,
)
from app.schemas.task import Task


def _contract(task_id: str = "t1", **overrides: object) -> TaskContract:
    data: dict[str, object] = {
        "task_id": task_id,
        "objective": "Create schema module",
        "scope": "app/schemas",
        "inputs": ["specs/design.md"],
        "context_refs": ["ctx-1"],
        "expected_outputs": ["app/schemas/new.py"],
        "acceptance_criteria": ["Schema validates inputs"],
        "required_capabilities": ["python", "pydantic"],
        "dependencies": ["t0"],
        "requirement_ids": ["FR-1"],
    }
    data.update(overrides)
    return TaskContract(**data)  # type: ignore[arg-type]


def test_single_contract_conversion_and_instructions() -> None:
    builder = AgentSpecBuilder(default_provider="nvidia", default_model_id="m1")
    spec = builder.build_from_contract(_contract(), project_id="proj-1")
    assert spec.task_id == "t1"
    assert spec.project_id == "proj-1"
    assert spec.input_artifacts == ["specs/design.md"]
    assert spec.dependencies == ["t0"]
    assert spec.acceptance_criteria == ["Schema validates inputs"]
    assert "Create schema module" in spec.instructions
    assert "Dynamic Specialist" in spec.role


def test_build_from_plan_skip_and_duplicate_rejection() -> None:
    builder = AgentSpecBuilder(default_provider="mock", default_model_id="m1")
    plan = PlanningResult(
        request_id="r1",
        project_id="p1",
        repository_context=RepositoryContext(root_path=""),
        requirements=RequirementAnalysis(),
        task_contracts=[_contract("t1"), _contract("t2")],
        dag=DAG(
            graph_id="g1",
            project_id="p1",
            nodes=[
                Task(id="t1", title="T1", objective="O1"),
                Task(id="t2", title="T2", objective="O2"),
            ],
        ),
        dag_validation=DAGValidationResult(is_valid=True, topological_order=["t1", "t2"]),
        quality_result=PlanningQualityResult(is_valid=True),
    )
    specs = builder.build_from_plan(plan, skip_task_ids={"t2"})
    assert len(specs) == 1
    assert specs[0].task_id == "t1"

    dup_plan = plan.model_copy(update={"task_contracts": [_contract("t1"), _contract("t1")]})
    with pytest.raises(ValidationError, match="Duplicate AgentSpec ID"):
        builder.build_from_plan(dup_plan)
