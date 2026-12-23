"""Versioned benchmark dataset schemas and minimal reproducible seed cases."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BenchmarkCase(BaseModel):
    """Single reproducible benchmark evaluation case (no leaked answers in prompt)."""

    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    prompt: str = Field(..., min_length=1)
    expected_keywords: list[str] = Field(default_factory=list)
    expect_json_keys: list[str] = Field(default_factory=list)
    evaluation_criteria: list[str] = Field(default_factory=list)
    difficulty: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    required_capabilities: list[str] = Field(default_factory=list)
    reference_result: str | None = Field(
        default=None,
        description="Stored separately for evaluator reference; never appended to prompt.",
    )


class BenchmarkDataset(BaseModel):
    """Versioned collection of benchmark cases."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    version: str = "1.0"
    cases: list[BenchmarkCase] = Field(default_factory=list)


def load_default_benchmark_dataset() -> BenchmarkDataset:
    """Return a small, reproducible multi-category benchmark dataset."""
    return BenchmarkDataset(
        dataset_id="core-coding-agent-bench",
        version="1.0",
        cases=[
            BenchmarkCase(
                case_id="json-01",
                category="structured_json",
                prompt="Return a JSON object with keys 'status' (string) and 'items' (list of strings).",
                expect_json_keys=["status", "items"],
                evaluation_criteria=["Valid JSON object", "Contains 'status' and 'items'"],
                difficulty="LOW",
                required_capabilities=["structured_output"],
            ),
            BenchmarkCase(
                case_id="py-01",
                category="python_code_generation",
                prompt="Write a Python function `add(a: int, b: int) -> int` returning their sum.",
                expected_keywords=["def add", "return"],
                evaluation_criteria=["Defines function add", "Includes return statement"],
                difficulty="LOW",
                required_capabilities=["code_generation"],
            ),
            BenchmarkCase(
                case_id="plan-01",
                category="planning",
                prompt="Outline 3 steps to add unit tests to an existing Python package.",
                expected_keywords=["pytest", "test"],
                evaluation_criteria=["Mentions testing approach", "Clear ordered steps"],
                difficulty="MEDIUM",
                required_capabilities=["planning"],
            ),
            BenchmarkCase(
                case_id="debug-01",
                category="debugging",
                prompt="Explain why dividing by zero raises ZeroDivisionError in Python and how to guard it.",
                expected_keywords=["ZeroDivisionError", "if"],
                evaluation_criteria=["Names ZeroDivisionError", "Suggests conditional guard"],
                difficulty="LOW",
                required_capabilities=["general_reasoning"],
            ),
        ],
    )
