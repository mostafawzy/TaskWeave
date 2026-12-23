"""Public facade for Phase 2 — Planning Engine."""

from __future__ import annotations

from app.llm.base import LLMProvider
from app.planning.dag_generator import DAGGenerator
from app.planning.planner_llm import PlanningLLM
from app.planning.quality_validator import PlanningQualityValidator
from app.planning.repository_analyzer import RepositoryContextAnalyzer
from app.planning.requirement_analyzer import RequirementAnalyzer
from app.planning.task_decomposer import TaskDecomposer
from app.schemas.planning import PlanningResult, ProjectRequest


class PlanningEngine:
    """Transforms a `ProjectRequest` into a validated `PlanningResult`.

    Strictly planning-only: does not execute code, modify repositories, or
    instantiate runtime agents.
    """

    def __init__(
        self,
        provider: LLMProvider,
        *,
        model: str | None = None,
        repo_analyzer: RepositoryContextAnalyzer | None = None,
        requirement_analyzer: RequirementAnalyzer | None = None,
        planner_llm: PlanningLLM | None = None,
        task_decomposer: TaskDecomposer | None = None,
        dag_generator: DAGGenerator | None = None,
        quality_validator: PlanningQualityValidator | None = None,
    ) -> None:
        self._repo_analyzer = repo_analyzer or RepositoryContextAnalyzer()
        self._requirement_analyzer = requirement_analyzer or RequirementAnalyzer()
        self._planner_llm = planner_llm or PlanningLLM(provider=provider, model=model)
        self._task_decomposer = task_decomposer or TaskDecomposer()
        self._dag_generator = dag_generator or DAGGenerator()
        self._quality_validator = quality_validator or PlanningQualityValidator()

    def plan(
        self,
        request: ProjectRequest,
        *,
        graph_id: str | None = None,
        graph_version: int = 1,
    ) -> PlanningResult:
        """Run the full read-only planning pipeline for `request`."""
        repo_context = self._repo_analyzer.analyze(request.target_repository_path)
        requirements = self._requirement_analyzer.analyze(request, repo_context)

        envelope = self._planner_llm.generate_plan(request, repo_context, requirements)
        tasks, contracts = self._task_decomposer.decompose(envelope.output)

        resolved_graph_id = graph_id or f"dag-{request.project_id}-{request.request_id}"
        dag, dag_validation = self._dag_generator.generate(
            graph_id=resolved_graph_id,
            project_id=request.project_id,
            tasks=tasks,
            graph_version=graph_version,
            metadata={"request_id": request.request_id},
        )

        unresolved = list(
            dict.fromkeys(
                requirements.missing_information
                + requirements.ambiguities
                + envelope.output.unresolved_questions
            )
        )
        assumptions = list(
            dict.fromkeys(requirements.assumptions + envelope.output.assumptions)
        )

        quality_result = self._quality_validator.validate(
            dag=dag,
            contracts=contracts,
            requirements=requirements,
            repo_context=repo_context,
            unresolved_questions=unresolved,
        )

        return PlanningResult(
            request_id=request.request_id,
            project_id=request.project_id,
            repository_context=repo_context,
            requirements=requirements,
            task_contracts=contracts,
            dag=dag,
            dag_validation=dag_validation,
            quality_result=quality_result,
            unresolved_questions=unresolved,
            assumptions=assumptions,
            provider=envelope.provider,
            model=envelope.model,
            token_usage=envelope.token_usage,
            latency_ms=envelope.latency_ms,
            metadata={"parallelizable_groups": quality_result.parallelizable_groups},
        )
