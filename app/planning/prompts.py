"""Prompt templates for the Planning Engine, separated from business logic."""

from __future__ import annotations

import json

from app.schemas.planning import ProjectRequest, RepositoryContext, RequirementAnalysis

PLANNER_SYSTEM_PROMPT = """You are a senior software architect creating a minimal, executable DAG plan.

Rules:
1. Return ONLY valid JSON matching the requested schema.
2. Each task must be atomic, clearly scoped, and independently verifiable where possible.
3. Do NOT over-decompose simple requests; a simple request may produce a single task.
4. Do NOT add artificial dependencies between independent tasks so parallel work remains possible.
5. Include integration and validation tasks only when meaningful.
6. Every task MUST have at least one acceptance criterion.
7. Reference requirement IDs (e.g., FR-1, NFR-1) in `requirement_ids`.
8. Do NOT assume hardcoded specialist agent classes; describe capabilities dynamically.
9. Explicitly list assumptions and unresolved questions instead of inventing requirements.
"""


def build_planning_user_prompt(
    request: ProjectRequest,
    repo_context: RepositoryContext,
    requirements: RequirementAnalysis,
) -> str:
    """Build the structured user prompt passed to the Planning LLM."""
    context_payload = {
        "project_id": request.project_id,
        "request_id": request.request_id,
        "user_objective": request.user_objective,
        "project_description": request.project_description,
        "preferred_technologies": request.preferred_technologies,
        "repository": {
            "is_empty": repo_context.is_empty,
            "languages": repo_context.languages,
            "frameworks": repo_context.frameworks,
            "dependency_manifests": repo_context.dependency_manifests,
            "entry_points": repo_context.entry_points,
            "test_files": repo_context.test_files[:20],
            "directory_tree_sample": repo_context.directory_tree[:60],
            "architectural_patterns": repo_context.architectural_patterns,
            "constraints": repo_context.constraints,
        },
        "requirements": {
            "functional": [r.model_dump() for r in requirements.functional_requirements],
            "non_functional": [r.model_dump() for r in requirements.non_functional_requirements],
            "technical_constraints": requirements.technical_constraints,
            "conflicts": requirements.conflicts,
            "ambiguities": requirements.ambiguities,
            "missing_information": requirements.missing_information,
            "acceptance_criteria": requirements.acceptance_criteria,
        },
    }
    return (
        "Generate an execution plan as JSON matching the schema.\n\n"
        f"Context:\n{json.dumps(context_payload, indent=2)}"
    )
