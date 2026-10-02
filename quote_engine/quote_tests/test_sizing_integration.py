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

def test_adaptive_data_gates_preserve_precedence_and_geometry():
    from dataclasses import replace
    from quote_engine.quote_files.volatility import VolatilityConfig

    for volatility, bid_depth, ask_depth, reason in (
        (None, None, None, "volatility_unavailable"),
        (-1.0, None, None, "invalid_volatility_data"),
        (0.0, -1.0, None, "depth_unavailable"),
        (0.0, -1.0, 100.0, "invalid_depth_data"),
    ):
        state = replace(make_market_state(bid_depth, ask_depth), volatility_bps=volatility)
        result = generate_quotes(
            state, make_quote_config(), make_constraints(),
            volatility_config=VolatilityConfig(0.4, 1.5),
            sizing_config=SizingConfig(0.01),
        )
        assert result.should_quote is False
        assert result.reason == reason
        assert result.reference_price == 100.0
        assert result.spread_bps == 200.0
        assert result.bids == result.asks == ()


def test_contract_and_baseline_gates_precede_inventory_and_adaptive_data():
    from dataclasses import replace
    import pytest
    from quote_engine.quote_files.inventory import InventoryState, InventoryConfig
    from quote_engine.quote_files.volatility import VolatilityConfig

    state = replace(make_market_state(None, None), best_bid=None)
    empty = InventoryState(state.symbol, 0, 0)
    policy = InventoryConfig(0.5, 0.2, 0.2, 0.8)
    with pytest.raises(ValueError, match="provided together"):
        generate_quotes(state, make_quote_config(), make_constraints(), inventory=empty, available_inventory=empty)
    result = generate_quotes(
        state, make_quote_config(), make_constraints(), empty, empty, policy,
        VolatilityConfig(0.4, 1.5), SizingConfig(0.01),
    )
    assert result.reason == "invalid_market_data"
    assert result.reference_price is None and result.spread_bps is None
    result = generate_quotes(
        replace(state, best_bid=99.0), make_quote_config(), make_constraints(), empty, empty, policy,
        VolatilityConfig(0.4, 1.5), SizingConfig(0.01),
    )
    assert result.reason == "no_inventory"
    assert result.reference_price is None and result.spread_bps is None


def test_combined_layers_apply_volatility_inventory_then_depth():
    from dataclasses import replace
    from unittest.mock import patch
    from quote_engine.quote_files import quote_engine as engine
    from quote_engine.quote_files.inventory import InventoryState, InventoryConfig
    from quote_engine.quote_files.volatility import VolatilityConfig

    state = replace(make_market_state(100.0, 2000.0), volatility_bps=100.0)
    config = make_quote_config()
    inventory = InventoryState(state.symbol, 1.5, 100.0)
    inventory_policy = InventoryConfig(0.5, 0.2, 0.2, 0.8)
    volatility_policy = VolatilityConfig(0.4, 1.5)
    widened = engine.apply_volatility_adjustment(config, 100.0, 200.0, volatility_policy)
    skewed = engine.apply_inventory_adjustment(widened, inventory, inventory, inventory_policy, 100.0)
    expected = replace(skewed, bid_target_notional=1.0)
    with patch.object(engine, "apply_inventory_adjustment", wraps=engine.apply_inventory_adjustment) as adjust, patch.object(
        engine, "cap_target_notionals_by_depth", wraps=engine.cap_target_notionals_by_depth
    ) as depth:
        result = generate_quotes(
            state, config, make_constraints(), inventory, inventory, inventory_policy,
            volatility_policy, SizingConfig(0.01),
        )
    assert adjust.call_args.args[0] == widened
    assert depth.call_args.args[2:4] == (skewed.bid_target_notional, skewed.ask_target_notional)
    assert result == generate_quotes(state, expected, make_constraints())
    assert sum(level.notional for level in result.bids) == 1.0
    assert sum(level.notional for level in result.asks) == 10.0
