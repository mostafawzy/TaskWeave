"""Provider-independent Planning LLM wrapper with bounded retries and schema validation."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pydantic import ValidationError as PydanticValidationError

from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.llm.base import LLMMessage, LLMProvider, LLMRequest, LLMResponse, TokenUsage
from app.planning.prompts import PLANNER_SYSTEM_PROMPT, build_planning_user_prompt
from app.schemas.planning import ProjectRequest, RepositoryContext, RequirementAnalysis
from app.schemas.task import TaskPriority

logger = get_logger("planning.llm")


class PlannedTaskDraft(BaseModel):
    """Structured task draft returned by the Planning LLM."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    objective: str = Field(..., min_length=1)
    description: str = Field(default="")
    scope: str = Field(default="")
    acceptance_criteria: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    required_capabilities: list[str] = Field(default_factory=list)
    required_specialization: str | None = None
    required_artifacts: list[str] = Field(default_factory=list)
    expected_outputs: list[str] = Field(default_factory=list)
    context_refs: list[str] = Field(default_factory=list)
    requirement_ids: list[str] = Field(default_factory=list)
    priority: TaskPriority = TaskPriority.MEDIUM
    complexity_estimate: str | None = None
    execution_constraints: dict[str, Any] = Field(default_factory=dict)
    requires_human_approval: bool = False


class PlannerOutput(BaseModel):
    """Top-level structured response expected from the Planning LLM."""

    model_config = ConfigDict(extra="forbid")

    tasks: list[PlannedTaskDraft] = Field(..., min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)


class PlanningLLMOutputEnvelope(BaseModel):
    """Validated PlannerOutput paired with normalized provider telemetry."""

    model_config = ConfigDict(extra="forbid")

    output: PlannerOutput
    provider: str
    model: str
    token_usage: TokenUsage | None = None
    latency_ms: float | None = None


class PlanningLLM:
    """Calls any `LLMProvider` to generate a validated `PlannerOutput`."""

    def __init__(
        self,
        provider: LLMProvider,
        *,
        model: str | None = None,
        temperature: float = 0.1,
        max_tokens: int | None = None,
        timeout: float | None = None,
        max_schema_retries: int = 1,
    ) -> None:
        self._provider = provider
        self._model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._timeout = timeout
        self._max_schema_retries = max(0, max_schema_retries)

    def _parse_response(self, response: LLMResponse) -> PlannerOutput:
        if response.structured_output is not None:
            return PlannerOutput.model_validate(response.structured_output)

        content = (response.content or "").strip()
        if not content:
            raise ValidationError("Planning LLM returned an empty response.")

        # Allow fenced JSON blocks if a provider wraps output in markdown
        if content.startswith("```"):
            lines = content.splitlines()
            if len(lines) >= 3 and lines[-1].strip().startswith("```"):
                content = "\n".join(lines[1:-1]).strip()

        try:
            raw = json.loads(content)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Planning LLM returned invalid JSON: {exc}") from exc

        return PlannerOutput.model_validate(raw)

    def generate_plan(
        self,
        request: ProjectRequest,
        repo_context: RepositoryContext,
        requirements: RequirementAnalysis,
    ) -> PlanningLLMOutputEnvelope:
        """Request a structured plan with bounded retries for schema errors."""
        schema = PlannerOutput.model_json_schema()
        messages = [
            LLMMessage(role="system", content=PLANNER_SYSTEM_PROMPT),
            LLMMessage(
                role="user",
                content=build_planning_user_prompt(request, repo_context, requirements),
            ),
        ]

        last_error: Exception | None = None
        for attempt in range(self._max_schema_retries + 1):
            llm_request = LLMRequest(
                messages=list(messages),
                model=self._model,
                temperature=self._temperature,
                max_tokens=self._max_tokens,
                timeout=self._timeout,
                metadata={"request_id": request.request_id, "project_id": request.project_id},
            )
            response = self._provider.generate_structured(llm_request, schema)
            try:
                parsed = self._parse_response(response)
                return PlanningLLMOutputEnvelope(
                    output=parsed,
                    provider=response.provider,
                    model=response.model,
                    token_usage=response.usage,
                    latency_ms=response.latency_ms,
                )
            except (ValidationError, PydanticValidationError) as exc:
                last_error = exc
                logger.warning(
                    "Invalid Planning LLM output on attempt %d/%d: %s",
                    attempt + 1,
                    self._max_schema_retries + 1,
                    str(exc)[:200],
                    extra={"event": "planner_schema_retry", "request_id": request.request_id},
                )
                if attempt < self._max_schema_retries:
                    messages.append(
                        LLMMessage(
                            role="user",
                            content=(
                                f"Your previous output failed schema validation: {exc}. "
                                "Return ONLY valid JSON matching the schema."
                            ),
                        )
                    )

        raise ValidationError(
            f"Planning LLM failed to produce valid structured output after "
            f"{self._max_schema_retries + 1} attempt(s): {last_error}"
        )
