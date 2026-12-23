"""Deterministic semantic validation for generated plans."""

from __future__ import annotations

from app.planning.dag_generator import DAGGenerator
from app.schemas.dag import DAG
from app.schemas.planning import (
    PlanningQualityIssue,
    PlanningQualityResult,
    RepositoryContext,
    RequirementAnalysis,
    TaskContract,
)


class PlanningQualityValidator:
    """Validates requirement coverage, acceptance criteria, and artifact lineage."""

    def validate(
        self,
        *,
        dag: DAG,
        contracts: list[TaskContract],
        requirements: RequirementAnalysis,
        repo_context: RepositoryContext,
        unresolved_questions: list[str] | None = None,
    ) -> PlanningQualityResult:
        issues: list[PlanningQualityIssue] = []
        contracts_by_id = {c.task_id: c for c in contracts}

        # 1. Structural DAG check
        dag_validation = dag.validate_structure()
        if not dag_validation.is_valid:
            for err in dag_validation.errors:
                issues.append(
                    PlanningQualityIssue(
                        severity="error",
                        code="dag_invalid",
                        message=err,
                    )
                )

        # 2. Every task must have acceptance criteria
        for node in dag.nodes:
            if not node.acceptance_criteria:
                issues.append(
                    PlanningQualityIssue(
                        severity="error",
                        code="missing_acceptance_criteria",
                        message=f"Task '{node.id}' has no acceptance criteria.",
                        task_id=node.id,
                    )
                )

        # 3. Requirement coverage check
        all_reqs = requirements.functional_requirements + requirements.non_functional_requirements
        covered_req_ids: set[str] = set()
        for contract in contracts:
            covered_req_ids.update(contract.requirement_ids)

        if all_reqs:
            uncovered = [r for r in all_reqs if r.id not in covered_req_ids]
            coverage_ratio = round((len(all_reqs) - len(uncovered)) / len(all_reqs), 3)
            for req in uncovered:
                issues.append(
                    PlanningQualityIssue(
                        severity="error",
                        code="uncovered_requirement",
                        message=f"Requirement '{req.id}' is not covered by any task contract.",
                        requirement_id=req.id,
                    )
                )
        else:
            coverage_ratio = 1.0

        # 4. Artifact producer/source check
        existing_files = set(repo_context.directory_tree)
        produced_outputs: set[str] = set()
        for contract in contracts:
            produced_outputs.update(contract.expected_outputs)

        for node in dag.nodes:
            for artifact in node.required_artifacts:
                if artifact not in produced_outputs and artifact not in existing_files:
                    issues.append(
                        PlanningQualityIssue(
                            severity="error",
                            code="missing_artifact_source",
                            message=(
                                f"Task '{node.id}' requires artifact '{artifact}', "
                                "which is neither produced by a task nor present in the repository."
                            ),
                            task_id=node.id,
                        )
                    )

        # 5. Unresolved questions warning
        for question in unresolved_questions or []:
            issues.append(
                PlanningQualityIssue(
                    severity="warning",
                    code="unresolved_question",
                    message=f"Unresolved question requires attention: {question}",
                )
            )

        # 6. Contract/DAG consistency check
        node_ids = {n.id for n in dag.nodes}
        for contract in contracts:
            if contract.task_id not in node_ids:
                issues.append(
                    PlanningQualityIssue(
                        severity="error",
                        code="orphan_contract",
                        message=f"TaskContract references unknown task '{contract.task_id}'.",
                        task_id=contract.task_id,
                    )
                )
        for node_id in sorted(node_ids - set(contracts_by_id.keys())):
            issues.append(
                PlanningQualityIssue(
                    severity="error",
                    code="missing_contract",
                    message=f"Task '{node_id}' is missing a TaskContract.",
                    task_id=node_id,
                )
            )

        parallel_groups = DAGGenerator.compute_parallel_groups(dag) if dag_validation.is_valid else []
        error_count = sum(1 for i in issues if i.severity == "error")
        warning_count = sum(1 for i in issues if i.severity == "warning")
        is_valid = error_count == 0
        summary = (
            f"Valid plan ({warning_count} warning(s), coverage={coverage_ratio:.0%})."
            if is_valid
            else f"Invalid plan ({error_count} error(s), {warning_count} warning(s), coverage={coverage_ratio:.0%})."
        )
        return PlanningQualityResult(
            is_valid=is_valid,
            issues=issues,
            requirement_coverage_ratio=coverage_ratio,
            parallelizable_groups=parallel_groups,
            summary=summary,
        )
