"""Isolated agent context assembly with secret redaction and size limits."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ValidationError
from app.core.logging import redact_secrets
from app.schemas.agent import AgentSpec


def _validate_safe_ref(ref: str) -> str:
    """Reject path traversal patterns in artifact/context references."""
    normalized = ref.replace("\\", "/").strip()
    if not normalized:
        raise ValidationError("Context or artifact reference must not be empty.")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise ValidationError(f"Absolute paths are not allowed in artifact references: '{ref}'.")
    parts = PurePosixPath(normalized).parts
    if ".." in parts:
        raise ValidationError(f"Path traversal ('..') is not allowed in reference: '{ref}'.")
    return normalized


class ContextEntry(BaseModel):
    """Metadata-tagged context entry scoped to an agent."""

    model_config = ConfigDict(extra="forbid")

    ref_id: str
    source: str
    content: str
    content_type: str = "text/plain"
    version: int = Field(default=1, ge=1)
    relevance: float = Field(default=1.0, ge=0.0, le=1.0)
    visibility: Literal["agent_private", "shared_approved"] = "agent_private"


class AgentContext(BaseModel):
    """Isolated, size-bounded context assembled for a specific agent."""

    model_config = ConfigDict(extra="forbid")

    agent_id: str
    task_id: str | None = None
    objective: str
    acceptance_criteria: list[str] = Field(default_factory=list)
    entries: list[ContextEntry] = Field(default_factory=list)
    artifact_refs: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    total_chars: int = Field(default=0, ge=0)
    filtered_refs: list[str] = Field(default_factory=list)


class ContextManager:
    """Assembles isolated agent contexts without leaking secrets or unrelated data."""

    def __init__(self, max_context_chars: int = 32_000) -> None:
        self._max_context_chars = max_context_chars

    def assemble(
        self,
        spec: AgentSpec,
        *,
        available_entries: list[ContextEntry] | None = None,
        approved_artifacts: set[str] | None = None,
        constraints: list[str] | None = None,
    ) -> AgentContext:
        allowed_refs = {_validate_safe_ref(r) for r in spec.input_context_refs}
        safe_artifacts = [_validate_safe_ref(a) for a in spec.input_artifacts]

        # Enforce explicit artifact allowlist when provided
        if approved_artifacts is not None:
            approved_norm = {_validate_safe_ref(a) for a in approved_artifacts}
            unauthorized = [a for a in safe_artifacts if a not in approved_norm]
            if unauthorized:
                raise ValidationError(
                    f"Agent '{spec.id}' requested unauthorized artifact(s): {unauthorized}."
                )

        # Isolate entries: only include entries explicitly referenced or marked shared_approved
        selected: list[ContextEntry] = []
        for entry in available_entries or []:
            safe_ref = _validate_safe_ref(entry.ref_id)
            if safe_ref in allowed_refs or (
                entry.visibility == "shared_approved" and safe_ref in safe_artifacts
            ):
                selected.append(
                    entry.model_copy(
                        update={
                            "ref_id": safe_ref,
                            "content": redact_secrets(entry.content),
                        }
                    )
                )

        # Prioritize higher relevance deterministically
        selected.sort(key=lambda e: (-e.relevance, e.ref_id))

        # Preserve objective and acceptance criteria first; budget the rest
        reserved_chars = len(spec.objective) + sum(len(ac) for ac in spec.acceptance_criteria)
        if reserved_chars > self._max_context_chars:
            raise ValidationError(
                f"Critical objective and acceptance criteria ({reserved_chars} chars) exceed "
                f"max_context_chars ({self._max_context_chars}) for agent '{spec.id}'."
            )

        included: list[ContextEntry] = []
        filtered: list[str] = []
        running_chars = reserved_chars

        for entry in selected:
            entry_len = len(entry.content)
            if running_chars + entry_len <= self._max_context_chars:
                included.append(entry)
                running_chars += entry_len
            else:
                filtered.append(entry.ref_id)

        return AgentContext(
            agent_id=spec.id,
            task_id=spec.task_id,
            objective=redact_secrets(spec.objective),
            acceptance_criteria=[redact_secrets(ac) for ac in spec.acceptance_criteria],
            entries=included,
            artifact_refs=safe_artifacts,
            constraints=list(constraints or []),
            total_chars=running_chars,
            filtered_refs=filtered,
        )
