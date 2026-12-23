"""Reusable generic AgentRuntime driven by `AgentSpec`.

Does NOT execute Python, Shell, Git, or filesystem modifications.
"""

from __future__ import annotations

import json
from typing import Any

from app.agents.context import AgentContext
from app.agents.lifecycle import AgentLifecycleState, LifecycleEvent, LifecycleManager
from app.agents.permissions import AgentCapability, PermissionsManager
from app.agents.results import AgentResult, AgentResultStatus
from app.core.exceptions import ValidationError
from app.core.logging import redact_secrets
from app.llm.base import LLMMessage, LLMProvider, LLMRequest
from app.llm.exceptions import (
    ProviderError,
    ProviderTimeoutError,
)
from app.schemas.agent import AgentSpec


class AgentRuntime:
    """Single reusable runtime implementation configured entirely by AgentSpec."""

    def __init__(
        self,
        spec: AgentSpec,
        provider: LLMProvider,
        context: AgentContext,
        permissions: PermissionsManager,
        lifecycle: LifecycleManager | None = None,
        *,
        resolved_model: str | None = None,
        execution_runtime: Any | None = None,
        workspace_id: str | None = None,
    ) -> None:
        self._spec = spec
        self._provider = provider
        self._context = context
        self._permissions = permissions
        self._lifecycle = lifecycle or LifecycleManager(spec.id)
        self._resolved_model = resolved_model or spec.model_config_spec.model_id
        self._execution_runtime = execution_runtime
        self._workspace_id = workspace_id
        self._llm_requests_used = 0
        self._last_result: AgentResult | None = None

    async def execute_operation(self, request: Any) -> Any:
        """Execute a controlled workspace operation via UnifiedExecutionRuntime."""
        if self._lifecycle.state == AgentLifecycleState.TERMINATED:
            raise ValidationError(
                f"Terminated agent '{self.agent_id}' cannot execute operations."
            )
        if self._execution_runtime is None:
            raise ValidationError(
                f"Agent '{self.agent_id}' has no UnifiedExecutionRuntime attached."
            )
        return await self._execution_runtime.execute(
            request,
            permissions=self._permissions,
        )

    @property
    def agent_id(self) -> str:
        return self._spec.id

    @property
    def spec(self) -> AgentSpec:
        return self._spec

    @property
    def context(self) -> AgentContext:
        return self._context

    @property
    def permissions(self) -> PermissionsManager:
        return self._permissions

    @property
    def lifecycle(self) -> LifecycleManager:
        return self._lifecycle

    @property
    def state(self) -> AgentLifecycleState:
        return self._lifecycle.state

    @property
    def last_result(self) -> AgentResult | None:
        return self._last_result

    def _limit_enforcement_map(self) -> dict[str, str]:
        return {
            "max_llm_requests": "runtime",
            "max_output_chars": "runtime",
            "max_context_chars": "runtime",
            "max_retries": "runtime",
            "timeout_seconds": "provider",
            "max_tokens_total": (
                "configured" if self._spec.execution_limits.max_tokens_total else "not_set"
            ),
            "max_concurrent_ops": "configured",
        }

    def initialize(self) -> LifecycleEvent:
        """Transition agent from CREATED -> INITIALIZING -> READY."""
        if self._lifecycle.state == AgentLifecycleState.TERMINATED:
            raise ValidationError(f"Terminated agent '{self.agent_id}' cannot be initialized.")
        self._lifecycle.transition(AgentLifecycleState.INITIALIZING, reason="Initializing runtime")
        try:
            if not self._provider.is_configured():
                raise ValidationError(
                    f"LLM provider '{self._provider.provider_id}' is not configured."
                )
            return self._lifecycle.transition(AgentLifecycleState.READY, reason="Runtime ready")
        except Exception as exc:
            self._lifecycle.transition(
                AgentLifecycleState.FAILED,
                reason=f"Initialization failed: {redact_secrets(str(exc))}",
            )
            raise

    def _build_messages(self, prompt: str) -> list[LLMMessage]:
        context_block = {
            "objective": self._context.objective,
            "acceptance_criteria": self._context.acceptance_criteria,
            "artifact_refs": self._context.artifact_refs,
            "entries": [
                {"ref_id": e.ref_id, "source": e.source, "content": e.content}
                for e in self._context.entries
            ],
        }
        system_content = self._spec.instructions or f"Objective: {self._spec.objective}"
        user_content = f"Context:\n{json.dumps(context_block, indent=2)}\n\nTask Prompt:\n{prompt}"
        return [
            LLMMessage(role="system", content=system_content),
            LLMMessage(role="user", content=user_content),
        ]

    def run_llm(
        self,
        prompt: str,
        *,
        output_schema: dict[str, Any] | None = None,
    ) -> AgentResult:
        """Perform a single controlled, permission- and limit-checked LLM call."""
        if self._lifecycle.state == AgentLifecycleState.TERMINATED:
            return AgentResult(
                agent_id=self.agent_id,
                task_id=self._spec.task_id,
                status=AgentResultStatus.TERMINATED,
                error_category="agent_terminated",
                error_message=f"Agent '{self.agent_id}' is terminated and cannot execute.",
                limit_enforcement=self._limit_enforcement_map(),
            )

        if self._lifecycle.state == AgentLifecycleState.CREATED:
            self.initialize()

        if self._lifecycle.state != AgentLifecycleState.READY:
            raise ValidationError(
                f"Agent '{self.agent_id}' must be READY to run, currently {self._lifecycle.state.value}."
            )

        required_cap = (
            AgentCapability.STRUCTURED_OUTPUT
            if output_schema is not None
            else AgentCapability.LLM_GENERATION
        )
        decision = self._permissions.check(required_cap)
        if not decision.allowed:
            return AgentResult(
                agent_id=self.agent_id,
                task_id=self._spec.task_id,
                status=AgentResultStatus.RUNTIME_FAILURE,
                error_category=decision.status,
                error_message=decision.reason,
                limit_enforcement=self._limit_enforcement_map(),
            )

        limits = self._spec.execution_limits
        if self._llm_requests_used >= limits.max_llm_requests:
            return AgentResult(
                agent_id=self.agent_id,
                task_id=self._spec.task_id,
                status=AgentResultStatus.RUNTIME_FAILURE,
                error_category="limit_exceeded",
                error_message=(
                    f"Agent '{self.agent_id}' exceeded max_llm_requests "
                    f"({limits.max_llm_requests})."
                ),
                limit_enforcement=self._limit_enforcement_map(),
            )

        self._lifecycle.transition(AgentLifecycleState.RUNNING, reason="Executing LLM request")
        max_retries = self._spec.retry_policy.max_retries
        retryable = set(self._spec.retry_policy.retryable_errors)
        llm_request = LLMRequest(
            messages=self._build_messages(prompt),
            model=self._resolved_model,
            temperature=self._spec.model_config_spec.temperature,
            max_tokens=self._spec.model_config_spec.max_tokens,
            timeout=limits.timeout_seconds,
            metadata={"agent_id": self.agent_id, "task_id": self._spec.task_id},
        )

        last_err: Exception | None = None
        response = None
        for attempt in range(max_retries + 1):
            if self._llm_requests_used >= limits.max_llm_requests:
                break
            self._llm_requests_used += 1
            try:
                if output_schema is not None:
                    response = self._provider.generate_structured(llm_request, output_schema)
                else:
                    response = self._provider.generate(llm_request)
                break
            except ProviderTimeoutError as exc:
                last_err = exc
                if exc.category in retryable and attempt < max_retries:
                    continue
                result = AgentResult(
                    agent_id=self.agent_id,
                    task_id=self._spec.task_id,
                    status=AgentResultStatus.TIMEOUT,
                    provider=self._provider.provider_id,
                    model=self._resolved_model,
                    error_category=exc.category,
                    error_message=redact_secrets(str(exc)),
                    limit_enforcement=self._limit_enforcement_map(),
                )
                self._lifecycle.transition(AgentLifecycleState.FAILED, reason="LLM timeout")
                self._last_result = result
                return result
            except ProviderError as exc:
                last_err = exc
                if exc.category in retryable and attempt < max_retries:
                    continue
                result = AgentResult(
                    agent_id=self.agent_id,
                    task_id=self._spec.task_id,
                    status=AgentResultStatus.PROVIDER_FAILURE,
                    provider=self._provider.provider_id,
                    model=self._resolved_model,
                    error_category=exc.category,
                    error_message=redact_secrets(str(exc)),
                    limit_enforcement=self._limit_enforcement_map(),
                )
                self._lifecycle.transition(AgentLifecycleState.FAILED, reason="Provider failure")
                self._last_result = result
                return result

        if response is None:
            result = AgentResult(
                agent_id=self.agent_id,
                task_id=self._spec.task_id,
                status=AgentResultStatus.PROVIDER_FAILURE,
                provider=self._provider.provider_id,
                model=self._resolved_model,
                error_category="retry_exhausted",
                error_message=redact_secrets(str(last_err or "LLM request limit reached.")),
                limit_enforcement=self._limit_enforcement_map(),
            )
            self._lifecycle.transition(AgentLifecycleState.FAILED, reason="Retries exhausted")
            self._last_result = result
            return result

        if len(response.content) > limits.max_output_chars:
            result = AgentResult(
                agent_id=self.agent_id,
                task_id=self._spec.task_id,
                status=AgentResultStatus.OUTPUT_VALIDATION_FAILURE,
                provider=response.provider,
                model=response.model,
                token_usage=response.usage,
                latency_ms=response.latency_ms,
                error_category="output_size_exceeded",
                error_message=(
                    f"Output length ({len(response.content)} chars) exceeds "
                    f"max_output_chars ({limits.max_output_chars})."
                ),
                limit_enforcement=self._limit_enforcement_map(),
            )
            self._lifecycle.transition(AgentLifecycleState.FAILED, reason="Output size exceeded")
            self._last_result = result
            return result

        structured = response.structured_output
        if output_schema is not None and structured is None:
            try:
                parsed = json.loads(response.content)
                if isinstance(parsed, dict):
                    structured = parsed
            except (json.JSONDecodeError, TypeError):
                structured = None
            if structured is None:
                result = AgentResult(
                    agent_id=self.agent_id,
                    task_id=self._spec.task_id,
                    status=AgentResultStatus.INVALID_STRUCTURED_OUTPUT,
                    content=response.content,
                    provider=response.provider,
                    model=response.model,
                    token_usage=response.usage,
                    latency_ms=response.latency_ms,
                    error_category="invalid_structured_output",
                    error_message="Expected structured JSON object response from provider.",
                    limit_enforcement=self._limit_enforcement_map(),
                )
                self._lifecycle.transition(
                    AgentLifecycleState.FAILED,
                    reason="Invalid structured output",
                )
                self._last_result = result
                return result

        assessment = {
            ac: "pending_validation" for ac in self._spec.acceptance_criteria
        }
        result = AgentResult(
            agent_id=self.agent_id,
            task_id=self._spec.task_id,
            status=AgentResultStatus.SUCCEEDED,
            content=response.content,
            structured_output=structured,
            acceptance_criteria_assessment=assessment,
            provider=response.provider,
            model=response.model,
            token_usage=response.usage,
            latency_ms=response.latency_ms,
            limit_enforcement=self._limit_enforcement_map(),
        )
        self._lifecycle.transition(AgentLifecycleState.COMPLETED, reason="LLM generation succeeded")
        self._last_result = result
        return result

    def terminate(self, *, reason: str = "Terminated by factory") -> LifecycleEvent:
        """Safely terminate the runtime agent."""
        if self._lifecycle.state == AgentLifecycleState.TERMINATED:
            raise ValidationError(f"Agent '{self.agent_id}' is already terminated.")
        if self._lifecycle.state != AgentLifecycleState.TERMINATING:
            self._lifecycle.transition(AgentLifecycleState.TERMINATING, reason=reason)
        return self._lifecycle.transition(AgentLifecycleState.TERMINATED, reason=reason)
