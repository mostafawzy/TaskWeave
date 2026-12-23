"""Deterministic evaluator for benchmark cases."""

from __future__ import annotations

import json

from pydantic import BaseModel, ConfigDict

from app.benchmarks.dataset import BenchmarkCase


class CaseEvaluation(BaseModel):
    """Deterministic evaluation result for a single case."""

    model_config = ConfigDict(extra="forbid")

    passed: bool
    quality_score: float
    json_valid: bool | None = None
    evaluation_method: str = "deterministic"
    notes: str = ""


def evaluate_case(case: BenchmarkCase, content: str) -> CaseEvaluation:
    """Evaluate model output deterministically without relying on an LLM judge."""
    if not content.strip():
        return CaseEvaluation(
            passed=False,
            quality_score=0.0,
            json_valid=False if case.expect_json_keys else None,
            notes="Empty output.",
        )

    checks_passed = 0
    total_checks = 0
    json_valid: bool | None = None
    notes_parts: list[str] = []

    if case.expect_json_keys:
        total_checks += 1
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict) and all(k in parsed for k in case.expect_json_keys):
                json_valid = True
                checks_passed += 1
            else:
                json_valid = False
                notes_parts.append(f"Missing expected JSON keys: {case.expect_json_keys}")
        except json.JSONDecodeError:
            json_valid = False
            notes_parts.append("Output is not valid JSON.")

    lowered = content.lower()
    for kw in case.expected_keywords:
        total_checks += 1
        if kw.lower() in lowered:
            checks_passed += 1
        else:
            notes_parts.append(f"Missing expected keyword: '{kw}'")

    if total_checks == 0:
        return CaseEvaluation(passed=True, quality_score=1.0, json_valid=json_valid)

    score = round(checks_passed / total_checks, 4)
    return CaseEvaluation(
        passed=checks_passed == total_checks,
        quality_score=score,
        json_valid=json_valid,
        notes="; ".join(notes_parts),
    )
