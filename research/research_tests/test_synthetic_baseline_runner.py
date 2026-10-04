from dataclasses import replace
from decimal import Decimal
import json

from research.research_files.simulation_baselines import SYNTHETIC_BASELINE_V1
from research.research_files.simulation_campaign import run_simulation_campaign
from research.research_files.simulation_scenarios import ScenarioRegime
from research.run_synthetic_baseline import (
    _json_value, compact_run_report, render_pilot_markdown, summarize_regimes,
)


def small_report():
    baseline = SYNTHETIC_BASELINE_V1
    return run_simulation_campaign(
        baseline.campaign_matrix(steps=30, seeds=(41,), regimes=(ScenarioRegime.CALM,)),
        baseline.runtime_config, baseline.quality_policy, baseline.analytics_config).run_reports[0]


def test_compact_export_preserves_decimal_reconciliation_coverage_without_histories():
    report = small_report()
    row = compact_run_report(report, 1.25, 4096)
    encoded = json.loads(json.dumps(row, default=_json_value))
    assert "observations" not in row and "step_results" not in row
    assert encoded["realized_pnl"] == str(report.final_realized_pnl)
    assert encoded["reconciliation"]["matches"] is True
    assert row["peak_traced_bytes"] == 4096
    assert row["quality_issues"] == report.quality_issues
    for horizon, exported in zip(report.horizon_reports, row["horizon_reports"], strict=True):
        assert exported["markout"]["p50"] == horizon.markout.p50
        assert exported["markout_coverage"]["coverage_ratio"] == horizon.markout_coverage.coverage_ratio


def test_regime_summary_preserves_seed_dispersion_and_decimal_pnl():
    base = compact_run_report(small_report(), 1)
    rows = [dict(base, seed=seed, realized_pnl=Decimal(pnl)) for seed, pnl in ((41, "-2.01"), (42, "3.02"), (43, "9.03"))]
    summary = summarize_regimes(rows)[0]
    assert summary["seeds"] == (41, 42, 43)
    assert summary["scalar_summaries"]["realized_pnl"] == dict(
        count=3, minimum=Decimal("-2.01"), median=Decimal("3.02"), maximum=Decimal("9.03"))
    assert rows[0]["realized_pnl"] == Decimal("-2.01")


def test_markdown_keeps_each_seed_horizon_and_quality_issue_visible():
    row = compact_run_report(small_report(), 1.0, 4096)
    artifact = dict(
        status="BLOCKED", baseline_id="SYNTHETIC_BASELINE_V1", source_commit="test-parent",
        python_version="test", total_duration_seconds=1.0, total_episodes=1, successful_episodes=1,
        failed_episodes=0, interpretable_episodes=0, uninterpretable_episodes=1,
        regimes=("CALM",), seeds=(41,), steps_per_episode=30, requested_decision_cycles=30,
        baseline_configuration={}, runs=[row], regime_summaries=summarize_regimes([row]))
    text = render_pilot_markdown(artifact)
    assert "SYNTHETIC BASELINE v1 PILOT: BLOCKED" in text
    assert "CALM seed 41" in text and "low_markout_coverage" in text
    assert "5000" in text and "SYNTHETIC_STRESS" in text and "not process RSS" in text


def test_zero_fill_export_preserves_none_coverage_and_empty_summaries():
    baseline = SYNTHETIC_BASELINE_V1
    config = replace(baseline.scenario_config(ScenarioRegime.CALM, 41, 4), trade_intensity=0)
    report = run_simulation_campaign((config,), baseline.runtime_config,
                                     baseline.quality_policy, baseline.analytics_config).run_reports[0]
    row = compact_run_report(report, 1)
    assert report.success and report.balance_reconciliation.matches
    assert all(h["markout_coverage"]["coverage_ratio"] is None for h in row["horizon_reports"])
    assert all(h["markout_p50"]["count"] == 0 for h in summarize_regimes([row])[0]["horizon_summaries"])
