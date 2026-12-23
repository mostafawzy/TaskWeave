"""Structured comparison reports for benchmark runs."""

from __future__ import annotations

from app.benchmarks.runner import BenchmarkRun


def format_markdown_report(runs: list[BenchmarkRun]) -> str:
    """Render a Markdown comparison table using only measured run data."""
    if not runs:
        return "No benchmark runs available."

    lines = [
        "| Model | Dataset | Quality | JSON validity | Avg latency (ms) | Success rate | Cases |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for run in runs:
        m = run.metrics
        json_val = f"{m.json_validity_rate:.0%}" if m.json_validity_rate is not None else "N/A"
        lat = f"{m.avg_latency_ms:.2f}" if m.avg_latency_ms is not None else "N/A"
        lines.append(
            f"| `{run.provider}:{run.model_id}` | {run.dataset_id} v{run.dataset_version} "
            f"| {m.avg_quality_score:.2f} | {json_val} | {lat} "
            f"| {m.success_rate:.0%} | {m.passed_cases}/{m.total_cases} |"
        )
    return "\n".join(lines)
