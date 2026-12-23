"""Reproducible benchmark runner using provider-independent `LLMProvider`."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from app.benchmarks.dataset import BenchmarkDataset
from app.benchmarks.evaluator import evaluate_case
from app.benchmarks.metrics import BenchmarkMetrics
from app.llm.base import LLMMessage, LLMProvider, LLMRequest
from app.llm.exceptions import ProviderError


class BenchmarkCaseResult(BaseModel):
    """Measured result for a single benchmark case."""

    model_config = ConfigDict(extra="forbid")

    case_id: str
    category: str
    passed: bool
    quality_score: float
    json_valid: bool | None = None
    latency_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    error_category: str | None = None
    notes: str = ""


class BenchmarkRun(BaseModel):
    """Serializable benchmark run record."""

    model_config = ConfigDict(extra="forbid")

    dataset_id: str
    dataset_version: str
    provider: str
    model_id: str
    metrics: BenchmarkMetrics
    case_results: list[BenchmarkCaseResult] = Field(default_factory=list)
    run_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class BenchmarkRunner:
    """Executes a `BenchmarkDataset` against any `LLMProvider`."""

    def run(
        self,
        *,
        provider: LLMProvider,
        model_id: str,
        dataset: BenchmarkDataset,
        temperature: float = 0.0,
        max_tokens: int = 512,
    ) -> BenchmarkRun:
        case_results: list[BenchmarkCaseResult] = []
        json_checks: list[bool] = []
        latencies: list[float] = []
        prompt_tokens_list: list[int] = []
        completion_tokens_list: list[int] = []

        for case in dataset.cases:
            req = LLMRequest(
                messages=[LLMMessage(role="user", content=case.prompt)],
                model=model_id,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            try:
                resp = provider.generate(req)
                eval_res = evaluate_case(case, resp.content)
                if eval_res.json_valid is not None:
                    json_checks.append(eval_res.json_valid)
                if resp.latency_ms is not None:
                    latencies.append(resp.latency_ms)
                if resp.usage and resp.usage.prompt_tokens is not None:
                    prompt_tokens_list.append(resp.usage.prompt_tokens)
                if resp.usage and resp.usage.completion_tokens is not None:
                    completion_tokens_list.append(resp.usage.completion_tokens)
                case_results.append(
                    BenchmarkCaseResult(
                        case_id=case.case_id,
                        category=case.category,
                        passed=eval_res.passed,
                        quality_score=eval_res.quality_score,
                        json_valid=eval_res.json_valid,
                        latency_ms=resp.latency_ms,
                        prompt_tokens=resp.usage.prompt_tokens if resp.usage else None,
                        completion_tokens=resp.usage.completion_tokens if resp.usage else None,
                        notes=eval_res.notes,
                    )
                )
            except ProviderError as exc:
                case_results.append(
                    BenchmarkCaseResult(
                        case_id=case.case_id,
                        category=case.category,
                        passed=False,
                        quality_score=0.0,
                        json_valid=False if case.expect_json_keys else None,
                        error_category=exc.category,
                        notes=str(exc),
                    )
                )

        total = len(case_results)
        passed = sum(1 for r in case_results if r.passed)
        metrics = BenchmarkMetrics(
            total_cases=total,
            passed_cases=passed,
            failed_cases=total - passed,
            success_rate=round(passed / total, 4) if total else 0.0,
            avg_quality_score=(
                round(sum(r.quality_score for r in case_results) / total, 4) if total else 0.0
            ),
            json_validity_rate=(
                round(sum(1 for x in json_checks if x) / len(json_checks), 4)
                if json_checks
                else None
            ),
            avg_latency_ms=(
                round(sum(latencies) / len(latencies), 2) if latencies else None
            ),
            total_prompt_tokens=sum(prompt_tokens_list) if prompt_tokens_list else None,
            total_completion_tokens=sum(completion_tokens_list) if completion_tokens_list else None,
            estimated_cost=None,
        )

        return BenchmarkRun(
            dataset_id=dataset.dataset_id,
            dataset_version=dataset.version,
            provider=provider.provider_id,
            model_id=model_id,
            metrics=metrics,
            case_results=case_results,
        )
