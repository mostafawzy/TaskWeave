"""Requirement analysis separating repository facts from assumptions."""

from __future__ import annotations

from app.schemas.planning import (
    ProjectRequest,
    RepositoryContext,
    RequirementAnalysis,
    RequirementItem,
)
from app.schemas.task import TaskPriority

_AMBIGUOUS_PHRASES = (
    "etc",
    "tbd",
    "to be decided",
    "maybe",
    "as needed",
    "or similar",
    "appropriate",
)


class RequirementAnalyzer:
    """Converts a ProjectRequest and RepositoryContext into structured requirements."""

    def analyze(
        self,
        request: ProjectRequest,
        repo_context: RepositoryContext,
    ) -> RequirementAnalysis:
        functional: list[RequirementItem] = []
        non_functional: list[RequirementItem] = []
        ambiguities: list[str] = []
        conflicts: list[str] = []
        assumptions: list[str] = []
        missing_info = list(request.missing_information)
        preserve: list[str] = []

        if request.functional_requirements:
            for idx, text in enumerate(request.functional_requirements, start=1):
                functional.append(
                    RequirementItem(
                        id=f"FR-{idx}",
                        description=text.strip(),
                        category="functional",
                        source="request",
                        priority=TaskPriority.HIGH,
                    )
                )
        else:
            # Fall back to the primary objective without inventing extra requirements
            functional.append(
                RequirementItem(
                    id="FR-1",
                    description=request.user_objective,
                    category="functional",
                    source="request",
                    priority=TaskPriority.HIGH,
                )
            )
            assumptions.append(
                "No explicit functional_requirements list was provided; using user_objective as FR-1."
            )

        for idx, text in enumerate(request.non_functional_requirements, start=1):
            non_functional.append(
                RequirementItem(
                    id=f"NFR-{idx}",
                    description=text.strip(),
                    category="non_functional",
                    source="request",
                    priority=TaskPriority.MEDIUM,
                )
            )

        # Detect vague/ambiguous phrasing
        all_texts = [request.user_objective, request.project_description] + [
            r.description for r in functional + non_functional
        ]
        for text in all_texts:
            lowered = text.lower()
            for phrase in _AMBIGUOUS_PHRASES:
                if phrase in lowered:
                    msg = f"Potentially ambiguous phrase '{phrase}' in: '{text[:120]}'"
                    if msg not in ambiguities:
                        ambiguities.append(msg)

        # Facts derived directly from RepositoryContext
        if not repo_context.is_empty:
            if repo_context.test_files:
                preserve.append("Existing test suite must continue to pass.")
            if repo_context.entry_points:
                preserve.append(
                    f"Existing entry points detected: {', '.join(repo_context.entry_points[:5])}."
                )

        # Detect obvious tech-stack conflicts between preferred_technologies and repo languages
        preferred_lower = {t.lower() for t in request.preferred_technologies}
        repo_langs_lower = {lang.lower() for lang in repo_context.languages}
        if preferred_lower and repo_langs_lower:
            for tech in ("python", "javascript", "typescript", "go", "rust"):
                if tech in preferred_lower and tech not in repo_langs_lower:
                    conflicts.append(
                        f"Preferred technology '{tech}' is not currently present in repository "
                        f"languages ({', '.join(repo_context.languages)})."
                    )

        technical_constraints = list(request.technical_constraints)
        for c in repo_context.constraints:
            if c not in technical_constraints:
                technical_constraints.append(c)

        acceptance_criteria = list(request.acceptance_criteria)
        if not acceptance_criteria:
            missing_info.append("No explicit acceptance_criteria provided in the request.")

        return RequirementAnalysis(
            functional_requirements=functional,
            non_functional_requirements=non_functional,
            technical_constraints=technical_constraints,
            dependencies=list(repo_context.dependency_manifests),
            existing_functionality_to_preserve=preserve,
            conflicts=conflicts,
            ambiguities=ambiguities,
            missing_information=missing_info,
            acceptance_criteria=acceptance_criteria,
            assumptions=assumptions,
        )
