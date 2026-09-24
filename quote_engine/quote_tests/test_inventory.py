import pytest

from quote_engine.quote_files.inventory import (
    InventoryState,
    calculate_base_ratio,
    calculate_inventory_skew,
    calculate_inventory_adjusted_k,
    calculate_inventory_skew_from_state,
    calculate_inventory_adjusted_k_from_state,
    InventoryConfig,
)

from quote_engine.quote_files.quote_engine import apply_inventory_adjustment, QuoteConfig, generate_quotes

from market_data.market_files.market_state import MarketState
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from quote_engine.quote_files.inventory import InventoryState, InventoryConfig


def test_inventory_state_valid():
    inventory = InventoryState("TESTUSDT", 0.2, 0.1)

    assert inventory.symbol == "TESTUSDT"
    assert inventory.base_quantity == 0.2
    assert inventory.quote_quantity == 0.1


def test_inventory_state_rejects_negative_base_quantity():
    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", -0.2, 0.1)


def test_inventory_state_rejects_negative_quote_quantity():
    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", 0.2, -0.1)


def test_inventory_state_rejects_invalid_symbol():
    with pytest.raises(ValueError):
        InventoryState(123, 0.2, 0.1)


def test_calculate_base_ratio_fifty_fifty():
    inventory = InventoryState("TESTUSDT", 2.0, 100.0)

    ratio = calculate_base_ratio(inventory, 50.0)

    assert ratio == pytest.approx(0.5)


def test_calculate_base_ratio_all_base():
    inventory = InventoryState("TESTUSDT", 2.0, 0.0)

    ratio = calculate_base_ratio(inventory, 50.0)

    assert ratio == pytest.approx(1.0)


def test_calculate_base_ratio_zero_total_returns_none():
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)

    ratio = calculate_base_ratio(inventory, 50.0)

    assert ratio is None


def test_calculate_base_ratio_rejects_invalid_reference_price():
    inventory = InventoryState("TESTUSDT", 2.0, 100.0)

    with pytest.raises(ValueError):
        calculate_base_ratio(inventory, 0.0)


def test_inventory_skew_below_target():
    skew = calculate_inventory_skew(0.2, 0.4)

    assert skew == pytest.approx(-0.5)


def test_inventory_skew_at_target():
    skew = calculate_inventory_skew(0.4, 0.4)

    assert skew == pytest.approx(0.0)


def test_inventory_skew_above_target():
    skew = calculate_inventory_skew(0.7, 0.4)

    assert skew == pytest.approx(0.5)


def test_inventory_skew_rejects_invalid_base_ratio():
    with pytest.raises(ValueError):
        calculate_inventory_skew(-0.1, 0.4)

    with pytest.raises(ValueError):
        calculate_inventory_skew(1.1, 0.4)


def test_inventory_skew_rejects_invalid_target():
    with pytest.raises(ValueError):
        calculate_inventory_skew(0.5, 0.0)

    with pytest.raises(ValueError):
        calculate_inventory_skew(0.5, 1.0)


def test_adjusted_k_negative_skew():
    bid_k, ask_k = calculate_inventory_adjusted_k(1.0, 1.0, -0.5, 0.2)

    assert bid_k == pytest.approx(0.9)
    assert ask_k == pytest.approx(1.1)


def test_adjusted_k_neutral_skew():
    bid_k, ask_k = calculate_inventory_adjusted_k(1.0, 1.0, 0.0, 0.2)

    assert bid_k == pytest.approx(1.0)
    assert ask_k == pytest.approx(1.0)


def test_adjusted_k_positive_skew():
    bid_k, ask_k = calculate_inventory_adjusted_k(1.0, 1.0, 0.5, 0.2)

    assert bid_k == pytest.approx(1.1)
    assert ask_k == pytest.approx(0.9)


def test_adjusted_k_rejects_invalid_inventory_skew():
    with pytest.raises(ValueError):
        calculate_inventory_adjusted_k(1.0, 1.0, 1.1, 0.2)


def test_adjusted_k_rejects_invalid_strength():
    with pytest.raises(ValueError):
        calculate_inventory_adjusted_k(1.0, 1.0, 0.5, 1.0)

def test_inventory_skew_from_state_neutral():
    inventory = InventoryState("TESTUSDT", 2.0, 100.0)

    skew = calculate_inventory_skew_from_state(inventory, 50.0, 0.5)

    assert skew == pytest.approx(0.0)

def test_inventory_skew_from_state_empty_inventory():
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)

    skew = calculate_inventory_skew_from_state(inventory, 50.0, 0.5)

    assert skew is None

def test_adjusted_k_from_state_neutral():
    inventory = InventoryState("TESTUSDT", 2.0, 100.0)
    config = InventoryConfig(target_base_ratio=0.5, k_skew_strength=0.2)

    result = calculate_inventory_adjusted_k_from_state(inventory, 50.0, 1.0, 1.0, config)

    bid_k, ask_k = result

    assert bid_k == pytest.approx(1.0)
    assert ask_k == pytest.approx(1.0)


def test_adjusted_k_from_state_base_heavy():
    inventory = InventoryState("TESTUSDT", 3.0, 50.0)
    config = InventoryConfig(target_base_ratio=0.5, k_skew_strength=0.2)

    result = calculate_inventory_adjusted_k_from_state(inventory, 50.0, 1.0, 1.0, config)

    bid_k, ask_k = result

    assert bid_k > 1.0
    assert ask_k < 1.0


def test_adjusted_k_from_state_empty_inventory():
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)
    config = InventoryConfig(target_base_ratio=0.5, k_skew_strength=0.2)

    result = calculate_inventory_adjusted_k_from_state(inventory, 50.0, 1.0, 1.0, config)

   
    assert result is None


def test_apply_inventory_adjustment_changes_only_k():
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

    inventory = InventoryState("TESTUSDT", 3.0, 50.0)
    inventory_config = InventoryConfig(target_base_ratio=0.5, k_skew_strength=0.2)

    adjusted = apply_inventory_adjustment(config, inventory, inventory_config, 50.0)

    assert adjusted.bid_k > config.bid_k
    assert adjusted.ask_k < config.ask_k

    assert adjusted.bid_step == config.bid_step
    assert adjusted.ask_step == config.ask_step
    assert adjusted.bid_target_notional == config.bid_target_notional
    assert adjusted.ask_target_notional == config.ask_target_notional

def test_apply_inventory_adjustment_empty_inventory_zeroes_targets():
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

    inventory = InventoryState("TESTUSDT", 0.0, 0.0)
    inventory_config = InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.2,
    )

    adjusted = apply_inventory_adjustment(
        config,
        inventory,
        inventory_config,
        50.0,
    )

    assert adjusted.bid_target_notional == 0.0
    assert adjusted.ask_target_notional == 0.0

    assert adjusted.bid_k == config.bid_k
    assert adjusted.ask_k == config.ask_k


def test_generate_quotes_adapts_to_base_heavy_inventory():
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

    constraints = InstrumentConstraints(
        tick_size=0.01,
        minimum_order_notional=0.0,
    )

    inventory_config = InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.5,
    )

    neutral_inventory = InventoryState(
        symbol="TESTUSDT",
        base_quantity=1.0,
        quote_quantity=100.0,
    )

    base_heavy_inventory = InventoryState(
        symbol="TESTUSDT",
        base_quantity=3.0,
        quote_quantity=50.0,
    )

    neutral = generate_quotes(
        market_state,
        config,
        constraints,
        neutral_inventory,
        inventory_config,
    )

    base_heavy = generate_quotes(
        market_state,
        config,
        constraints,
        base_heavy_inventory,
        inventory_config,
    )

    assert neutral.should_quote is True
    assert base_heavy.should_quote is True

    assert base_heavy.bids[0].price < neutral.bids[0].price
    assert base_heavy.asks[0].price < neutral.asks[0].price