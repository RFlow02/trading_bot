import pytest

from market_data.market_files.market_state import MarketState

from quote_engine.quote_files.inventory import (
    InventoryState,
    InventoryConfig,
)

from quote_engine.quote_files.quote_engine import (
    QuoteLevel,
    QuoteConfig,
    QuoteDecision,
    InstrumentConstraints,
    quantize_price,
    build_quote_ladder,
    normalize_side_quotes,
    filter_minimum_notional,
    apply_inventory_adjustment,
    generate_quotes,
    apply_volatility_adjustment
)

from quote_engine.quote_files.volatility import VolatilityConfig

from dataclasses import replace

# =========================
# Helpers
# =========================


def make_market_state(
    symbol="TESTUSDT",
    best_bid=99.95,
    best_ask=100.05,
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


def make_config(**overrides) -> QuoteConfig:
    values = {
        "num_levels": 3,
        "bid_k": 1.0,
        "ask_k": 1.0,
        "bid_step": 0.5,
        "ask_step": 0.5,
        "bid_target_notional": 15.0,
        "ask_target_notional": 15.0,
        "bid_size_decay": 0.7,
        "ask_size_decay": 0.7,
        "min_spread_bps": 0.0,
    }

    values.update(overrides)

    return QuoteConfig(**values)


def make_constraints(
    tick_size=0.01,
    minimum_order_notional=0.0,
) -> InstrumentConstraints:
    return InstrumentConstraints(
        tick_size=tick_size,
        minimum_order_notional=minimum_order_notional,
    )


def make_inventory_config(**overrides) -> InventoryConfig:
    values = {
        "target_base_ratio": 0.5,
        "k_skew_strength": 0.2,
        "min_base_ratio": 0.2,
        "max_base_ratio": 0.8,
    }

    values.update(overrides)

    return InventoryConfig(**values)


# =========================
# Baseline generate_quotes
# =========================


def test_generate_quotes_valid_market():
    market_state = make_market_state()
    config = make_config()
    constraints = make_constraints()

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is True
    assert decision.reason == "quote_generated"
    assert decision.bids
    assert decision.asks


def test_generate_quotes_invalid_market_data():
    market_state = make_market_state(best_bid=None)
    config = make_config()
    constraints = make_constraints()

    decision = generate_quotes(market_state, config, constraints)

    assert decision.should_quote is False
    assert decision.reason == "invalid_market_data"


def test_generate_quotes_invalid_top_of_book():
    market_state = make_market_state(best_bid=100.0, best_ask=99.0)

    decision = generate_quotes(
        market_state,
        make_config(),
        make_constraints(),
    )

    assert decision.should_quote is False
    assert decision.reason == "invalid_top_of_book"


def test_generate_quotes_spread_below_minimum():
    market_state = make_market_state()
    config = make_config(min_spread_bps=20.0)

    decision = generate_quotes(
        market_state,
        config,
        make_constraints(),
    )

    assert decision.should_quote is False
    assert decision.reason == "spread_below_minimum"


def test_generate_quotes_no_active_side():
    market_state = make_market_state()
    config = make_config(
        bid_target_notional=0.0,
        ask_target_notional=0.0,
    )

    decision = generate_quotes(
        market_state,
        config,
        make_constraints(),
    )

    assert decision.should_quote is False
    assert decision.reason == "no_active_side"


def test_generate_quotes_bid_only():
    config = make_config(ask_target_notional=0.0)

    decision = generate_quotes(
        make_market_state(),
        config,
        make_constraints(),
    )

    assert decision.should_quote is True
    assert decision.bids
    assert decision.asks == ()


def test_generate_quotes_ask_only():
    config = make_config(bid_target_notional=0.0)

    decision = generate_quotes(
        make_market_state(),
        config,
        make_constraints(),
    )

    assert decision.should_quote is True
    assert decision.bids == ()
    assert decision.asks


# =========================
# Ladder geometry
# =========================


def test_quote_ladder_math():
    config = make_config()

    bids, asks = build_quote_ladder(
        100.0,
        5.0,
        config,
    )

    assert bids[0].price == pytest.approx(99.95)
    assert bids[1].price == pytest.approx(99.925)
    assert bids[2].price == pytest.approx(99.90)

    assert asks[0].price == pytest.approx(100.05)
    assert asks[1].price == pytest.approx(100.075)
    assert asks[2].price == pytest.approx(100.10)

    assert sum(level.notional for level in bids) == pytest.approx(15.0)
    assert sum(level.notional for level in asks) == pytest.approx(15.0)


def test_generate_quotes_rejects_invalid_theoretical_geometry():
    config = make_config(bid_k=3000.0)

    decision = generate_quotes(
        make_market_state(),
        config,
        make_constraints(),
    )

    assert decision.should_quote is False
    assert decision.reason == "invalid_quote_geometry"


# =========================
# QuoteDecision invariants
# =========================


def test_quote_decision_rejects_empty_quote():
    with pytest.raises(ValueError):
        QuoteDecision(
            True,
            "TESTUSDT",
            100.0,
            10.0,
            (),
            (),
            "quote_generated",
        )


def test_quote_decision_rejects_wrong_side():
    wrong_bid = QuoteLevel("ASK", 1, 99.9, 10.0, 10.0)

    with pytest.raises(ValueError):
        QuoteDecision(
            True,
            "TESTUSDT",
            100.0,
            10.0,
            (wrong_bid,),
            (),
            "quote_generated",
        )


def test_quote_decision_rejects_wrong_bid_order():
    bid_1 = QuoteLevel("BID", 1, 99.9, 10.0, 10.0)
    bid_2 = QuoteLevel("BID", 2, 100.0, 10.0, 20.0)

    with pytest.raises(ValueError):
        QuoteDecision(
            True,
            "TESTUSDT",
            100.0,
            10.0,
            (bid_1, bid_2),
            (),
            "quote_generated",
        )


def test_quote_decision_rejects_crossed_or_locked_quotes():
    bid = QuoteLevel("BID", 1, 100.0, 10.0, 5.0)
    ask = QuoteLevel("ASK", 1, 100.0, 10.0, 5.0)

    with pytest.raises(ValueError):
        QuoteDecision(
            True,
            "TESTUSDT",
            100.0,
            10.0,
            (bid,),
            (ask,),
            "quote_generated",
        )


def test_no_quote_rejects_negative_spread():
    with pytest.raises(ValueError):
        QuoteDecision(
            False,
            "TESTUSDT",
            100.0,
            -1.0,
            (),
            (),
            "test",
        )


def test_no_quote_rejects_nonfinite_spread():
    with pytest.raises(ValueError):
        QuoteDecision(
            False,
            "TESTUSDT",
            100.0,
            float("nan"),
            (),
            (),
            "test",
        )


# =========================
# Instrument constraints
# =========================


def test_instrument_constraints_valid():
    constraints = InstrumentConstraints(0.01, 5.0)

    assert constraints.tick_size == 0.01
    assert constraints.minimum_order_notional == 5.0


def test_instrument_constraints_reject_invalid_tick():
    with pytest.raises(ValueError):
        InstrumentConstraints(0.0, 5.0)


def test_instrument_constraints_reject_negative_minimum_notional():
    with pytest.raises(ValueError):
        InstrumentConstraints(0.01, -1.0)


# =========================
# Tick normalization
# =========================


def test_quantize_bid_floors():
    assert quantize_price(100.037, 0.01, "BID") == pytest.approx(100.03)


def test_quantize_ask_ceils():
    assert quantize_price(100.063, 0.01, "ASK") == pytest.approx(100.07)


def test_quantize_already_on_tick():
    assert quantize_price(100.05, 0.01, "BID") == pytest.approx(100.05)
    assert quantize_price(100.05, 0.01, "ASK") == pytest.approx(100.05)


def test_quantize_high_price_float_noise():
    bid = quantize_price(98765.42999999999, 0.01, "BID")
    ask = quantize_price(98765.45000000001, 0.01, "ASK")

    assert bid == pytest.approx(98765.43)
    assert ask == pytest.approx(98765.45)


def test_normalize_bid_merges_duplicate_ticks():
    levels = (
        QuoteLevel("BID", 1, 99.937, 6.0, 6.0),
        QuoteLevel("BID", 2, 99.934, 4.0, 7.0),
        QuoteLevel("BID", 3, 99.912, 3.0, 9.0),
    )

    normalized = normalize_side_quotes(levels, 100.0, 0.01)

    assert len(normalized) == 2
    assert normalized[0].price == pytest.approx(99.93)
    assert normalized[0].notional == pytest.approx(10.0)
    assert normalized[1].price == pytest.approx(99.91)
    assert sum(level.notional for level in normalized) == pytest.approx(13.0)


def test_normalize_ask_merges_duplicate_ticks():
    levels = (
        QuoteLevel("ASK", 1, 100.063, 6.0, 6.0),
        QuoteLevel("ASK", 2, 100.066, 4.0, 7.0),
        QuoteLevel("ASK", 3, 100.088, 3.0, 9.0),
    )

    normalized = normalize_side_quotes(levels, 100.0, 0.01)

    assert len(normalized) == 2
    assert normalized[0].price == pytest.approx(100.07)
    assert normalized[0].notional == pytest.approx(10.0)
    assert normalized[1].price == pytest.approx(100.09)


def test_tick_normalization_integration():
    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(tick_size=0.01),
    )

    assert [level.price for level in decision.bids] == pytest.approx(
        [99.95, 99.92, 99.90]
    )

    assert [level.price for level in decision.asks] == pytest.approx(
        [100.05, 100.08, 100.10]
    )


def test_k_one_preserves_high_price_best_quotes():
    market_state = make_market_state(
        best_bid=98765.43,
        best_ask=98765.45,
    )

    config = make_config(
        num_levels=1,
        bid_k=1.0,
        ask_k=1.0,
    )

    decision = generate_quotes(
        market_state,
        config,
        make_constraints(tick_size=0.01),
    )

    assert decision.bids[0].price == pytest.approx(98765.43)
    assert decision.asks[0].price == pytest.approx(98765.45)


def test_quantized_zero_geometry_returns_no_quote():
    market_state = make_market_state(
        best_bid=0.01,
        best_ask=0.02,
    )

    config = make_config(
        num_levels=1,
        bid_k=2.0,
    )

    decision = generate_quotes(
        market_state,
        config,
        make_constraints(tick_size=0.01),
    )

    assert decision.should_quote is False
    assert decision.reason == "invalid_quote_geometry"


# =========================
# Minimum notional
# =========================


def test_filter_minimum_notional_renumbers_survivors():
    levels = (
        QuoteLevel("BID", 1, 99.9, 10.0, 10.0),
        QuoteLevel("BID", 2, 99.8, 4.0, 20.0),
        QuoteLevel("BID", 3, 99.7, 8.0, 30.0),
    )

    filtered = filter_minimum_notional(levels, 5.0)

    assert len(filtered) == 2
    assert filtered[0].level == 1
    assert filtered[1].level == 2
    assert filtered[0].notional == 10.0
    assert filtered[1].notional == 8.0


def test_minimum_notional_filters_small_levels():
    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(minimum_order_notional=5.0),
    )

    assert len(decision.bids) == 1
    assert len(decision.asks) == 1


def test_minimum_notional_can_create_one_sided_quote():
    config = make_config(
        bid_target_notional=5.0,
        ask_target_notional=20.0,
    )

    decision = generate_quotes(
        make_market_state(),
        config,
        make_constraints(minimum_order_notional=6.0),
    )

    assert decision.should_quote is True
    assert decision.bids == ()
    assert decision.asks


def test_all_levels_below_minimum_returns_no_quote():
    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(minimum_order_notional=20.0),
    )

    assert decision.should_quote is False
    assert decision.reason == "below_minimum_notional"


# =========================
# Inventory integration
# =========================


def test_inventory_arguments_must_be_provided_together():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    policy = make_inventory_config()
    for total, available, config in (
        (inventory, None, None),
        (None, inventory, None),
        (None, None, policy),
        (inventory, inventory, None),
        (inventory, None, policy),
        (None, inventory, policy),
    ):
        with pytest.raises(ValueError, match="provided together"):
            generate_quotes(
                make_market_state(), make_config(), make_constraints(),
                inventory=total, available_inventory=available, inventory_config=config,
            )


def test_inventory_symbol_must_match_market_symbol():
    inventory = InventoryState("OTHERUSDT", 1.0, 100.0)

    with pytest.raises(ValueError):
        generate_quotes(
            make_market_state(),
            make_config(),
            make_constraints(),
            inventory, inventory,
            make_inventory_config(),
        )


def test_apply_inventory_adjustment_changes_only_k_when_balances_are_sufficient():
    config = make_config()

    inventory = InventoryState(
        "TESTUSDT",
        1.5,
        100.0,
    )

    adjusted = apply_inventory_adjustment(
        config,
        inventory, inventory,
        make_inventory_config(),
        100.0,
    )

    assert adjusted.bid_k > config.bid_k
    assert adjusted.ask_k < config.ask_k

    assert adjusted.bid_target_notional == config.bid_target_notional
    assert adjusted.ask_target_notional == config.ask_target_notional

    assert adjusted.bid_step == config.bid_step
    assert adjusted.ask_step == config.ask_step


def test_apply_inventory_adjustment_empty_inventory_zeroes_targets():
    config = make_config()

    inventory = InventoryState(
        "TESTUSDT",
        0.0,
        0.0,
    )

    adjusted = apply_inventory_adjustment(
        config,
        inventory, inventory,
        make_inventory_config(),
        100.0,
    )

    assert adjusted.bid_target_notional == 0.0
    assert adjusted.ask_target_notional == 0.0

    assert adjusted.bid_k == config.bid_k
    assert adjusted.ask_k == config.ask_k


def test_generate_quotes_adapts_to_base_heavy_inventory():
    market_state = make_market_state()
    config = make_config()
    constraints = make_constraints()

    inventory_config = make_inventory_config(
        k_skew_strength=0.5,
    )

    neutral_inventory = InventoryState(
        "TESTUSDT",
        1.0,
        100.0,
    )

    base_heavy_inventory = InventoryState(
        "TESTUSDT",
        3.0,
        100.0,
    )

    neutral = generate_quotes(
        market_state,
        config,
        constraints,
        neutral_inventory, neutral_inventory,
        inventory_config,
    )

    base_heavy = generate_quotes(
        market_state,
        config,
        constraints,
        base_heavy_inventory, base_heavy_inventory,
        inventory_config,
    )

    assert neutral.should_quote is True
    assert base_heavy.should_quote is True

    assert base_heavy.bids[0].price < neutral.bids[0].price
    assert base_heavy.asks[0].price < neutral.asks[0].price


def test_inventory_capacity_zero_base_disables_ask():
    inventory = InventoryState(
        "TESTUSDT",
        0.0,
        1000.0,
    )

    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(),
        inventory, inventory,
        make_inventory_config(),
    )

    assert decision.should_quote is True
    assert decision.bids
    assert decision.asks == ()


def test_inventory_capacity_caps_ask_and_disables_bid():
    inventory = InventoryState(
        "TESTUSDT",
        0.05,
        0.0,
    )

    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(),
        inventory, inventory,
        make_inventory_config(),
    )

    assert decision.should_quote is True
    assert decision.bids == ()
    assert decision.asks

    total_ask_notional = sum(level.notional for level in decision.asks)

    assert total_ask_notional == pytest.approx(5.0)


def test_zero_inventory_produces_no_quote():
    inventory = InventoryState(
        "TESTUSDT",
        0.0,
        0.0,
    )

    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(),
        inventory, inventory,
        make_inventory_config(),
    )

    assert decision.should_quote is False
    assert decision.bids == ()
    assert decision.asks == ()
    assert decision.reason == "no_inventory"


def test_max_base_ratio_disables_bid_even_with_quote_balance():
    inventory = InventoryState(
        "TESTUSDT",
        0.95,
        5.0,
    )

    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(),
        inventory, inventory,
        make_inventory_config(),
    )

    assert decision.should_quote is True
    assert decision.bids == ()
    assert decision.asks


def test_min_base_ratio_disables_ask_even_with_base_balance():
    inventory = InventoryState(
        "TESTUSDT",
        0.05,
        95.0,
    )

    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(),
        inventory, inventory,
        make_inventory_config(),
    )

    assert decision.should_quote is True
    assert decision.bids
    assert decision.asks == ()


def test_generate_quotes_without_inventory_preserves_baseline_mode():
    decision = generate_quotes(
        make_market_state(),
        make_config(),
        make_constraints(),
    )

    assert decision.should_quote is True
    assert decision.bids
    assert decision.asks


def test_available_inventory_caps_targets_while_total_inventory_controls_skew():
    inventory = InventoryState("TESTUSDT", 2.0, 1000.0)
    available = InventoryState("TESTUSDT", 0.5, 200.0)
    config = make_config(bid_target_notional=1000.0, ask_target_notional=1000.0)
    policy = make_inventory_config(min_base_ratio=0.1, k_skew_strength=0.3)

    adjusted = apply_inventory_adjustment(config, inventory, available, policy, 100.0)
    assert adjusted.bid_target_notional == 200.0
    assert adjusted.ask_target_notional == 50.0
    # Total ratio = 200 / 1200 = 1/6; skew = -2/3, independently of reservations.
    assert adjusted.bid_k == pytest.approx(0.8)
    assert adjusted.ask_k == pytest.approx(1.2)

    decision = generate_quotes(
        make_market_state(), config, make_constraints(),
        inventory=inventory, available_inventory=available, inventory_config=policy,
    )
    assert decision == generate_quotes(make_market_state(), adjusted, make_constraints())
    assert sum(level.notional for level in decision.bids) == pytest.approx(200.0)
    assert sum(level.notional for level in decision.asks) == pytest.approx(50.0)


def test_reserved_quote_balance_disables_bid_even_with_total_quote_balance():
    inventory = InventoryState("TESTUSDT", 10.0, 1000.0)
    available = InventoryState("TESTUSDT", 0.5, 0.0)
    decision = generate_quotes(
        make_market_state(), make_config(), make_constraints(),
        inventory=inventory, available_inventory=available,
        inventory_config=make_inventory_config(),
    )
    assert decision.should_quote
    assert decision.bids == ()
    assert decision.asks


def test_reserved_base_balance_disables_ask_even_with_total_base_balance():
    inventory = InventoryState("TESTUSDT", 10.0, 1000.0)
    available = InventoryState("TESTUSDT", 0.0, 200.0)
    decision = generate_quotes(
        make_market_state(), make_config(), make_constraints(),
        inventory=inventory, available_inventory=available,
        inventory_config=make_inventory_config(),
    )
    assert decision.should_quote
    assert decision.bids
    assert decision.asks == ()


def test_fully_reserved_nonempty_inventory_is_not_no_inventory():
    inventory = InventoryState("TESTUSDT", 1.0, 1000.0)
    available = InventoryState("TESTUSDT", 0.0, 0.0)
    config = make_config()
    policy = make_inventory_config()
    adjusted = apply_inventory_adjustment(config, inventory, available, policy, 100.0)
    assert adjusted.bid_target_notional == adjusted.ask_target_notional == 0.0
    decision = generate_quotes(
        make_market_state(), config, make_constraints(),
        inventory=inventory, available_inventory=available, inventory_config=policy,
    )
    assert not decision.should_quote
    assert decision.bids == decision.asks == ()
    assert decision.reason == "below_minimum_notional"  # Existing empty-ladder behavior.
    assert decision.reference_price == 100.0


def test_available_inventory_does_not_control_strategic_ratio_limits():
    inventory = InventoryState("TESTUSDT", 10.0, 1000.0)
    config = make_config()
    policy = make_inventory_config()
    # Total ratio stays at target, while available ratios cross both policy limits.
    for available in (
        InventoryState("TESTUSDT", 0.01, 200.0),
        InventoryState("TESTUSDT", 5.0, 1.0),
    ):
        adjusted = apply_inventory_adjustment(config, inventory, available, policy, 100.0)
        assert adjusted.bid_k == adjusted.ask_k == 1.0
        assert adjusted.bid_target_notional > 0
        assert adjusted.ask_target_notional > 0
        decision = generate_quotes(
            make_market_state(), config, make_constraints(),
            inventory=inventory, available_inventory=available, inventory_config=policy,
        )
        assert decision.should_quote
        assert decision.bids and decision.asks


def test_available_inventory_symbol_must_match_market_symbol_before_gates():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    available = InventoryState("OTHERUSDT", 1.0, 100.0)
    for state in (make_market_state(), make_market_state(best_bid=None)):
        with pytest.raises(ValueError, match="available_inventory symbol"):
            generate_quotes(
                state, make_config(), make_constraints(),
                inventory=inventory, available_inventory=available,
                inventory_config=make_inventory_config(),
            )


def test_available_base_quantity_cannot_exceed_total_before_market_gates():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    for quantity in (2.0, 1.0000000000000002):
        available = InventoryState("TESTUSDT", quantity, 100.0)
        for state in (make_market_state(), make_market_state(best_bid=None)):
            with pytest.raises(ValueError, match="available base quantity cannot exceed total base quantity"):
                generate_quotes(
                    state, make_config(), make_constraints(),
                    inventory=inventory, available_inventory=available,
                    inventory_config=make_inventory_config(),
                )


def test_available_quote_quantity_cannot_exceed_total_before_market_gates():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    for quantity in (101.0, 100.00000000000001):
        available = InventoryState("TESTUSDT", 1.0, quantity)
        for state in (make_market_state(), make_market_state(best_bid=None)):
            with pytest.raises(ValueError, match="available quote quantity cannot exceed total quote quantity"):
                generate_quotes(
                    state, make_config(), make_constraints(),
                    inventory=inventory, available_inventory=available,
                    inventory_config=make_inventory_config(),
                )


def test_available_inventory_equal_to_or_below_total_is_valid():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    for available in (inventory, InventoryState("TESTUSDT", 0.5, 50.0)):
        decision = generate_quotes(
            make_market_state(), make_config(), make_constraints(),
            inventory=inventory, available_inventory=available,
            inventory_config=make_inventory_config(),
        )
        assert decision.should_quote
        assert decision.bids and decision.asks


def test_inventory_contract_rejects_wrong_types_before_market_gates():
    arguments = {
        "inventory": InventoryState("TESTUSDT", 1.0, 100.0),
        "available_inventory": InventoryState("TESTUSDT", 1.0, 100.0),
        "inventory_config": make_inventory_config(),
    }
    for name in arguments:
        with pytest.raises(ValueError, match=f"{name} must be"):
            generate_quotes(
                make_market_state(best_bid=None), make_config(), make_constraints(),
                **{**arguments, name: object()},
            )


def test_apply_volatility_adjustment_widens_both_sides():
    config = make_config()
    volatility_config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    adjusted = apply_volatility_adjustment(
        config,
        volatility_bps=4.0,
        spread_bps=8.0,
        volatility_config=volatility_config,
    )

    assert adjusted.bid_k == pytest.approx(1.2)
    assert adjusted.ask_k == pytest.approx(1.2)


def test_apply_volatility_adjustment_preserves_other_config_fields():
    config = make_config()
    volatility_config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    adjusted = apply_volatility_adjustment(
        config,
        volatility_bps=4.0,
        spread_bps=8.0,
        volatility_config=volatility_config,
    )

    assert adjusted.bid_target_notional == config.bid_target_notional
    assert adjusted.ask_target_notional == config.ask_target_notional
    assert adjusted.bid_step == config.bid_step
    assert adjusted.ask_step == config.ask_step

def test_generate_quotes_widens_with_higher_volatility():
    base_market_state = make_market_state()

    low_volatility_market = replace(
        base_market_state,
        volatility_bps=0.0,
        volatility_updated_ms=1000,
    )

    high_volatility_market = replace(
        base_market_state,
        volatility_bps=4.0,
        volatility_updated_ms=1000,
    )

    config = make_config()
    constraints = make_constraints()

    inventory = InventoryState(
        symbol=base_market_state.symbol,
        base_quantity=1.0,
        quote_quantity=100.0,
    )

    inventory_config = make_inventory_config()

    volatility_config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    low_volatility = generate_quotes(
        low_volatility_market,
        config,
        constraints,
        inventory=inventory, available_inventory=inventory,
        inventory_config=inventory_config,
        volatility_config=volatility_config,
    )

    high_volatility = generate_quotes(
        high_volatility_market,
        config,
        constraints,
        inventory=inventory, available_inventory=inventory,
        inventory_config=inventory_config,
        volatility_config=volatility_config,
    )

    assert low_volatility.should_quote is True
    assert high_volatility.should_quote is True

    assert high_volatility.bids[0].price < low_volatility.bids[0].price
    assert high_volatility.asks[0].price > low_volatility.asks[0].price


def test_generate_quotes_requires_volatility_when_volatility_config_is_enabled():
    market_state = replace(
        make_market_state(),
        volatility_bps=None,
        volatility_updated_ms=None,
    )

    volatility_config = VolatilityConfig(
        widening_strength=0.4,
        max_widening_factor=1.5,
    )

    decision = generate_quotes(
        market_state,
        make_config(),
        make_constraints(),
        volatility_config=volatility_config,
    )

    assert decision.should_quote is False
    assert decision.reason == "volatility_unavailable"

def test_invalid_volatility_data_returns_no_quote_only_when_protection_enabled():
    for value in (-1, float("nan"), float("inf"), True, False, "1", [], 10**1000):
        state = replace(make_market_state(), volatility_bps=value)
        decision = generate_quotes(state, make_config(), make_constraints(),
                                   volatility_config=VolatilityConfig(0.4, 1.5))
        assert not decision.should_quote
        assert decision.reason == "invalid_volatility_data"
        assert decision.bids == decision.asks == ()
        assert generate_quotes(state, make_config(), make_constraints()).should_quote


def test_full_stationary_warmup_flows_from_raw_state_to_quote_decision():
    from dataclasses import asdict
    from market_data.market_files.mexc_client import create_raw_state, update_volatility_sample, VOLATILITY_WINDOW_SIZE
    from market_data.market_files.market_state import build_market_state
    raw = create_raw_state()
    raw.update(asdict(make_market_state()))
    config, constraints, policy = make_config(), make_constraints(), VolatilityConfig(0.4, 1.5)
    for index in range(VOLATILITY_WINDOW_SIZE):
        update_volatility_sample(raw, index * 1000)
        state = build_market_state("TESTUSDT", raw, index * 1000)
        assert state.volatility_bps is None
        assert generate_quotes(state, config, constraints, volatility_config=policy).reason == "volatility_unavailable"
    update_volatility_sample(raw, VOLATILITY_WINDOW_SIZE * 1000)
    state = build_market_state("TESTUSDT", raw, VOLATILITY_WINDOW_SIZE * 1000)
    assert state.volatility_bps == 0.0
    assert state.volatility_updated_ms == VOLATILITY_WINDOW_SIZE * 1000
    protected = generate_quotes(state, config, constraints, volatility_config=policy)
    assert protected.should_quote
    assert protected == generate_quotes(state, config, constraints)


def test_volatility_adjustment_precedes_inventory_without_mixing_responsibilities():
    from unittest.mock import patch
    from quote_engine.quote_files import quote_engine as engine
    state = replace(make_market_state(), volatility_bps=4.0)
    config = make_config()
    inventory = InventoryState(state.symbol, 1.5, 100)
    inventory_config = make_inventory_config()
    policy = VolatilityConfig(0.4, 1.5)
    spread = (state.best_ask - state.best_bid) * 10000 / 100
    widened = apply_volatility_adjustment(config, 4.0, spread, policy)
    expected = apply_inventory_adjustment(widened, inventory, inventory, inventory_config, 100)
    with patch.object(engine, "apply_inventory_adjustment", wraps=apply_inventory_adjustment) as adjust, patch.object(
        engine, "build_quote_ladder", wraps=build_quote_ladder
    ) as ladder:
        decision = generate_quotes(state, config, make_constraints(), inventory, inventory, inventory_config, policy)
    assert decision.should_quote
    assert adjust.call_args.args[0] == widened
    assert ladder.call_args.args[2] == expected
    assert widened.bid_target_notional == config.bid_target_notional
    assert widened.ask_target_notional == config.ask_target_notional
