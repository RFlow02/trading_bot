from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteLevel,
    QuoteDecision,
)

from oms.oms_files.order_normalizer import (
    ExecutionConstraints,
    DesiredOrder,
    quantize_amount_down,
    normalize_quote_level,
    DesiredOrderSet,
    normalize_quote_decision,
)


def test_quantize_amount_down_floors_to_step():
    result = quantize_amount_down(
        quantity=0.327,
        amount_step=0.01,
    )

    assert result == 0.32


def test_normalize_quote_level_builds_desired_order():
    level = QuoteLevel(
        side="BID",
        level=1,
        price=31.0,
        notional=10.0,
        distance_bps=5.0,
    )

    constraints = ExecutionConstraints(
        quote_constraints=InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=5.0,
        ),
        amount_step=0.01,
        minimum_amount=0.01,
    )

    order = normalize_quote_level(
        symbol="BTC/USDT",
        level=level,
        constraints=constraints,
    )

    assert order == DesiredOrder(
        symbol="BTC/USDT",
        side="BID",
        price=31.0,
        quantity=0.32,
    )


def test_normalize_quote_level_rejects_below_minimum_amount():
    level = QuoteLevel(
        side="ASK",
        level=1,
        price=100.0,
        notional=1.0,
        distance_bps=5.0,
    )

    constraints = ExecutionConstraints(
        quote_constraints=InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=0.0,
        ),
        amount_step=0.001,
        minimum_amount=0.02,
    )

    order = normalize_quote_level(
        symbol="BTC/USDT",
        level=level,
        constraints=constraints,
    )

    assert order is None


def test_normalize_quote_level_rejects_if_floor_breaks_minimum_notional():
    level = QuoteLevel(
        side="BID",
        level=1,
        price=31.0,
        notional=10.0,
        distance_bps=5.0,
    )

    constraints = ExecutionConstraints(
        quote_constraints=InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=10.0,
        ),
        amount_step=0.01,
        minimum_amount=0.01,
    )

    order = normalize_quote_level(
        symbol="BTC/USDT",
        level=level,
        constraints=constraints,
    )

    assert order is None



def test_normalize_quote_decision_builds_desired_order_set():
    bid = QuoteLevel(
        side="BID",
        level=1,
        price=100.0,
        notional=20.0,
        distance_bps=5.0,
    )

    ask = QuoteLevel(
        side="ASK",
        level=1,
        price=102.0,
        notional=20.0,
        distance_bps=5.0,
    )

    decision = QuoteDecision(
        should_quote=True,
        symbol="BTC/USDT",
        reference_price=101.0,
        spread_bps=198.0,
        bids=(bid,),
        asks=(ask,),
        reason="quote_generated",
    )

    constraints = ExecutionConstraints(
        quote_constraints=InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=5.0,
        ),
        amount_step=0.01,
        minimum_amount=0.01,
    )

    result = normalize_quote_decision(
        decision,
        constraints,
    )

    assert result.symbol == "BTC/USDT"
    assert len(result.orders) == 2
    assert result.orders[0].side == "BID"
    assert result.orders[1].side == "ASK"


def test_normalize_no_quote_produces_empty_desired_order_set():
    decision = QuoteDecision(
        should_quote=False,
        symbol="BTC/USDT",
        reference_price=None,
        spread_bps=None,
        bids=(),
        asks=(),
        reason="invalid_market_data",
    )

    constraints = ExecutionConstraints(
        quote_constraints=InstrumentConstraints(
            tick_size=0.01,
            minimum_order_notional=5.0,
        ),
        amount_step=0.01,
        minimum_amount=0.01,
    )

    result = normalize_quote_decision(
        decision,
        constraints,
    )

    assert result == DesiredOrderSet(
        symbol="BTC/USDT",
        orders=(),
    )