import math
from dataclasses import FrozenInstanceError, replace
from decimal import Decimal, localcontext
from unittest.mock import patch

import pytest

from research.research_files.simulation_metrics import (
    HorizonCoverageSummary,
    adverse_selection_profile,
    inventory_exposure_samples,
    market_spread_samples,
    markout_profile,
    markout_coverage_profile,
    markout_samples_by_horizon,
    post_fill_move_profile,
    post_fill_move_coverage_profile,
    post_fill_move_samples_by_horizon,
    strategy_spread_samples,
    summarize_distribution,
    summarize_inventory,
    summarize_horizon_coverage,
    summarize_order_fills,
)
from research.research_files.simulation_observations import (
    SimulationFillObservation,
    SimulationObservations,
    SimulationStepObservation,
    SimulationOrderObservation,
)


def make_step(
    sequence: int,
    best_bid: float,
    best_ask: float,
    our_bid: float,
    our_ask: float,
) -> SimulationStepObservation:
    return SimulationStepObservation(
        sequence=sequence,
        decision_id=f"decision-{sequence}",
        symbol="BTC/USDT",
        decision_processed_at_ms=5000 + sequence,
        feedback_processed_at_ms=5100 + sequence,
        target_exchange_ms=1000 + sequence,
        ticker_timestamp_ms=1000 + sequence,
        best_bid=best_bid,
        best_ask=best_ask,
        quote_bid_prices=(our_bid,),
        quote_ask_prices=(our_ask,),
        base_quantity=Decimal("0"),
        quote_quantity=Decimal("1000"),
        average_cost=None,
        realized_pnl=Decimal("0"),
        fees_paid_quote=Decimal("0"),
    )


def test_spread_samples_and_distribution_summary():
    observations = SimulationObservations(
        steps=(
            make_step(
                sequence=1,
                best_bid=99.95,
                best_ask=100.05,
                our_bid=99.96,
                our_ask=100.04,
            ),
            make_step(
                sequence=2,
                best_bid=99.90,
                best_ask=100.10,
                our_bid=99.92,
                our_ask=100.08,
            ),
            make_step(
                sequence=3,
                best_bid=99.85,
                best_ask=100.15,
                our_bid=99.88,
                our_ask=100.12,
            ),
        ),
        fills=(),
        placed_orders=(),
    )

    market_samples = market_spread_samples(observations)
    strategy_samples = strategy_spread_samples(observations)

    assert len(market_samples) == 3
    assert len(strategy_samples) == 3

    assert math.isclose(market_samples[0], 10.0)
    assert math.isclose(market_samples[1], 20.0)
    assert math.isclose(market_samples[2], 30.0)

    assert math.isclose(strategy_samples[0], 8.0)
    assert math.isclose(strategy_samples[1], 16.0)
    assert math.isclose(strategy_samples[2], 24.0)

    market_summary = summarize_distribution(
        market_samples
    )

    assert market_summary.count == 3
    assert math.isclose(
        market_summary.mean,
        20.0,
    )
    assert math.isclose(
        market_summary.p05,
        11.0,
    )
    assert math.isclose(
        market_summary.p25,
        15.0,
    )
    assert math.isclose(
        market_summary.p50,
        20.0,
    )
    assert math.isclose(
        market_summary.p75,
        25.0,
    )
    assert math.isclose(
        market_summary.p95,
        29.0,
    )

    strategy_summary = summarize_distribution(
        strategy_samples
    )

    assert strategy_summary.count == 3
    assert math.isclose(
        strategy_summary.mean,
        16.0,
    )
    assert math.isclose(
        strategy_summary.p05,
        8.8,
    )
    assert math.isclose(
        strategy_summary.p25,
        12.0,
    )
    assert math.isclose(
        strategy_summary.p50,
        16.0,
    )
    assert math.isclose(
        strategy_summary.p75,
        20.0,
    )
    assert math.isclose(
        strategy_summary.p95,
        23.2,
    )


def test_markout_samples_by_horizon_for_bid_and_ask():
    observations = SimulationObservations(
        steps=(
            make_step(
                sequence=1,
                best_bid=99.95,
                best_ask=100.05,
                our_bid=99.96,
                our_ask=100.04,
            ),
            SimulationStepObservation(
                sequence=2,
                decision_id="decision-2",
                symbol="BTC/USDT",
                decision_processed_at_ms=5200,
                feedback_processed_at_ms=5201,
                target_exchange_ms=1150,
                ticker_timestamp_ms=1150,
                best_bid=100.00,
                best_ask=100.10,
                quote_bid_prices=(99.96,),
                quote_ask_prices=(100.04,),
                base_quantity=Decimal("0"),
                quote_quantity=Decimal("1000"),
                average_cost=None,
                realized_pnl=Decimal("0"),
                fees_paid_quote=Decimal("0"),
            ),
            SimulationStepObservation(
                sequence=3,
                decision_id="decision-3",
                symbol="BTC/USDT",
                decision_processed_at_ms=5600,
                feedback_processed_at_ms=5601,
                target_exchange_ms=1550,
                ticker_timestamp_ms=1550,
                best_bid=100.10,
                best_ask=100.20,
                quote_bid_prices=(99.96,),
                quote_ask_prices=(100.04,),
                base_quantity=Decimal("0"),
                quote_quantity=Decimal("1000"),
                average_cost=None,
                realized_pnl=Decimal("0"),
                fees_paid_quote=Decimal("0"),
            ),
            SimulationStepObservation(
                sequence=4,
                decision_id="decision-4",
                symbol="BTC/USDT",
                decision_processed_at_ms=6100,
                feedback_processed_at_ms=6101,
                target_exchange_ms=2050,
                ticker_timestamp_ms=2050,
                best_bid=100.20,
                best_ask=100.30,
                quote_bid_prices=(99.96,),
                quote_ask_prices=(100.04,),
                base_quantity=Decimal("0"),
                quote_quantity=Decimal("1000"),
                average_cost=None,
                realized_pnl=Decimal("0"),
                fees_paid_quote=Decimal("0"),
            ),
        ),
        fills=(
            SimulationFillObservation(
                sequence=1,
                fill_id="bid-fill",
                client_order_id="bid-order",
                symbol="BTC/USDT",
                side="BID",
                fill_price=100.0,
                fill_quantity=0.4,
                exchange_timestamp_ms=1050,
                processed_at_ms=5001,
            ),
            SimulationFillObservation(
                sequence=1,
                fill_id="ask-fill",
                client_order_id="ask-order",
                symbol="BTC/USDT",
                side="ASK",
                fill_price=100.0,
                fill_quantity=0.4,
                exchange_timestamp_ms=1050,
                processed_at_ms=5001,
            ),
        ),
        placed_orders=(),
    )

    samples = markout_samples_by_horizon(
        observations,
        horizons_ms=(100, 500, 1000, 5000),
        max_lag_ms=50,
    )

    assert len(samples["BID"][100]) == 1
    assert len(samples["BID"][500]) == 1
    assert len(samples["BID"][1000]) == 1
    assert samples["BID"][5000] == ()

    assert len(samples["ASK"][100]) == 1
    assert len(samples["ASK"][500]) == 1
    assert len(samples["ASK"][1000]) == 1
    assert samples["ASK"][5000] == ()

    assert math.isclose(
        samples["BID"][100][0],
        5.0,
    )
    assert math.isclose(
        samples["BID"][500][0],
        15.0,
    )
    assert math.isclose(
        samples["BID"][1000][0],
        25.0,
    )

    assert math.isclose(
        samples["ASK"][100][0],
        -5.0,
    )
    assert math.isclose(
        samples["ASK"][500][0],
        -15.0,
    )
    assert math.isclose(
        samples["ASK"][1000][0],
        -25.0,
    )

    profile = markout_profile(
        observations,
        horizons_ms=(100, 500, 1000, 5000),
        max_lag_ms=50,
    )

    bid_100 = profile["BID"][100]
    ask_100 = profile["ASK"][100]

    assert bid_100.count == 1
    assert math.isclose(bid_100.mean, 5.0)
    assert math.isclose(bid_100.p05, 5.0)
    assert math.isclose(bid_100.p25, 5.0)
    assert math.isclose(bid_100.p50, 5.0)
    assert math.isclose(bid_100.p75, 5.0)
    assert math.isclose(bid_100.p95, 5.0)

    assert ask_100.count == 1
    assert math.isclose(ask_100.mean, -5.0)
    assert math.isclose(ask_100.p05, -5.0)
    assert math.isclose(ask_100.p50, -5.0)
    assert math.isclose(ask_100.p95, -5.0)

    missing = profile["BID"][5000]

    assert missing.count == 0
    assert missing.mean is None
    assert missing.p05 is None
    assert missing.p25 is None
    assert missing.p50 is None
    assert missing.p75 is None
    assert missing.p95 is None


def test_post_fill_move_separates_entry_edge_from_adverse_selection():
    observations = SimulationObservations(
        steps=(
            SimulationStepObservation(
                sequence=1,
                decision_id="decision-1",
                symbol="BTC/USDT",
                decision_processed_at_ms=5000,
                feedback_processed_at_ms=5001,
                target_exchange_ms=1000,
                ticker_timestamp_ms=1000,
                best_bid=99.95,
                best_ask=100.05,
                quote_bid_prices=(99.95,),
                quote_ask_prices=(100.05,),
                base_quantity=Decimal("0"),
                quote_quantity=Decimal("1000"),
                average_cost=None,
                realized_pnl=Decimal("0"),
                fees_paid_quote=Decimal("0"),
            ),
            SimulationStepObservation(
                sequence=2,
                decision_id="decision-2",
                symbol="BTC/USDT",
                decision_processed_at_ms=5200,
                feedback_processed_at_ms=5201,
                target_exchange_ms=1150,
                ticker_timestamp_ms=1150,
                best_bid=99.95,
                best_ask=100.05,
                quote_bid_prices=(99.95,),
                quote_ask_prices=(100.05,),
                base_quantity=Decimal("0"),
                quote_quantity=Decimal("1000"),
                average_cost=None,
                realized_pnl=Decimal("0"),
                fees_paid_quote=Decimal("0"),
            ),
            SimulationStepObservation(
                sequence=3,
                decision_id="decision-3",
                symbol="BTC/USDT",
                decision_processed_at_ms=5600,
                feedback_processed_at_ms=5601,
                target_exchange_ms=1550,
                ticker_timestamp_ms=1550,
                best_bid=99.85,
                best_ask=99.95,
                quote_bid_prices=(99.95,),
                quote_ask_prices=(100.05,),
                base_quantity=Decimal("0"),
                quote_quantity=Decimal("1000"),
                average_cost=None,
                realized_pnl=Decimal("0"),
                fees_paid_quote=Decimal("0"),
            ),
        ),
        fills=(
            SimulationFillObservation(
                sequence=1,
                fill_id="bid-fill",
                client_order_id="bid-order",
                symbol="BTC/USDT",
                side="BID",
                fill_price=99.95,
                fill_quantity=0.4,
                exchange_timestamp_ms=1050,
                processed_at_ms=5001,
            ),
        ),
        placed_orders=(),
    )

    markouts = markout_samples_by_horizon(
        observations,
        horizons_ms=(100, 500),
        max_lag_ms=50,
    )

    post_fill_moves = (
        post_fill_move_samples_by_horizon(
            observations,
            horizons_ms=(100, 500),
            max_lag_ms=50,
            max_entry_age_ms=100,
        )
    )

    assert math.isclose(
        markouts["BID"][100][0],
        5.002501250625313,
    )

    assert math.isclose(
        post_fill_moves["BID"][100][0],
        0.0,
        abs_tol=1e-12,
    )

    assert math.isclose(
        post_fill_moves["BID"][500][0],
        -10.005002501250626,
    )

    profile = post_fill_move_profile(
        observations,
        horizons_ms=(100, 500),
        max_lag_ms=50,
        max_entry_age_ms=100,
    )

    assert profile["BID"][100].count == 1
    assert math.isclose(
        profile["BID"][100].p50,
        0.0,
        abs_tol=1e-12,
    )

    assert profile["BID"][500].count == 1
    assert profile["BID"][500].p50 < 0

    adverse = adverse_selection_profile(
        observations,
        horizons_ms=(100, 500),
        max_lag_ms=50,
        max_entry_age_ms=100,
    )

    assert (
        adverse["BID"][100].distribution.count
        == 1
    )
    assert math.isclose(
        adverse["BID"][100].distribution.p50,
        0.0,
        abs_tol=1e-12,
    )
    assert (
        adverse["BID"][100].adverse_ratio
        == 0.0
    )

    assert (
        adverse["BID"][500].distribution.count
        == 1
    )
    assert (
        adverse["BID"][500].distribution.p50
        < 0
    )
    assert (
        adverse["BID"][500].adverse_ratio
        == 1.0
    )

def test_order_fill_summary_full_partial_and_unfilled():
    observations = SimulationObservations(
        steps=(),
        placed_orders=(
            SimulationOrderObservation(
                sequence=1,
                client_order_id="order-full",
                symbol="BTC/USDT",
                side="BID",
                price=100.0,
                original_quantity=1.0,
                created_at_ms=5000,
            ),
            SimulationOrderObservation(
                sequence=1,
                client_order_id="order-partial",
                symbol="BTC/USDT",
                side="ASK",
                price=101.0,
                original_quantity=1.0,
                created_at_ms=5000,
            ),
            SimulationOrderObservation(
                sequence=1,
                client_order_id="order-unfilled",
                symbol="BTC/USDT",
                side="BID",
                price=99.0,
                original_quantity=1.0,
                created_at_ms=5000,
            ),
        ),
        fills=(
            SimulationFillObservation(
                sequence=1,
                fill_id="fill-full-1",
                client_order_id="order-full",
                symbol="BTC/USDT",
                side="BID",
                fill_price=100.0,
                fill_quantity=0.4,
                exchange_timestamp_ms=5100,
                processed_at_ms=5200,
            ),
            SimulationFillObservation(
                sequence=1,
                fill_id="fill-full-2",
                client_order_id="order-full",
                symbol="BTC/USDT",
                side="BID",
                fill_price=100.0,
                fill_quantity=0.6,
                exchange_timestamp_ms=5150,
                processed_at_ms=5200,
            ),
            SimulationFillObservation(
                sequence=1,
                fill_id="fill-partial",
                client_order_id="order-partial",
                symbol="BTC/USDT",
                side="ASK",
                fill_price=101.0,
                fill_quantity=0.4,
                exchange_timestamp_ms=5175,
                processed_at_ms=5200,
            ),
        ),
    )

    summary = summarize_order_fills(observations)

    assert summary.placed_orders == 3
    assert summary.orders_with_fill == 2
    assert summary.fully_filled_orders == 1
    assert summary.partially_filled_orders == 1
    assert summary.unfilled_orders == 1

    assert math.isclose(
        summary.order_fill_ratio,
        2 / 3,
    )

    assert math.isclose(
        summary.quantity_fill_ratio,
        1.4 / 3,
    )

def test_order_fill_summary_with_no_placed_orders():
    observations = SimulationObservations(
        steps=(),
        fills=(),
        placed_orders=(),
    )

    summary = summarize_order_fills(observations)

    assert summary.placed_orders == 0
    assert summary.orders_with_fill == 0
    assert summary.fully_filled_orders == 0
    assert summary.partially_filled_orders == 0
    assert summary.unfilled_orders == 0
    assert summary.order_fill_ratio is None
    assert summary.quantity_fill_ratio is None

def test_order_fill_summary_rejects_overfill():
    observations = SimulationObservations(
        steps=(),
        placed_orders=(
            SimulationOrderObservation(
                sequence=1,
                client_order_id="order-1",
                symbol="BTC/USDT",
                side="BID",
                price=100.0,
                original_quantity=1.0,
                created_at_ms=5000,
            ),
        ),
        fills=(
            SimulationFillObservation(
                sequence=1,
                fill_id="fill-1",
                client_order_id="order-1",
                symbol="BTC/USDT",
                side="BID",
                fill_price=100.0,
                fill_quantity=0.6,
                exchange_timestamp_ms=5100,
                processed_at_ms=5200,
            ),
            SimulationFillObservation(
                sequence=1,
                fill_id="fill-2",
                client_order_id="order-1",
                symbol="BTC/USDT",
                side="BID",
                fill_price=100.0,
                fill_quantity=0.5,
                exchange_timestamp_ms=5150,
                processed_at_ms=5200,
            ),
        ),
    )

    try:
        summarize_order_fills(observations)
    except ValueError as exc:
        assert "filled quantity exceeds original quantity" in str(exc)
    else:
        raise AssertionError("expected overfill to raise ValueError")


def test_inventory_samples_value_balances_at_each_changing_midpoint():
    steps = (
        make_step(1, 99.0, 101.0, 99.0, 101.0),
        replace(
            make_step(2, 99.0, 101.0, 99.0, 101.0),
            base_quantity=Decimal("1"),
            quote_quantity=Decimal("100"),
            average_cost=Decimal("100"),
        ),
        replace(
            make_step(3, 39.0, 41.0, 39.0, 41.0),
            base_quantity=Decimal("2"),
            quote_quantity=Decimal("0"),
            average_cost=Decimal("100"),
        ),
    )
    observations = SimulationObservations(steps=steps, fills=(), placed_orders=())
    samples = inventory_exposure_samples(observations)

    assert tuple(sample.base_quantity for sample in samples) == (
        Decimal("0"), Decimal("1"), Decimal("2")
    )
    assert tuple(sample.midpoint for sample in samples) == (
        Decimal("100"), Decimal("100"), Decimal("40")
    )
    assert tuple(sample.inventory_value_quote for sample in samples) == (
        Decimal("0"), Decimal("100"), Decimal("80")
    )
    assert tuple(sample.marked_equity_quote for sample in samples) == (
        Decimal("1000"), Decimal("200"), Decimal("80")
    )
    assert tuple(sample.inventory_fraction for sample in samples) == (
        Decimal("0"), Decimal("0.5"), Decimal("1")
    )
    assert tuple(sample.sequence for sample in samples) == (1, 2, 3)
    assert all(sample.symbol == "BTC/USDT" for sample in samples)
    assert observations.steps is steps


def test_inventory_summary_distributions_maxima_and_final_state():
    steps = (
        make_step(1, 99.0, 101.0, 99.0, 101.0),
        replace(
            make_step(2, 99.0, 101.0, 99.0, 101.0),
            base_quantity=Decimal("1"), quote_quantity=Decimal("100"),
            average_cost=Decimal("100"),
        ),
        replace(
            make_step(3, 39.0, 41.0, 39.0, 41.0),
            base_quantity=Decimal("2"), quote_quantity=Decimal("0"),
            average_cost=Decimal("100"),
        ),
    )
    observations = SimulationObservations(steps=steps, fills=(), placed_orders=())
    summary = summarize_inventory(observations)

    assert summary.samples == inventory_exposure_samples(observations)
    base = summary.base_inventory_distribution
    assert base.count == 3
    assert base.mean == 1.0
    assert (base.p05, base.p25, base.p50, base.p75, base.p95) == pytest.approx(
        (0.1, 0.5, 1.0, 1.5, 1.9)
    )
    fractions = summary.inventory_fraction_distribution
    assert fractions.count == 3
    assert fractions.mean == 0.5
    assert (
        fractions.p05, fractions.p25, fractions.p50, fractions.p75, fractions.p95
    ) == pytest.approx((0.05, 0.25, 0.5, 0.75, 0.95))
    assert summary.max_inventory_value_quote == Decimal("100")
    assert summary.max_inventory_fraction == Decimal("1")
    assert summary.mean_inventory_fraction == Decimal("0.5")
    assert summary.final_inventory_state is steps[-1]
    assert summary.final_inventory_state.base_quantity == Decimal("2")
    assert summary.final_inventory_state.quote_quantity == Decimal("0")


def test_inventory_equity_does_not_apply_accounting_fees_or_pnl_twice():
    step = replace(
        make_step(1, 9.1, 9.3, 9.1, 9.3),
        base_quantity=Decimal("1.25"),
        quote_quantity=Decimal("12.34"),
        average_cost=Decimal("9"),
        realized_pnl=Decimal("50"),
        fees_paid_quote=Decimal("5"),
    )
    observations = SimulationObservations(steps=(step,), fills=(), placed_orders=())
    sample = inventory_exposure_samples(observations)[0]
    assert sample.midpoint == Decimal("9.2")
    assert sample.inventory_value_quote == Decimal("11.5")
    assert sample.marked_equity_quote == Decimal("23.84")
    assert sample.inventory_fraction == Decimal("11.5") / Decimal("23.84")
    assert summarize_inventory(observations).final_inventory_state is step


def test_inventory_monetary_arithmetic_preserves_precision_and_clock_domains():
    step = replace(
        make_step(1, 0.1, 0.3, 0.1, 0.3),
        base_quantity=Decimal("123456789012345678901234567890.123456789"),
        quote_quantity=Decimal("0.000000000000000000000000000001"),
        average_cost=Decimal("0.2"),
        decision_processed_at_ms=1,
        feedback_processed_at_ms=2,
        ticker_timestamp_ms=10**30,
        target_exchange_ms=10**30 + 1,
    )
    observations = SimulationObservations(steps=(step,), fills=(), placed_orders=())
    with localcontext() as context:
        context.prec = 8
        original_flags = context.flags.copy()
        sample = inventory_exposure_samples(observations)[0]
        assert context.prec == 8
        assert context.flags == original_flags
    assert sample.midpoint == Decimal("0.2")
    assert sample.inventory_value_quote == Decimal("24691357802469135780246913578.0246913578")
    assert sample.marked_equity_quote == Decimal(
        "24691357802469135780246913578.024691357800000000000000000001"
    )

    # Decimal midpoint calculation avoids overflowing the sum of finite float quotes.
    large_step = replace(
        step, best_bid=1e308, best_ask=1e308,
        base_quantity=Decimal("1"), quote_quantity=Decimal("0"),
    )
    large_sample = inventory_exposure_samples(
        replace(observations, steps=(large_step,))
    )[0]
    assert large_sample.midpoint == Decimal("1e308")
    assert large_sample.marked_equity_quote == Decimal("1e308")


def test_inventory_zero_equity_is_undefined_in_fraction_aggregates():
    zero_equity = replace(
        make_step(1, 99.0, 101.0, 99.0, 101.0), quote_quantity=Decimal("0")
    )
    cash_only = make_step(2, 99.0, 101.0, 99.0, 101.0)
    observations = SimulationObservations(
        steps=(zero_equity, cash_only), fills=(), placed_orders=()
    )
    summary = summarize_inventory(observations)
    assert summary.samples[0].marked_equity_quote == Decimal("0")
    assert summary.samples[0].inventory_fraction is None
    assert summary.samples[1].inventory_fraction == Decimal("0")
    assert summary.base_inventory_distribution.count == 2
    assert summary.inventory_fraction_distribution.count == 1
    assert summary.mean_inventory_fraction == Decimal("0")
    assert summary.max_inventory_fraction == Decimal("0")

    only_undefined = summarize_inventory(replace(observations, steps=(zero_equity,)))
    assert only_undefined.inventory_fraction_distribution.count == 0
    assert only_undefined.inventory_fraction_distribution.mean is None
    assert only_undefined.mean_inventory_fraction is None
    assert only_undefined.max_inventory_fraction is None
    assert only_undefined.max_inventory_value_quote == Decimal("0")
    assert only_undefined.final_inventory_state is zero_equity


def test_inventory_summary_empty_and_returned_structures_are_immutable():
    observations = SimulationObservations(steps=(), fills=(), placed_orders=())
    empty = summarize_inventory(observations)
    assert empty.samples == ()
    assert empty.base_inventory_distribution.count == 0
    assert empty.base_inventory_distribution.p50 is None
    assert empty.inventory_fraction_distribution.count == 0
    assert empty.max_inventory_value_quote is None
    assert empty.max_inventory_fraction is None
    assert empty.mean_inventory_fraction is None
    assert empty.final_inventory_state is None
    with pytest.raises(FrozenInstanceError):
        empty.max_inventory_value_quote = Decimal("1")

    step = make_step(1, 99.0, 101.0, 99.0, 101.0)
    summary = summarize_inventory(replace(observations, steps=(step,)))
    with pytest.raises(FrozenInstanceError):
        summary.samples[0].base_quantity = Decimal("1")
    with pytest.raises(FrozenInstanceError):
        summary.final_inventory_state.quote_quantity = Decimal("1")


def test_inventory_rejects_invalid_quotes_balances_and_step_order():
    step = make_step(1, 99.0, 101.0, 99.0, 101.0)
    observations = SimulationObservations(steps=(step,), fills=(), placed_orders=())
    for bid, ask in (
        (0.0, 0.0), (-1.0, 1.0), (float("nan"), 101.0),
        (99.0, float("inf")), (101.0, 99.0), (True, 101.0),
        (None, 101.0), ("99", 101.0),
    ):
        invalid = replace(step, best_bid=bid, best_ask=ask)
        with pytest.raises(ValueError, match="inventory midpoint"):
            summarize_inventory(replace(observations, steps=(invalid,)))
    for name in ("base_quantity", "quote_quantity"):
        for invalid_value in (Decimal("-1"), Decimal("NaN"), Decimal("Infinity"), 0.0):
            invalid = replace(step, **{name: invalid_value})
            with pytest.raises(ValueError, match=name):
                summarize_inventory(replace(observations, steps=(invalid,)))
    for steps in ((replace(step, sequence=0),), (step, step)):
        with pytest.raises(ValueError, match="sequences must be positive and increasing"):
            summarize_inventory(replace(observations, steps=steps))
    with pytest.raises(ValueError, match="SimulationStepObservation"):
        summarize_inventory(replace(observations, steps=(None,)))


def test_inventory_rejects_aggregating_different_symbols():
    first_step = make_step(1, 99.0, 101.0, 99.0, 101.0)
    second_step = replace(
        make_step(2, 99.0, 101.0, 99.0, 101.0), symbol="ETH/USDT"
    )
    observations = SimulationObservations(
        steps=(first_step, second_step), fills=(), placed_orders=()
    )
    with pytest.raises(ValueError, match="inventory analytics require a single symbol"):
        summarize_inventory(observations)


def test_inventory_distribution_rejects_unrepresentable_float_samples():
    step = make_step(1, 99.0, 101.0, 99.0, 101.0)
    for quantity in (Decimal("1e400"), Decimal("1e-400")):
        invalid_for_float_summary = replace(
            step, base_quantity=quantity, average_cost=Decimal("100")
        )
        observations = SimulationObservations(
            steps=(invalid_for_float_summary,), fills=(), placed_orders=()
        )
        # Exact Decimal samples remain available even outside float distribution range.
        assert inventory_exposure_samples(observations)[0].base_quantity == quantity
        with pytest.raises(ValueError, match="represented by finite floats"):
            summarize_inventory(observations)


def test_order_fill_summary_rejects_orphan_fills_and_duplicate_places():
    order = SimulationOrderObservation(
        sequence=1, client_order_id="order-1", symbol="BTC/USDT", side="BID",
        price=100.0, original_quantity=1.0, created_at_ms=5000,
    )
    fill = SimulationFillObservation(
        sequence=1, fill_id="fill-1", client_order_id="order-1", symbol="BTC/USDT",
        side="BID", fill_price=100.0, fill_quantity=0.1,
        exchange_timestamp_ms=1050, processed_at_ms=5100,
    )
    for placed_orders, fills, expected_message in (
        ((), (fill,), "not present in placed_orders"),
        ((order,), (replace(fill, client_order_id="unknown-order"),), "not present in placed_orders"),
        ((order, order), (), "duplicate placed client_order_id"),
    ):
        observations = SimulationObservations(
            steps=(), placed_orders=placed_orders, fills=fills
        )
        with pytest.raises(ValueError, match=expected_message):
            summarize_order_fills(observations)


def test_order_fill_summary_rejects_invalid_quantities_and_fill_identity():
    order = SimulationOrderObservation(
        sequence=1, client_order_id="order-1", symbol="BTC/USDT", side="BID",
        price=100.0, original_quantity=1.0, created_at_ms=5000,
    )
    fill = SimulationFillObservation(
        sequence=1, fill_id="fill-1", client_order_id="order-1", symbol="BTC/USDT",
        side="BID", fill_price=100.0, fill_quantity=0.1,
        exchange_timestamp_ms=1050, processed_at_ms=5100,
    )
    observations = SimulationObservations(steps=(), placed_orders=(order,), fills=(fill,))
    for quantity in (0.0, -0.1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError, match="original_quantity must be finite and positive"):
            summarize_order_fills(
                replace(observations, placed_orders=(replace(order, original_quantity=quantity),))
            )
        with pytest.raises(ValueError, match="fill_quantity must be finite and positive"):
            summarize_order_fills(
                replace(observations, fills=(replace(fill, fill_quantity=quantity),))
            )
    for invalid_fill in (replace(fill, symbol="ETH/USDT"), replace(fill, side="ASK")):
        with pytest.raises(ValueError, match="symbol and side must match"):
            summarize_order_fills(replace(observations, fills=(invalid_fill,)))
    with pytest.raises(ValueError, match="duplicate applied fill_id"):
        summarize_order_fills(replace(observations, fills=(fill, fill)))


def test_order_fill_summary_uses_exact_decimal_sums_and_detects_tiny_overfill():
    order = SimulationOrderObservation(
        sequence=1, client_order_id="order-1", symbol="BTC/USDT", side="BID",
        price=100.0, original_quantity=0.3, created_at_ms=5000,
    )
    fill = SimulationFillObservation(
        sequence=1, fill_id="fill-1", client_order_id="order-1", symbol="BTC/USDT",
        side="BID", fill_price=100.0, fill_quantity=0.1,
        exchange_timestamp_ms=1050, processed_at_ms=5100,
    )
    observations = SimulationObservations(
        steps=(), placed_orders=(order,),
        fills=(fill, replace(fill, fill_id="fill-2", fill_quantity=0.2)),
    )
    summary = summarize_order_fills(observations)
    assert summary.fully_filled_orders == 1
    assert summary.partially_filled_orders == 0
    assert summary.quantity_fill_ratio == 1.0

    tiny_extra_fill = replace(fill, fill_id="tiny-overfill", fill_quantity=1e-300)
    with pytest.raises(ValueError, match="filled quantity exceeds original quantity"):
        summarize_order_fills(
            replace(observations, fills=observations.fills + (tiny_extra_fill,))
        )


def test_markout_and_post_fill_coverage_are_full_for_both_sides():
    steps = tuple(
        replace(
            make_step(sequence, 99.95, 100.05, 99.95, 100.05),
            ticker_timestamp_ms=ticker_ms,
            target_exchange_ms=target_ms,
        )
        for sequence, (ticker_ms, target_ms) in enumerate(
            ((1000, 1150), (1150, 1550), (1550, 1550)), start=1
        )
    )
    bid_fill = SimulationFillObservation(
        sequence=1, fill_id="bid-fill", client_order_id="bid-order", symbol="BTC/USDT",
        side="BID", fill_price=100.0, fill_quantity=0.4,
        exchange_timestamp_ms=1050, processed_at_ms=5101,
    )
    ask_fill = replace(bid_fill, fill_id="ask-fill", client_order_id="ask-order", side="ASK")
    observations = SimulationObservations(steps=steps, fills=(bid_fill, ask_fill), placed_orders=())
    profiles = (
        markout_coverage_profile(observations, horizons_ms=(100, 500), max_lag_ms=50),
        post_fill_move_coverage_profile(
            observations, horizons_ms=(100, 500), max_lag_ms=50, max_entry_age_ms=100
        ),
    )
    for profile in profiles:
        assert set(profile) == {"BID", "ASK"}
        for side in ("BID", "ASK"):
            for horizon_ms in (100, 500):
                assert profile[side][horizon_ms] == HorizonCoverageSummary(1, 1, 1.0)


def test_coverage_varies_by_horizon_side_and_available_post_fill_entry_mid():
    steps = tuple(
        replace(
            make_step(sequence, 99.95, 100.05, 99.95, 100.05),
            ticker_timestamp_ms=ticker_ms,
            target_exchange_ms=target_ms,
        )
        for sequence, (ticker_ms, target_ms) in enumerate(
            ((1000, 1150), (1150, 1550), (1550, 2250), (2250, 2250)), start=1
        )
    )
    first_bid = SimulationFillObservation(
        sequence=1, fill_id="bid-1", client_order_id="bid-order", symbol="BTC/USDT",
        side="BID", fill_price=100.0, fill_quantity=0.4,
        exchange_timestamp_ms=1050, processed_at_ms=5101,
    )
    late_bid = replace(
        first_bid, sequence=3, fill_id="bid-2",
        exchange_timestamp_ms=2100, processed_at_ms=5103,
    )
    ask_fill = replace(
        first_bid, sequence=2, fill_id="ask-1", client_order_id="ask-order", side="ASK",
        exchange_timestamp_ms=1450, processed_at_ms=5102,
    )
    observations = SimulationObservations(
        steps=steps, fills=(first_bid, ask_fill, late_bid), placed_orders=()
    )
    markouts = markout_coverage_profile(
        observations, horizons_ms=(100, 500, 1000), max_lag_ms=50
    )
    post_fill = post_fill_move_coverage_profile(
        observations, horizons_ms=(100, 500, 1000), max_lag_ms=50, max_entry_age_ms=400
    )
    assert markouts["BID"][100] == HorizonCoverageSummary(2, 2, 1.0)
    assert post_fill["BID"][100] == HorizonCoverageSummary(2, 1, 0.5)
    for profile in (markouts, post_fill):
        assert profile["BID"][500] == HorizonCoverageSummary(2, 1, 0.5)
        assert profile["BID"][1000] == HorizonCoverageSummary(2, 0, 0.0)
        assert profile["ASK"][100] == HorizonCoverageSummary(1, 1, 1.0)
        assert profile["ASK"][500] == HorizonCoverageSummary(1, 0, 0.0)
        assert profile["ASK"][1000] == HorizonCoverageSummary(1, 0, 0.0)


def test_zero_eligible_fill_coverage_is_none_and_summary_is_immutable():
    observations = SimulationObservations(steps=(), fills=(), placed_orders=())
    for build_profile in (markout_coverage_profile, post_fill_move_coverage_profile):
        profile = build_profile(observations, horizons_ms=(100, 500))
        for side in ("BID", "ASK"):
            for horizon_ms in (100, 500):
                summary = profile[side][horizon_ms]
                assert summary == HorizonCoverageSummary(0, 0, None)
                with pytest.raises(FrozenInstanceError):
                    summary.sampled_fills = 1


def test_horizon_coverage_reuses_existing_samples_without_midpoint_matching():
    steps = (
        replace(
            make_step(1, 99.95, 100.05, 99.95, 100.05),
            ticker_timestamp_ms=1000, target_exchange_ms=1150,
        ),
        replace(
            make_step(2, 99.95, 100.05, 99.95, 100.05),
            ticker_timestamp_ms=1150, target_exchange_ms=1150,
        ),
    )
    bid_fill = SimulationFillObservation(
        sequence=1, fill_id="bid-fill", client_order_id="bid-order", symbol="BTC/USDT",
        side="BID", fill_price=100.0, fill_quantity=0.4,
        exchange_timestamp_ms=1050, processed_at_ms=5101,
    )
    observations = SimulationObservations(steps=steps, fills=(bid_fill,), placed_orders=())
    existing_samples = (
        markout_samples_by_horizon(observations, horizons_ms=(100,), max_lag_ms=0),
        post_fill_move_samples_by_horizon(
            observations, horizons_ms=(100,), max_lag_ms=0, max_entry_age_ms=100
        ),
    )
    with patch(
        "research.research_files.simulation_metrics.markout_samples_by_horizon",
        side_effect=AssertionError("matching must not be recomputed"),
    ):
        with patch(
            "research.research_files.simulation_metrics.post_fill_move_samples_by_horizon",
            side_effect=AssertionError("matching must not be recomputed"),
        ):
            for samples in existing_samples:
                coverage = summarize_horizon_coverage(observations, samples)
                assert coverage["BID"][100] == HorizonCoverageSummary(1, 1, 1.0)
                assert coverage["ASK"][100] == HorizonCoverageSummary(0, 0, None)
    with pytest.raises(ValueError, match="sampled fills cannot exceed eligible fills"):
        summarize_horizon_coverage(observations, {"BID": {100: (0.0, 0.0)}})
