from dataclasses import FrozenInstanceError
from decimal import Decimal
import random

import pytest

from integration.integration_files.paper_simulation_runner import _validate_simulation_plan
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate
from research.research_files.simulation_scenarios import ScenarioRegime, generate_synthetic_scenario
from research.research_tests.campaign_fixtures import scenario


def test_same_seed_produces_identical_steps_without_global_rng_effects():
    before = random.getstate()
    first = generate_synthetic_scenario(scenario())
    assert first == generate_synthetic_scenario(scenario())
    assert random.getstate() == before


def test_different_seed_produces_different_market_paths():
    first = generate_synthetic_scenario(scenario(seed=1))
    other = generate_synthetic_scenario(scenario(seed=2))
    assert tuple(s.market_state.best_bid for s in first) != tuple(s.market_state.best_bid for s in other)


def test_all_regimes_have_valid_tick_grids_ladders_and_clock_preflight():
    for regime in ScenarioRegime:
        config = scenario(regime=regime, step_count=100)
        steps = generate_synthetic_scenario(config)
        _validate_simulation_plan(steps, config.initial_exchange_ms, None)
        assert len(steps) == 100
        for index, step in enumerate(steps):
            start = config.initial_exchange_ms + index * config.decision_interval_ms
            state = step.market_state
            assert state.ticker_timestamp_ms == start
            assert state.depth_timestamp_ms == start
            assert state.best_ask > state.best_bid > 0
            assert step.target_exchange_ms == start + config.decision_interval_ms
            assert step.decision_processed_at_ms == 2 * index
            assert step.feedback_processed_at_ms == 2 * index + 1
            assert all(start <= e.exchange_timestamp_ms <= step.target_exchange_ms for e in step.market_events)
            tops = [e for e in step.market_events if isinstance(e, TopOfBookUpdate)]
            assert len(tops) == 2 and all(e.best_ask > e.best_bid > 0 for e in tops)
            levels = [e for e in step.market_events if isinstance(e, BookLevelUpdate)]
            assert len(levels) == config.book_levels * 4
            assert {e.side for e in levels} == {"BID", "ASK"}
            for event in step.market_events:
                values = (event.best_bid, event.best_ask) if isinstance(event, TopOfBookUpdate) else (event.price,)
                for value in values:
                    ticks = Decimal(str(value)) / Decimal(str(config.tick_size))
                    assert ticks == ticks.to_integral_value() and value > 0
            if index:
                assert min(e.exchange_timestamp_ms for e in step.market_events) > start
            if index + 1 < len(steps):
                assert steps[index + 1].market_state.best_bid == tops[-1].best_bid
                assert steps[index + 1].market_state.best_ask == tops[-1].best_ask


def test_toxic_flow_moves_after_trades_in_aggressor_direction_without_lookahead():
    steps = generate_synthetic_scenario(scenario(regime=ScenarioRegime.TOXIC_FLOW, step_count=100))
    assert steps[0].market_state.buy_volume_5s == steps[0].market_state.sell_volume_5s == 0
    for index, step in enumerate(steps):
        trades = [e for e in step.market_events if isinstance(e, AggressiveTradeEvent)]
        tops = [e for e in step.market_events if isinstance(e, TopOfBookUpdate)]
        assert len({t.taker_side for t in trades}) == 1
        assert all(t.exchange_timestamp_ms < tops[-1].exchange_timestamp_ms for t in trades)
        move = (tops[-1].best_bid + tops[-1].best_ask) - (tops[0].best_bid + tops[0].best_ask)
        assert move > 0 if trades[0].taker_side == "BUY" else move < 0
        if index == 0:
            next_state = steps[1].market_state
            assert next_state.buy_volume_5s == sum(t.quantity for t in trades if t.taker_side == "BUY")
            assert next_state.sell_volume_5s == sum(t.quantity for t in trades if t.taker_side == "SELL")


def test_regime_direction_mean_reversion_and_variability_are_explicit():
    paths = {regime: generate_synthetic_scenario(scenario(regime=regime, step_count=300))
             for regime in ScenarioRegime}
    mids = {regime: [(s.market_state.best_bid + s.market_state.best_ask) / 2 for s in steps]
            for regime, steps in paths.items()}
    assert mids[ScenarioRegime.TREND_UP][-1] > mids[ScenarioRegime.TREND_UP][0]
    assert mids[ScenarioRegime.TREND_DOWN][-1] < mids[ScenarioRegime.TREND_DOWN][0]
    assert max(mids[ScenarioRegime.CHOPPY]) - min(mids[ScenarioRegime.CHOPPY]) < 0.2
    calm_changes = [abs(b - a) for a, b in zip(mids[ScenarioRegime.CALM], mids[ScenarioRegime.CALM][1:])]
    high_changes = [abs(b - a) for a, b in zip(mids[ScenarioRegime.HIGH_VOL], mids[ScenarioRegime.HIGH_VOL][1:])]
    assert max(calm_changes) < 0.011 and max(high_changes) > 0.07
    assert len({s.market_state.ask_quantity for s in paths[ScenarioRegime.HIGH_VOL]}) > 1
    assert len({round(s.market_state.best_ask - s.market_state.best_bid, 5)
                for s in paths[ScenarioRegime.HIGH_VOL]}) > 1


def test_zero_trade_intensity_has_no_future_flow_or_prints():
    steps = generate_synthetic_scenario(scenario(trade_intensity=0))
    assert not any(isinstance(e, AggressiveTradeEvent) for s in steps for e in s.market_events)
    assert all(s.market_state.buy_volume_5s == s.market_state.sell_volume_5s == 0 for s in steps)


def test_downtrend_price_floor_preserves_positive_ladder():
    config = scenario(reference_price=0.2, regime=ScenarioRegime.TREND_DOWN, step_count=200)
    assert all(e.price > 0 for s in generate_synthetic_scenario(config)
               for e in s.market_events if isinstance(e, BookLevelUpdate))


def test_clock_epochs_remain_independent_and_short_intervals_causal():
    config = scenario(initial_exchange_ms=0, decision_interval_ms=4, trade_intensity=5)
    steps = generate_synthetic_scenario(config)
    _validate_simulation_plan(steps, 0, None)
    assert steps[0].decision_processed_at_ms == 0
    for step in steps:
        assert all(e.exchange_timestamp_ms < step.target_exchange_ms for e in step.market_events
                   if isinstance(e, AggressiveTradeEvent))


def test_invalid_scenario_parameters_and_immutable_config():
    for field, value in (("symbol", " BTC/USDT"), ("regime", "CALM"), ("seed", True),
                         ("step_count", 0), ("initial_exchange_ms", -1), ("decision_interval_ms", 3),
                         ("baseline_spread_ticks", 0), ("book_levels", False),
                         ("reference_price", 100.001), ("tick_size", 0),
                         ("displayed_quantity", float("inf")), ("trade_quantity", 0),
                         ("trade_intensity", float("nan")), ("reference_price", 0.01)):
        with pytest.raises(ValueError):
            scenario(**{field: value})
    with pytest.raises(FrozenInstanceError):
        scenario().seed = 42


def test_tiny_unrepresentable_ticks_fail_instead_of_locked_markets():
    config = scenario(reference_price=1e10, tick_size=1e-10)
    with pytest.raises(ValueError, match="distinct float quotes"):
        generate_synthetic_scenario(config)
