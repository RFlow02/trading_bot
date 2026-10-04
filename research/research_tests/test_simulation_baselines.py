from dataclasses import FrozenInstanceError, asdict, replace
from decimal import Decimal
from unittest.mock import patch

import pytest

from integration.integration_files.paper_simulation_runner import (
    _validate_simulation_plan, run_paper_simulation, validate_simulation_plan,
)
from research.research_files import simulation_campaign as campaign
from research.research_files.simulation_baselines import SYNTHETIC_BASELINE_V1, SyntheticBaselineV1
from research.research_files.simulation_scenarios import ScenarioRegime, generate_synthetic_scenario


def test_baseline_identity_and_nested_values_are_frozen_without_economic_overrides():
    baseline = SYNTHETIC_BASELINE_V1
    assert baseline.baseline_id == "SYNTHETIC_BASELINE_V1"
    assert baseline.evidence_kind == "SYNTHETIC_STRESS"
    assert SyntheticBaselineV1() == baseline
    with pytest.raises(FrozenInstanceError):
        baseline.baseline_id = "V2"
    with pytest.raises(FrozenInstanceError):
        baseline.runtime_config.quote_config.bid_k = 2
    with pytest.raises(TypeError):
        SyntheticBaselineV1(runtime_config=None)


def test_exact_baseline_runtime_values_remain_stable():
    runtime = SYNTHETIC_BASELINE_V1.runtime_config
    assert asdict(runtime.initial_accounting_state) == dict(
        symbol="SYNTH/USDT", base_quantity=Decimal("5"), quote_quantity=Decimal("500"),
        average_cost=Decimal("100"), realized_pnl=Decimal("0"), fees_paid_quote=Decimal("0"))
    assert asdict(runtime.fee_schedule) == dict(maker_rate=Decimal("0"), taker_rate=Decimal("0.001"))
    assert asdict(runtime.quote_config) == dict(
        num_levels=1, bid_k=1.0, ask_k=1.0, bid_step=0.5, ask_step=0.5,
        bid_target_notional=20.0, ask_target_notional=20.0, bid_size_decay=1.0,
        ask_size_decay=1.0, min_spread_bps=2.0)
    assert asdict(runtime.instrument_constraints) == dict(tick_size=0.01, minimum_order_notional=0.0)
    assert runtime.execution_constraints.quote_constraints is runtime.instrument_constraints
    assert runtime.execution_constraints.amount_step == runtime.execution_constraints.minimum_amount == 0.1
    assert asdict(runtime.inventory_config) == dict(
        target_base_ratio=0.5, k_skew_strength=0.2, min_base_ratio=0.2, max_base_ratio=0.8)
    assert asdict(runtime.latency_config) == dict(
        place_arrival_ms=5, place_ack_ms=10, cancel_arrival_ms=5, cancel_effective_ms=10)
    assert runtime.max_book_age_ms == 1000
    assert runtime.volatility_config is runtime.sizing_config is None


def test_exact_baseline_market_quality_and_analytics_values_remain_stable():
    baseline = SYNTHETIC_BASELINE_V1
    assert asdict(baseline.scenario_template) == dict(
        symbol="SYNTH/USDT", regime=ScenarioRegime.CALM, seed=41, step_count=2000,
        initial_exchange_ms=1_000_000, decision_interval_ms=100, reference_price=100.0,
        tick_size=0.01, baseline_spread_ticks=6, book_levels=8, displayed_quantity=0.2,
        trade_intensity=2.0, trade_quantity=1.0)
    assert asdict(baseline.quality_policy) == dict(max_snapshot_age_ms=0, minimum_markout_coverage=0.80)
    assert asdict(baseline.analytics_config) == dict(
        horizons_ms=(100, 500, 1000, 5000), max_lag_ms=250, max_entry_age_ms=250)


def test_campaign_matrix_is_exact_deterministic_and_varies_only_regime_and_seed():
    baseline = SYNTHETIC_BASELINE_V1
    first = baseline.campaign_matrix()
    assert first == baseline.campaign_matrix() and len(first) == 18
    assert sum(s.step_count for s in first) == 36000
    assert tuple((s.regime, s.seed) for s in first) == tuple(
        (regime, seed) for regime in ScenarioRegime for seed in (41, 42, 43))
    common = asdict(baseline.scenario_template)
    for config in first:
        values = asdict(config)
        for axis in ("regime", "seed"):
            values.pop(axis)
        assert values == {k: v for k, v in common.items() if k not in ("regime", "seed")}
        assert config.symbol == baseline.runtime_config.initial_accounting_state.symbol
        assert config.tick_size == baseline.runtime_config.instrument_constraints.tick_size


def test_matrix_rejects_nonindependent_axes_and_invalid_lengths():
    for changes in (dict(seeds=(41, 41)), dict(seeds=()), dict(seeds=(True,)),
                    dict(regimes=(ScenarioRegime.CALM, ScenarioRegime.CALM)),
                    dict(regimes=("CALM",)), dict(steps=0)):
        with pytest.raises(ValueError):
            SYNTHETIC_BASELINE_V1.campaign_matrix(**changes)


def test_public_preflight_preserves_private_error_classes_messages_and_no_mutation():
    config = SYNTHETIC_BASELINE_V1.scenario_config(ScenarioRegime.CALM, 41, 5)
    steps = generate_synthetic_scenario(config)
    cases = [steps,
             (replace(steps[0], target_exchange_ms=0),) + steps[1:],
             (replace(steps[0], feedback_processed_at_ms=-1),) + steps[1:],
             (replace(steps[0], market_state=replace(steps[0].market_state,
                                                   ticker_timestamp_ms=config.initial_exchange_ms + 1)),) + steps[1:]]
    for plan in cases:
        outcomes = []
        for validate in (_validate_simulation_plan, validate_simulation_plan):
            try:
                outcomes.append(validate(plan, config.initial_exchange_ms, None))
            except ValueError as error:
                outcomes.append((type(error), str(error)))
        assert outcomes[0] == outcomes[1]
    validate_simulation_plan(steps, config.initial_exchange_ms)
    with pytest.raises(ValueError, match="local time"):
        validate_simulation_plan(steps, config.initial_exchange_ms, 99)


def test_real_baseline_closed_loop_reconciles_and_keeps_zero_maker_fee():
    baseline = SYNTHETIC_BASELINE_V1
    result = campaign.run_simulation_campaign(baseline.campaign_matrix(steps=80, seeds=(41,),
                                             regimes=(ScenarioRegime.CALM,)), baseline.runtime_config,
                                             baseline.quality_policy, baseline.analytics_config)
    report = result.run_reports[0]
    assert report.success and report.completed_step_count == 80, report.failure_message
    assert report.total_applied_fill_count > 0
    assert report.balance_reconciliation.matches
    assert report.balance_reconciliation.expected_fees_paid_quote == report.fees_paid_quote == 0
    assert {f.side for f in report.observations.fills} == {"BID", "ASK"}


def test_baseline_multiple_seeds_keep_fresh_mutable_runtime_and_reconcile():
    captured = []
    def inspect(**kwargs):
        if not captured or kwargs["paper_exchange"] is not captured[-1]["paper_exchange"]:
            captured.append(kwargs.copy())
            assert kwargs["local_time_guard"].last_local_ms is None
            assert kwargs["order_store"].orders_by_client_id == {}
            assert kwargs["audit_trail"].entries() == ()
            assert kwargs["id_generator"].next_sequence == 1
            assert kwargs["initial_processed_fill_ids"] == frozenset()
        return run_paper_simulation(**kwargs)
    baseline = SYNTHETIC_BASELINE_V1
    with patch.object(campaign, "run_paper_simulation", side_effect=inspect):
        result = campaign.run_simulation_campaign(
            baseline.campaign_matrix(steps=25, seeds=(41, 42), regimes=(ScenarioRegime.CALM,)),
            baseline.runtime_config, baseline.quality_policy, baseline.analytics_config)
    assert len(captured) == result.successful_episodes == 2
    for name in ("event_queue", "paper_exchange", "order_store", "audit_trail", "id_generator", "local_time_guard"):
        assert captured[0][name] is not captured[1][name]
    assert captured[0]["paper_exchange"]._clock is not captured[1]["paper_exchange"]._clock
    assert all(r.balance_reconciliation.matches for r in result.run_reports)
