"""Tests for ContextManager isolation, secret redaction, and size limits."""

from __future__ import annotations

import pytest

from app.agents.context import ContextEntry, ContextManager
from app.core.exceptions import ValidationError
from app.schemas.agent import AgentSpec


def test_context_isolation_and_secret_redaction() -> None:
    spec = AgentSpec(
        id="a1",
        role="Specialist",
        objective="Build module",
        input_context_refs=["ctx-allowed"],
        input_artifacts=["docs/spec.md"],
        acceptance_criteria=["AC-1"],
    )
    entries = [
        ContextEntry(ref_id="ctx-allowed", source="repo", content="key=nvapi-secret123456"),
        ContextEntry(ref_id="ctx-private-other", source="other-agent", content="do not leak"),
    ]
    ctx = ContextManager(max_context_chars=500).assemble(
        spec,
        available_entries=entries,
        approved_artifacts={"docs/spec.md"},
    )
    assert len(ctx.entries) == 1
    assert ctx.entries[0].ref_id == "ctx-allowed"
    assert "nvapi-secret123456" not in ctx.entries[0].content


def test_context_unauthorized_and_path_traversal_rejected() -> None:
    spec = AgentSpec(
        id="a1",
        role="Specialist",
        objective="Obj",
        input_artifacts=["../secrets.env"],
    )
    with pytest.raises(ValidationError, match="Path traversal"):
        ContextManager().assemble(spec)

    spec2 = AgentSpec(
        id="a2",
        role="Specialist",
        objective="Obj",
        input_artifacts=["docs/private.md"],
    )
    with pytest.raises(ValidationError, match="unauthorized artifact"):
        ContextManager().assemble(spec2, approved_artifacts={"docs/public.md"})


def test_context_size_limit_filters_and_preserves_ac() -> None:
    spec = AgentSpec(
        id="a1",
        role="Specialist",
        objective="Obj",
        input_context_refs=["c1", "c2"],
        acceptance_criteria=["Must pass"],
    )
    entries = [
        ContextEntry(ref_id="c1", source="repo", content="A" * 10, relevance=0.9),
        ContextEntry(ref_id="c2", source="repo", content="B" * 50, relevance=0.2),
    ]
    ctx = ContextManager(max_context_chars=30).assemble(spec, available_entries=entries)
    assert ctx.acceptance_criteria == ["Must pass"]
    assert [e.ref_id for e in ctx.entries] == ["c1"]
    assert ctx.filtered_refs == ["c2"]
