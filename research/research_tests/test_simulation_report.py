from dataclasses import FrozenInstanceError, replace

import pytest

from research.research_files import simulation_metrics as metrics
from research.research_files.simulation_observations import extract_simulation_observations
from research.research_files.simulation_report import build_simulation_run_report
from research.research_tests.campaign_fixtures import analytics, execute_direct, policy, scenario, runtime


REPORT_CONTEXT = dict(initial_accounting_state=runtime().initial_accounting_state, fee_schedule=runtime().fee_schedule)

def test_report_matches_existing_analytics_and_accounting_without_double_fees():
    config = scenario()
    steps, result = execute_direct(config)
    report = build_simulation_run_report(config, steps, result, policy(), analytics(), **REPORT_CONTEXT)
    observations = extract_simulation_observations(steps, result)
    assert report.success and report.completed_step_count == report.requested_step_count
    assert report.evidence_kind == "SYNTHETIC_STRESS"
    assert report.inventory_mark_label == "DECISION_SNAPSHOT_INVENTORY_RESEARCH_PROXY"
    assert report.market_spread_distribution == metrics.summarize_distribution(metrics.market_spread_samples(observations))
    assert report.strategy_spread_distribution == metrics.summarize_distribution(metrics.strategy_spread_samples(observations))
    assert report.order_fill_summary == metrics.summarize_order_fills(observations)
    assert report.inventory_summary == metrics.summarize_inventory(observations)
    assert report.final_accounting_state == result.final_accounting_state
    assert report.final_realized_pnl == result.final_accounting_state.realized_pnl
    assert report.fees_paid_quote == result.final_accounting_state.fees_paid_quote > 0
    assert report.total_applied_fill_count == len(observations.fills) > 0
    assert report.total_placed_order_count == len(observations.placed_orders) > 0
    markouts = metrics.markout_profile(observations, (100, 200), 100)
    coverage = metrics.markout_coverage_profile(observations, (100, 200), 100)
    posts = metrics.post_fill_move_profile(observations, (100, 200), 100, 100)
    post_coverage = metrics.post_fill_move_coverage_profile(observations, (100, 200), 100, 100)
    adverse = metrics.adverse_selection_profile(observations, (100, 200), 100, 100)
    for item in report.horizon_reports:
        side, horizon = item.side, item.horizon_ms
        assert item.markout == markouts[side][horizon]
        assert item.markout_coverage == coverage[side][horizon]
        assert item.post_fill_movement == posts[side][horizon]
        assert item.post_fill_coverage == post_coverage[side][horizon]
        assert item.adverse_selection == adverse[side][horizon]


def test_low_markout_coverage_is_quality_failure_not_execution_failure():
    config = scenario()
    steps, result = execute_direct(config)
    report = build_simulation_run_report(config, steps, result,
                                         policy(minimum_markout_coverage=0.5), analytics(horizons_ms=(100000,)), **REPORT_CONTEXT)
    assert report.success and not report.interpretable and report.failure_type is None
    assert any(issue.startswith("low_markout_coverage") for issue in report.quality_issues)


def test_markout_coverage_equal_to_caller_threshold_passes():
    config = scenario()
    steps, result = execute_direct(config)
    report = build_simulation_run_report(config, steps, result, policy(minimum_markout_coverage=0),
                                         analytics(horizons_ms=(100000,)), **REPORT_CONTEXT)
    assert report.success and report.interpretable and report.quality_issues == ()
    assert all(h.markout_coverage.coverage_ratio == 0 for h in report.horizon_reports)


def test_stale_snapshot_uses_start_exchange_time_and_threshold_boundary():
    config = scenario()
    steps, result = execute_direct(config)
    stale = tuple(replace(s, market_state=replace(s.market_state,
                                                 ticker_timestamp_ms=s.market_state.ticker_timestamp_ms - 50))
                  for s in steps)
    report = build_simulation_run_report(config, stale, result, policy(max_snapshot_age_ms=49), analytics(), **REPORT_CONTEXT)
    assert report.success and not report.interpretable and report.max_snapshot_age_ms == 50
    assert any(i.startswith("stale_snapshot") for i in report.quality_issues)
    boundary = build_simulation_run_report(config, stale, result, policy(max_snapshot_age_ms=50), analytics(), **REPORT_CONTEXT)
    assert not any(i.startswith("stale_snapshot") for i in boundary.quality_issues)
    # The exchange start is much larger than local time; end target must not be used.
    fresh = build_simulation_run_report(config, steps, result, policy(max_snapshot_age_ms=0), analytics(), **REPORT_CONTEXT)
    assert fresh.max_snapshot_age_ms == 0


def test_zero_eligible_fills_keeps_none_and_surfaces_unavailable_coverage():
    config = scenario(trade_intensity=0)
    steps, result = execute_direct(config)
    report = build_simulation_run_report(config, steps, result, policy(), analytics(), **REPORT_CONTEXT)
    assert report.success and not report.interpretable
    assert report.total_applied_fill_count == 0
    for item in report.horizon_reports:
        assert item.markout_coverage.eligible_fills == 0
        assert item.markout_coverage.coverage_ratio is None
        assert item.post_fill_coverage.coverage_ratio is None
    assert all(i.startswith("markout_coverage_unavailable") for i in report.quality_issues)


def test_report_and_nested_horizon_evidence_are_immutable():
    config = scenario()
    steps, result = execute_direct(config)
    report = build_simulation_run_report(config, steps, result, policy(), analytics(), **REPORT_CONTEXT)
    with pytest.raises(FrozenInstanceError):
        report.success = False
    with pytest.raises(FrozenInstanceError):
        report.horizon_reports[0].side = "ASK"


def test_analytics_and_policy_reject_invalid_or_ambiguous_thresholds():
    for changes in ({"max_snapshot_age_ms": -1}, {"max_snapshot_age_ms": True},
                    {"minimum_markout_coverage": 1.1}, {"minimum_markout_coverage": float("nan")}):
        with pytest.raises(ValueError):
            policy(**changes)
    for changes in ({"horizons_ms": ()}, {"horizons_ms": (1, 1)}, {"horizons_ms": (True,)},
                    {"max_lag_ms": -1}, {"max_entry_age_ms": False}):
        with pytest.raises(ValueError):
            analytics(**changes)


def test_future_snapshot_and_incomplete_result_are_rejected():
    config = scenario()
    steps, result = execute_direct(config)
    future = (replace(steps[0], market_state=replace(steps[0].market_state,
                                                    ticker_timestamp_ms=config.initial_exchange_ms + 1)),) + steps[1:]
    with pytest.raises(ValueError, match="ahead"):
        build_simulation_run_report(config, future, result, policy(), analytics(), **REPORT_CONTEXT)
    with pytest.raises(ValueError, match="same length"):
        build_simulation_run_report(config, steps, replace(result, step_results=result.step_results[:-1]), policy(), **REPORT_CONTEXT)
