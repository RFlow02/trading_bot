import pytest

from market_data.market_files.market_state import MarketState
from quote_engine.quote_files.quote_engine import (
    InstrumentConstraints,
    QuoteConfig,
    QuoteDecision,
    QuoteLevel,
    filter_minimum_notional,
    generate_quotes,
    normalize_side_quotes,
    quantize_price,
)

from quote_engine.quote_files.inventory import InventoryConfig, InventoryState


def make_market_state(
    symbol: str = "TEST/USDT",
    best_bid: float | None = 99.95,
    best_ask: float | None = 100.05,
) -> MarketState:
    return MarketState(
        symbol=symbol,
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=best_bid,
        best_ask=best_ask,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )


def make_constraints(
    tick_size: float = 0.01, minimum_order_notional: float = 0.0
) -> InstrumentConstraints:
    return InstrumentConstraints(tick_size, minimum_order_notional)


def test_generate_quotes_valid_market():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is True
    assert decision.symbol == "TEST/USDT"
    assert decision.reference_price == pytest.approx(100.0)
    assert decision.spread_bps == pytest.approx(10.0)
    assert len(decision.bids) == 3
    assert len(decision.asks) == 3
    assert decision.reason == "quote_generated"


def test_generate_quotes_invalid_market_data():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state(best_bid=None)
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "invalid_market_data"


def test_generate_quotes_invalid_top_of_book():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state(best_bid=100.0, best_ask=100.0)
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "invalid_top_of_book"


def test_generate_quotes_spread_below_minimum():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state(best_bid=99.995, best_ask=100.005)
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "spread_below_minimum"


def test_generate_quotes_no_active_side():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 0.0, 0.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "no_active_side"


def test_generate_quotes_ask_only():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 0.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is True
    assert decision.bids == ()
    assert len(decision.asks) == 3
    assert decision.reason == "quote_generated"


def test_generate_quotes_ladder_math():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    decision = generate_quotes(market_state, config, make_constraints(tick_size=0.0001))

    assert decision.bids[0].price == pytest.approx(99.95)
    assert decision.bids[1].price == pytest.approx(99.925)
    assert decision.bids[2].price == pytest.approx(99.90)

    assert decision.asks[0].price == pytest.approx(100.05)
    assert decision.asks[1].price == pytest.approx(100.075)
    assert decision.asks[2].price == pytest.approx(100.10)

    assert decision.bids[0].distance_bps == pytest.approx(5.0)
    assert decision.bids[1].distance_bps == pytest.approx(7.5)
    assert decision.bids[2].distance_bps == pytest.approx(10.0)

    assert decision.asks[0].distance_bps == pytest.approx(5.0)
    assert decision.asks[1].distance_bps == pytest.approx(7.5)
    assert decision.asks[2].distance_bps == pytest.approx(10.0)

    assert sum(level.notional for level in decision.bids) == pytest.approx(15.0)
    assert sum(level.notional for level in decision.asks) == pytest.approx(15.0)


def test_generate_quotes_invalid_quote_geometry():
    config = QuoteConfig(1, 3.0, 1.0, 0.5, 0.5, 10.0, 10.0, 0.7, 0.7, 2.0)

    market_state = make_market_state(best_bid=50.0, best_ask=150.0)
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is False
    assert decision.reference_price == pytest.approx(100.0)
    assert decision.spread_bps == pytest.approx(10000.0)
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "invalid_quote_geometry"


def test_generate_quotes_bid_only():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 0.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    decision = generate_quotes(market_state, config, make_constraints())

    assert decision.should_quote is True
    assert len(decision.bids) == 3
    assert decision.asks == ()
    assert decision.reason == "quote_generated"


def test_quote_decision_rejects_empty_quote():
    with pytest.raises(ValueError):
        QuoteDecision(True, "TEST/USDT", 100.0, 10.0, (), (), "quote_generated")


def test_quote_decision_rejects_wrong_bid_order():
    bid1 = QuoteLevel("BID", 1, 99.90, 10.0, 10.0)
    bid2 = QuoteLevel("BID", 2, 99.95, 5.0, 5.0)

    with pytest.raises(ValueError):
        QuoteDecision(
            True, "TEST/USDT", 100.0, 10.0, (bid1, bid2), (), "quote_generated"
        )


def test_quote_decision_rejects_wrong_side():
    bid = QuoteLevel("BID", 1, 99.95, 10.0, 5.0)

    with pytest.raises(ValueError):
        QuoteDecision(True, "TEST/USDT", 100.0, 10.0, (), (bid,), "quote_generated")


def test_instrument_constraints_valid():
    constraints = InstrumentConstraints(0.00001, 5.0)

    assert constraints.tick_size == pytest.approx(0.00001)
    assert constraints.minimum_order_notional == pytest.approx(5.0)


def test_instrument_constraints_rejects_invalid_tick_size():
    with pytest.raises(ValueError):
        InstrumentConstraints(0.0, 5.0)


def test_quantize_price_bid():
    price = quantize_price(100.037, 0.01, "BID")

    assert price == pytest.approx(100.03)


def test_quantize_price_ask():
    price = quantize_price(100.037, 0.01, "ASK")

    assert price == pytest.approx(100.04)


def test_quantize_price_already_on_tick():
    bid = quantize_price(100.05, 0.01, "BID")
    ask = quantize_price(100.05, 0.01, "ASK")

    assert bid == pytest.approx(100.05)
    assert ask == pytest.approx(100.05)


def test_normalize_side_quotes_merges_duplicate_bid_prices():
    levels = (
        QuoteLevel("BID", 1, 99.937, 6.0, 6.3),
        QuoteLevel("BID", 2, 99.934, 4.0, 6.6),
        QuoteLevel("BID", 3, 99.912, 3.0, 8.8),
    )

    normalized = normalize_side_quotes(levels, 100.0, 0.01)

    assert len(normalized) == 2

    assert normalized[0].level == 1
    assert normalized[0].price == pytest.approx(99.93)
    assert normalized[0].notional == pytest.approx(10.0)

    assert normalized[1].level == 2
    assert normalized[1].price == pytest.approx(99.91)
    assert normalized[1].notional == pytest.approx(3.0)

    assert sum(level.notional for level in normalized) == pytest.approx(13.0)


def test_normalize_side_quotes_merges_duplicate_ask_prices():
    levels = (
        QuoteLevel("ASK", 1, 100.063, 6.0, 6.3),
        QuoteLevel("ASK", 2, 100.066, 4.0, 6.6),
        QuoteLevel("ASK", 3, 100.088, 3.0, 8.8),
    )

    normalized = normalize_side_quotes(levels, 100.0, 0.01)

    assert len(normalized) == 2

    assert normalized[0].level == 1
    assert normalized[0].price == pytest.approx(100.07)
    assert normalized[0].notional == pytest.approx(10.0)

    assert normalized[1].level == 2
    assert normalized[1].price == pytest.approx(100.09)
    assert normalized[1].notional == pytest.approx(3.0)

    assert sum(level.notional for level in normalized) == pytest.approx(13.0)


def test_generate_quotes_applies_tick_size():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state(best_bid=99.947, best_ask=100.053)
    constraints = make_constraints(tick_size=0.01)

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is True

    for level in decision.bids:
        assert level.price == pytest.approx(round(level.price / 0.01) * 0.01)

    for level in decision.asks:
        assert level.price == pytest.approx(round(level.price / 0.01) * 0.01)


def test_filter_minimum_notional_removes_small_levels():
    levels = (
        QuoteLevel("BID", 1, 99.95, 6.85, 5.0),
        QuoteLevel("BID", 2, 99.92, 4.79, 8.0),
        QuoteLevel("BID", 3, 99.90, 3.36, 10.0),
    )

    filtered = filter_minimum_notional(levels, 5.0)

    assert len(filtered) == 1
    assert filtered[0].level == 1
    assert filtered[0].price == pytest.approx(99.95)
    assert filtered[0].notional == pytest.approx(6.85)


def test_filter_minimum_notional_renumbers_levels():
    levels = (
        QuoteLevel("ASK", 1, 100.05, 4.0, 5.0),
        QuoteLevel("ASK", 2, 100.08, 6.0, 8.0),
        QuoteLevel("ASK", 3, 100.10, 7.0, 10.0),
    )

    filtered = filter_minimum_notional(levels, 5.0)

    assert len(filtered) == 2
    assert filtered[0].level == 1
    assert filtered[1].level == 2
    assert filtered[0].price == pytest.approx(100.08)
    assert filtered[1].price == pytest.approx(100.10)


def test_generate_quotes_filters_levels_below_minimum_notional():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    constraints = make_constraints(tick_size=0.01, minimum_order_notional=5.0)

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is True
    assert len(decision.bids) == 1
    assert len(decision.asks) == 1

    assert decision.bids[0].notional >= 5.0
    assert decision.asks[0].notional >= 5.0


def test_generate_quotes_no_quote_when_all_levels_below_minimum_notional():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    constraints = make_constraints(tick_size=0.01, minimum_order_notional=20.0)

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "below_minimum_notional"


def test_generate_quotes_minimum_notional_can_create_one_sided_quote():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 5.0, 20.0, 0.7, 0.7, 2.0)

    market_state = make_market_state()
    constraints = make_constraints(tick_size=0.01, minimum_order_notional=6.0)

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is True
    assert decision.bids == ()
    assert len(decision.asks) > 0
    assert decision.reason == "quote_generated"


def test_generate_quotes_k1_level1_matches_best_quotes():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 0.0)

    market_state = make_market_state(best_bid=4222.19, best_ask=4222.23)
    constraints = make_constraints(tick_size=0.01)

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is True
    assert decision.bids[0].price == pytest.approx(4222.19)
    assert decision.asks[0].price == pytest.approx(4222.23)


def test_quote_decision_rejects_crossed_quotes():
    bid = QuoteLevel("BID", 1, 100.05, 10.0, 5.0)
    ask = QuoteLevel("ASK", 1, 100.04, 10.0, 4.0)

    with pytest.raises(ValueError):
        QuoteDecision(
            True,
            "TEST/USDT",
            100.0,
            10.0,
            (bid,),
            (ask,),
            "quote_generated",
        )


def test_quote_decision_rejects_locked_quotes():
    bid = QuoteLevel("BID", 1, 100.05, 10.0, 5.0)
    ask = QuoteLevel("ASK", 1, 100.05, 10.0, 5.0)

    with pytest.raises(ValueError):
        QuoteDecision(
            True,
            "TEST/USDT",
            100.0,
            10.0,
            (bid,),
            (ask,),
            "quote_generated",
        )


def test_generate_quotes_no_quote_when_bid_quantizes_to_zero():
    config = QuoteConfig(1, 2.0, 1.0, 0.5, 0.5, 10.0, 10.0, 0.7, 0.7, 0.0)

    market_state = make_market_state(best_bid=0.01, best_ask=0.02)
    constraints = make_constraints(tick_size=0.01)

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "invalid_quote_geometry"


def test_quote_decision_rejects_negative_spread():
    bid = QuoteLevel("BID", 1, 99.95, 10.0, 5.0)
    ask = QuoteLevel("ASK", 1, 100.05, 10.0, 5.0)

    with pytest.raises(ValueError):
        QuoteDecision(True, "TEST/USDT", 100.0, -1.0, (bid,), (ask,), "quote_generated")


def test_no_quote_rejects_invalid_spread():
    for spread in (-1.0, float("nan"), float("inf"), -float("inf")):
        with pytest.raises(
            ValueError, match="spread_bps must be finite and nonnegative"
        ):
            QuoteDecision(
                False, "TEST/USDT", 100.0, spread, (), (), "invalid_market_data"
            )


def test_quote_decision_rejects_invalid_reference_price():
    bid = QuoteLevel("BID", 1, 99.95, 10.0, 5.0)
    for should_quote in (False, True):
        for reference in (0.0, -1.0, float("nan"), float("inf"), -float("inf")):
            with pytest.raises(
                ValueError, match="reference_price must be finite and positive"
            ):
                QuoteDecision(
                    should_quote,
                    "TEST/USDT",
                    reference,
                    10.0,
                    (bid,) if should_quote else (),
                    (),
                    "test",
                )


def test_no_quote_accepts_unavailable_or_zero_spread():
    for reference in (None, 100.0):
        for spread in (None, 0.0, 10.0):
            decision = QuoteDecision(
                False, "TEST/USDT", reference, spread, (), (), "test"
            )
            assert decision.reference_price == reference
            assert decision.spread_bps == spread


def test_quote_decision_requires_available_reference_and_positive_spread():
    bid = QuoteLevel("BID", 1, 99.95, 10.0, 5.0)
    for reference, spread in (
        (None, 10.0),
        (100.0, None),
        (100.0, 0.0),
        (100.0, float("nan")),
        (100.0, float("inf")),
    ):
        with pytest.raises(ValueError):
            QuoteDecision(True, "TEST/USDT", reference, spread, (bid,), (), "test")


def test_quote_level_rejects_invalid_fields():
    valid = dict(side="BID", level=1, price=99.95, notional=10.0, distance_bps=5.0)
    invalid_fields = {
        "side": ("BUY", "SELL", ""),
        "level": (0, -1, 0.5, float("nan"), float("inf")),
        "price": (0.0, -1.0, float("nan"), float("inf")),
        "notional": (0.0, -1.0, float("nan"), float("inf")),
        "distance_bps": (0.0, -1.0, float("nan"), float("inf")),
    }
    for field, values in invalid_fields.items():
        for value in values:
            with pytest.raises(ValueError, match=field):
                QuoteLevel(**(valid | {field: value}))


def test_quote_decision_rejects_missing_metadata_and_no_quote_with_levels():
    bid = QuoteLevel("BID", 1, 99.95, 10.0, 5.0)
    with pytest.raises(ValueError, match="symbol"):
        QuoteDecision(False, "", None, None, (), (), "test")
    with pytest.raises(ValueError, match="reason"):
        QuoteDecision(False, "TEST/USDT", None, None, (), (), "")
    with pytest.raises(ValueError, match="NO_QUOTE"):
        QuoteDecision(False, "TEST/USDT", 100.0, 10.0, (bid,), (), "test")


def test_quote_decision_rejects_non_increasing_asks_and_equal_bids():
    bid = QuoteLevel("BID", 1, 99.95, 10.0, 5.0)
    ask = QuoteLevel("ASK", 1, 100.05, 10.0, 5.0)
    farther_ask = QuoteLevel("ASK", 2, 100.10, 10.0, 10.0)
    for bids, asks in (((bid, bid), ()), ((), (ask, ask)), ((), (farther_ask, ask))):
        with pytest.raises(ValueError, match="strictly"):
            QuoteDecision(True, "TEST/USDT", 100.0, 10.0, bids, asks, "test")
    with pytest.raises(ValueError, match="bids must contain only BID"):
        QuoteDecision(True, "TEST/USDT", 100.0, 10.0, (ask,), (), "test")


def test_generate_quotes_high_price_k1_matches_exact_ticks():
    config = QuoteConfig(3, 1.0, 1.0, 0.5, 0.5, 15.0, 15.0, 0.7, 0.7, 0.0)
    for best_bid, best_ask in ((63451.19, 63451.23), (99999.98, 100000.01)):
        state = make_market_state("BTC/USDT", best_bid, best_ask)
        decision = generate_quotes(state, config, make_constraints(tick_size=0.01))
        assert decision.should_quote is True
        # Approximate equality at BTC prices can hide a whole missing tick.
        assert decision.bids[0].price == best_bid
        assert decision.asks[0].price == best_ask


def test_quantize_price_preserves_near_tick_tolerance():
    assert quantize_price(63451.19 - 1e-9, 0.01, "BID") == 63451.19
    assert quantize_price(63451.19 + 1e-9, 0.01, "ASK") == 63451.19
    assert quantize_price(63451.19 - 1e-7, 0.01, "BID") == 63451.18
    assert quantize_price(63451.19 + 1e-7, 0.01, "ASK") == 63451.20


def test_inventory_capacity_zero_base_disables_ask():
    market_state = MarketState(
        symbol="TESTUSDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )

    config = QuoteConfig(
        num_levels=3,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=15.0,
        ask_target_notional=15.0,
        bid_size_decay=0.7,
        ask_size_decay=0.7,
        min_spread_bps=0.0,
    )

    constraints = InstrumentConstraints(0.01, 0.0)
    inventory = InventoryState("TESTUSDT", 0.0, 1000.0)
    inventory_config = InventoryConfig(0.5, 0.2)

    decision = generate_quotes(
        market_state,
        config,
        constraints,
        inventory,
        inventory_config,
    )

    assert decision.should_quote is True
    assert decision.bids
    assert decision.asks == ()


def test_inventory_capacity_caps_ask_and_disables_bid():
    market_state = MarketState(
        symbol="TESTUSDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )

    config = QuoteConfig(
        num_levels=3,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=15.0,
        ask_target_notional=15.0,
        bid_size_decay=0.7,
        ask_size_decay=0.7,
        min_spread_bps=0.0,
    )

    constraints = InstrumentConstraints(0.01, 0.0)

    # reference ≈ 100, quindi 0.05 base ≈ 5 USDT
    inventory = InventoryState("TESTUSDT", 0.05, 0.0)
    inventory_config = InventoryConfig(0.5, 0.2)

    decision = generate_quotes(
        market_state,
        config,
        constraints,
        inventory,
        inventory_config,
    )

    assert decision.should_quote is True
    assert decision.bids == ()
    assert decision.asks

    total_ask_notional = sum(level.notional for level in decision.asks)
    assert total_ask_notional == pytest.approx(5.0)


def test_zero_inventory_produces_no_quote():
    market_state = MarketState(
        symbol="TESTUSDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )

    config = QuoteConfig(
        num_levels=3,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=15.0,
        ask_target_notional=15.0,
        bid_size_decay=0.7,
        ask_size_decay=0.7,
        min_spread_bps=0.0,
    )

    constraints = InstrumentConstraints(0.01, 0.0)
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)
    inventory_config = InventoryConfig(0.5, 0.2)

    decision = generate_quotes(
        market_state,
        config,
        constraints,
        inventory,
        inventory_config,
    )

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()


def test_max_base_ratio_disables_bid_even_with_quote_balance():
    market_state = MarketState(
        symbol="TESTUSDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )

    config = QuoteConfig(
        num_levels=3,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=15.0,
        ask_target_notional=15.0,
        bid_size_decay=0.7,
        ask_size_decay=0.7,
        min_spread_bps=0.0,
    )

    constraints = InstrumentConstraints(0.01, 0.0)

    # base value = 95, quote = 5 → base_ratio = 0.95
    inventory = InventoryState("TESTUSDT", 0.95, 5.0)

    inventory_config = InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.2,
        min_base_ratio=0.2,
        max_base_ratio=0.8,
    )

    decision = generate_quotes(
        market_state,
        config,
        constraints,
        inventory,
        inventory_config,
    )

    assert decision.should_quote is True
    assert decision.bids == ()
    assert decision.asks


def test_min_base_ratio_disables_ask_even_with_base_balance():
    market_state = MarketState(
        symbol="TESTUSDT",
        local_timestamp_ms=1000,
        ticker_timestamp_ms=1000,
        ticker_received_ms=1000,
        depth_timestamp_ms=1000,
        depth_received_ms=1000,
        trade_timestamp_ms=1000,
        trade_received_ms=1000,
        best_bid=99.95,
        best_ask=100.05,
        bid_quantity=10.0,
        ask_quantity=10.0,
        bid_depth=1000.0,
        ask_depth=1000.0,
        buy_volume_5s=100.0,
        sell_volume_5s=100.0,
    )

    config = QuoteConfig(
        num_levels=3,
        bid_k=1.0,
        ask_k=1.0,
        bid_step=0.5,
        ask_step=0.5,
        bid_target_notional=15.0,
        ask_target_notional=15.0,
        bid_size_decay=0.7,
        ask_size_decay=0.7,
        min_spread_bps=0.0,
    )

    constraints = InstrumentConstraints(0.01, 0.0)

    # base value = 5, quote = 95 → base_ratio = 0.05
    inventory = InventoryState("TESTUSDT", 0.05, 95.0)

    inventory_config = InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.2,
        min_base_ratio=0.2,
        max_base_ratio=0.8,
    )

    decision = generate_quotes(
        market_state,
        config,
        constraints,
        inventory,
        inventory_config,
    )

    assert decision.should_quote is True
    assert decision.bids
    assert decision.asks == ()