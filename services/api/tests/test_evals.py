"""Tests for the offline evaluation suite runner.

The runner must execute cleanly without network/database access and must
report a 0% RBAC unauthorized leak rate on the shipped benchmark.
"""

from pathlib import Path

from evals.run_eval import load_benchmark, run_evaluation


def test_benchmark_dataset_has_sixteen_cases() -> None:
    dataset_path = (
        Path(__file__).resolve().parents[1] / "evals" / "benchmark_dataset.json"
    )

    cases = load_benchmark(dataset_path)

    assert len(cases) == 16


def test_evaluation_runs_cleanly_with_zero_rbac_leakage(
    tmp_path: Path,
) -> None:
    report_path = tmp_path / "evaluation_report.md"

    report = run_evaluation(report_path=report_path)

    assert report.metrics.total_cases == 16
    assert report.corpus_chunks > 0
    assert report.metrics.rbac_leak_rate == 0.0
    assert report.metrics.injection_block_rate == 1.0
    assert report.metrics.denial_accuracy == 1.0
    assert report.metrics.hitl_accuracy == 1.0
    assert report_path.exists()
    content = report_path.read_text(encoding="utf-8")
    assert "RBAC Unauthorized Leak Rate" in content
    assert "0.0%" in content
