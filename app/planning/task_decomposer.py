"""Task decomposition and TaskContract generation."""

from __future__ import annotations

from app.planning.planner_llm import PlannerOutput
from app.schemas.planning import TaskContract
from app.schemas.task import Task, TaskStatus


class TaskDecomposer:
    """Converts validated PlannerOutput drafts into `Task` and `TaskContract` lists."""

    def decompose(self, planner_output: PlannerOutput) -> tuple[list[Task], list[TaskContract]]:
        tasks: list[Task] = []
        contracts: list[TaskContract] = []

        for draft in planner_output.tasks:
            # Preserve declared dependencies without adding artificial links
            deduped_deps = list(dict.fromkeys(d.strip() for d in draft.dependencies if d.strip()))
            task = Task(
                id=draft.id.strip(),
                title=draft.title.strip(),
                objective=draft.objective.strip(),
                description=draft.description.strip(),
                acceptance_criteria=[c.strip() for c in draft.acceptance_criteria if c.strip()],
                dependencies=deduped_deps,
                required_capabilities=[c.strip() for c in draft.required_capabilities if c.strip()],
                required_artifacts=[a.strip() for a in draft.required_artifacts if a.strip()],
                priority=draft.priority,
                complexity_estimate=draft.complexity_estimate,
                execution_constraints=dict(draft.execution_constraints),
                status=TaskStatus.PENDING,
            )
            contract = TaskContract(
                task_id=task.id,
                objective=task.objective,
                scope=draft.scope.strip() or task.description,
                inputs=list(task.required_artifacts),
                context_refs=[c.strip() for c in draft.context_refs if c.strip()],
                expected_outputs=[o.strip() for o in draft.expected_outputs if o.strip()],
                acceptance_criteria=list(task.acceptance_criteria),
                required_capabilities=list(task.required_capabilities),
                required_specialization=draft.required_specialization,
                constraints=dict(task.execution_constraints),
                dependencies=list(task.dependencies),
                completion_conditions=list(task.acceptance_criteria),
                requirement_ids=[r.strip() for r in draft.requirement_ids if r.strip()],
                requires_human_approval=draft.requires_human_approval,
            )
            tasks.append(task)
            contracts.append(contract)

        return tasks, contracts
