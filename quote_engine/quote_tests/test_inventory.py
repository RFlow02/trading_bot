import pytest

from quote_engine.quote_files.inventory import (
    InventoryState,
    InventoryConfig,
    calculate_base_ratio,
    calculate_inventory_skew,
    calculate_inventory_adjusted_k,
    calculate_inventory_skew_from_state,
    calculate_inventory_adjusted_k_from_state,
    calculate_inventory_capacities,
    cap_target_notionals,
    apply_inventory_ratio_limits,
)


def make_inventory_config() -> InventoryConfig:
    return InventoryConfig(
        target_base_ratio=0.5,
        k_skew_strength=0.2,
        min_base_ratio=0.2,
        max_base_ratio=0.8,
    )


# =========================
# InventoryState
# =========================


def test_inventory_state_valid():
    inventory = InventoryState("TESTUSDT", 0.2, 0.1)

    assert inventory.symbol == "TESTUSDT"
    assert inventory.base_quantity == 0.2
    assert inventory.quote_quantity == 0.1


def test_inventory_state_rejects_invalid_symbol():
    with pytest.raises(ValueError):
        InventoryState("", 0.2, 0.1)

    with pytest.raises(ValueError):
        InventoryState(123, 0.2, 0.1)


def test_inventory_state_rejects_negative_base_quantity():
    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", -0.2, 0.1)


def test_inventory_state_rejects_negative_quote_quantity():
    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", 0.2, -0.1)


def test_inventory_state_rejects_none_quantity():
    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", None, 10.0)

    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", 1.0, None)


def test_inventory_state_rejects_nonfinite_quantity():
    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", float("nan"), 10.0)

    with pytest.raises(ValueError):
        InventoryState("TESTUSDT", 1.0, float("inf"))


# =========================
# InventoryConfig
# =========================


def test_inventory_config_valid():
    config = make_inventory_config()

    assert config.target_base_ratio == 0.5
    assert config.k_skew_strength == 0.2
    assert config.min_base_ratio == 0.2
    assert config.max_base_ratio == 0.8


def test_inventory_config_requires_ratio_limits():
    with pytest.raises(TypeError):
        InventoryConfig(0.5, 0.2)


def test_inventory_config_rejects_invalid_target():
    with pytest.raises(ValueError):
        InventoryConfig(0.0, 0.2, 0.0, 0.8)

    with pytest.raises(ValueError):
        InventoryConfig(1.0, 0.2, 0.2, 1.0)


def test_inventory_config_rejects_invalid_strength():
    with pytest.raises(ValueError):
        InventoryConfig(0.5, -0.1, 0.2, 0.8)

    with pytest.raises(ValueError):
        InventoryConfig(0.5, 1.0, 0.2, 0.8)


def test_inventory_config_rejects_invalid_min_ratio():
    with pytest.raises(ValueError):
        InventoryConfig(0.5, 0.2, -0.1, 0.8)

    with pytest.raises(ValueError):
        InventoryConfig(0.5, 0.2, 0.5, 0.8)


def test_inventory_config_rejects_invalid_max_ratio():
    with pytest.raises(ValueError):
        InventoryConfig(0.5, 0.2, 0.2, 0.5)

    with pytest.raises(ValueError):
        InventoryConfig(0.5, 0.2, 0.2, 1.1)


# =========================
# Base ratio
# =========================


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


# =========================
# Inventory skew
# =========================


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


# =========================
# Adjusted k
# =========================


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


# =========================
# Composition from state
# =========================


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
    config = make_inventory_config()

    result = calculate_inventory_adjusted_k_from_state(
        inventory, 50.0, 1.0, 1.0, config
    )

    bid_k, ask_k = result

    assert bid_k == pytest.approx(1.0)
    assert ask_k == pytest.approx(1.0)


def test_adjusted_k_from_state_base_heavy():
    inventory = InventoryState("TESTUSDT", 3.0, 100.0)
    config = make_inventory_config()

    result = calculate_inventory_adjusted_k_from_state(
        inventory, 50.0, 1.0, 1.0, config
    )

    bid_k, ask_k = result

    assert bid_k > 1.0
    assert ask_k < 1.0


def test_adjusted_k_from_state_empty_inventory():
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)
    config = make_inventory_config()

    result = calculate_inventory_adjusted_k_from_state(
        inventory, 50.0, 1.0, 1.0, config
    )

    assert result is None


# =========================
# Balance capacities
# =========================


def test_inventory_capacities():
    inventory = InventoryState("TESTUSDT", 0.05, 100.0)

    bid_capacity, ask_capacity = calculate_inventory_capacities(inventory, 100.0)

    assert bid_capacity == pytest.approx(100.0)
    assert ask_capacity == pytest.approx(5.0)


def test_inventory_capacities_zero_balance():
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)

    bid_capacity, ask_capacity = calculate_inventory_capacities(inventory, 100.0)

    assert bid_capacity == 0.0
    assert ask_capacity == 0.0


def test_inventory_capacities_reject_invalid_reference_price():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)

    with pytest.raises(ValueError):
        calculate_inventory_capacities(inventory, 0.0)


def test_cap_target_notionals():
    bid_target, ask_target = cap_target_notionals(
        15.0,
        15.0,
        100.0,
        5.0,
    )

    assert bid_target == pytest.approx(15.0)
    assert ask_target == pytest.approx(5.0)


def test_cap_target_notionals_zero_capacity():
    bid_target, ask_target = cap_target_notionals(
        15.0,
        15.0,
        0.0,
        0.0,
    )

    assert bid_target == 0.0
    assert ask_target == 0.0


# =========================
# Strategic ratio limits
# =========================


def test_ratio_limits_leave_targets_unchanged_inside_range():
    bid_target, ask_target = apply_inventory_ratio_limits(
        15.0,
        15.0,
        0.5,
        0.2,
        0.8,
    )

    assert bid_target == 15.0
    assert ask_target == 15.0


def test_ratio_limits_disable_ask_below_minimum():
    bid_target, ask_target = apply_inventory_ratio_limits(
        15.0,
        15.0,
        0.1,
        0.2,
        0.8,
    )

    assert bid_target == 15.0
    assert ask_target == 0.0


def test_ratio_limits_disable_bid_above_maximum():
    bid_target, ask_target = apply_inventory_ratio_limits(
        15.0,
        15.0,
        0.9,
        0.2,
        0.8,
    )

    assert bid_target == 0.0
    assert ask_target == 15.0


def test_ratio_limits_apply_at_boundaries():
    bid_target, ask_target = apply_inventory_ratio_limits(
        15.0,
        15.0,
        0.2,
        0.2,
        0.8,
    )

    assert bid_target == 15.0
    assert ask_target == 0.0

    bid_target, ask_target = apply_inventory_ratio_limits(
        15.0,
        15.0,
        0.8,
        0.2,
        0.8,
    )

    assert bid_target == 0.0
    assert ask_target == 15.0