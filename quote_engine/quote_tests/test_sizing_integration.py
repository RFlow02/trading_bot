import math

from market_data.market_files.market_state import MarketState

from quote_engine.quote_files.quote_engine import (
    QuoteConfig,
    InstrumentConstraints,
    generate_quotes,
)

from quote_engine.quote_files.sizing import SizingConfig


def make_market_state(
    bid_depth=500.0,
    ask_depth=2000.0,
):
    return MarketState(
        symbol="TEST/USDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.0,
        best_ask=101.0,
        bid_quantity=1.0,
        ask_quantity=1.0,
        bid_depth=bid_depth,
        ask_depth=ask_depth,
        buy_volume_5s=1.0,
        sell_volume_5s=1.0,
    )


def make_quote_config():
    return QuoteConfig(
        num_levels=1,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=1.0,
        ask_step=1.0,
        bid_target_notional=10.0,
        ask_target_notional=10.0,
        bid_size_decay=1.0,
        ask_size_decay=1.0,
        min_spread_bps=0.0,
    )


def make_constraints():
    return InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )


def test_generate_quotes_applies_depth_sizing():
    result = generate_quotes(
        market_state=make_market_state(
            bid_depth=500.0,
            ask_depth=2000.0,
        ),
        config=make_quote_config(),
        constraints=make_constraints(),
        sizing_config=SizingConfig(
            max_depth_participation_ratio=0.01,
        ),
    )

    assert result.should_quote is True
    assert result.reason == "quote_generated"

    assert sum(level.notional for level in result.bids) == 5.0
    assert sum(level.notional for level in result.asks) == 10.0


def test_generate_quotes_rejects_missing_depth():
    result = generate_quotes(
        market_state=make_market_state(
            bid_depth=None,
            ask_depth=2000.0,
        ),
        config=make_quote_config(),
        constraints=make_constraints(),
        sizing_config=SizingConfig(
            max_depth_participation_ratio=0.01,
        ),
    )

    assert result.should_quote is False
    assert result.reason == "depth_unavailable"
    assert result.bids == ()
    assert result.asks == ()


def test_generate_quotes_rejects_invalid_depth():
    result = generate_quotes(
        market_state=make_market_state(
            bid_depth=math.nan,
            ask_depth=2000.0,
        ),
        config=make_quote_config(),
        constraints=make_constraints(),
        sizing_config=SizingConfig(
            max_depth_participation_ratio=0.01,
        ),
    )

    assert result.should_quote is False
    assert result.reason == "invalid_depth_data"
    assert result.bids == ()
    assert result.asks == ()