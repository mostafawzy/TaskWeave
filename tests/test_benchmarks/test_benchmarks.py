"""Offline tests for the Phase 4 benchmarking framework."""

from __future__ import annotations

import json
from typing import Any

from app.benchmarks.dataset import load_default_benchmark_dataset
from app.benchmarks.reports import format_markdown_report
from app.benchmarks.runner import BenchmarkRunner
from app.llm.base import LLMRequest, LLMResponse, TokenUsage
from app.storage.sqlite import SQLiteStorage


class _BenchMockProvider:
    @property
    def provider_id(self) -> str:
        return "mock"

    def is_configured(self) -> bool:
        return True

    def generate(self, request: LLMRequest) -> LLMResponse:
        prompt = request.messages[0].content.lower()
        if "json" in prompt:
            content = json.dumps({"status": "ok", "items": ["a"]})
        elif "def add" in prompt or "add(" in prompt:
            content = "def add(a: int, b: int) -> int:\n    return a + b"
        elif "unit tests" in prompt:
            content = "1. Install pytest\n2. Write test functions\n3. Run pytest"
        else:
            content = "ZeroDivisionError happens when dividing by zero; use an if guard."
        return LLMResponse(
            content=content,
            provider="mock",
            model=request.model or "bench-m1",
            latency_ms=100.0,
            usage=TokenUsage(prompt_tokens=10, completion_tokens=15, total_tokens=25),
        )

    def generate_structured(self, request: LLMRequest, schema: dict[str, Any]) -> LLMResponse:
        return self.generate(request)

    def get_metadata(self) -> dict[str, Any]:
        return {}


def test_benchmark_runner_report_and_persistence() -> None:
    dataset = load_default_benchmark_dataset()
    run = BenchmarkRunner().run(
        provider=_BenchMockProvider(),
        model_id="bench-m1",
        dataset=dataset,
    )
    assert run.metrics.total_cases == 4
    assert run.metrics.passed_cases == 4
    assert run.metrics.success_rate == 1.0
    assert run.metrics.json_validity_rate == 1.0
    assert run.metrics.estimated_cost is None  # Never fabricated

    report = format_markdown_report([run])
    assert "mock:bench-m1" in report
    assert "100%" in report

    storage = SQLiteStorage("sqlite:///:memory:")
    storage.initialize()
    try:
        storage.save_benchmark_run(run)
        assert len(storage.list_benchmark_runs(dataset.dataset_id)) == 1
    finally:
        storage.close()
