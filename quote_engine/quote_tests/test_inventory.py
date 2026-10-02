import pytest
from dataclasses import FrozenInstanceError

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


def test_executable_capacity_validates_separate_physical_contract():
    from quote_engine.quote_files.inventory import ExecutableCapacity, validate_executable_capacity
    inventory = InventoryState("TESTUSDT", 2.0, 1000.0)
    capacity = ExecutableCapacity("TESTUSDT", 999.0, 2.0)
    validate_executable_capacity(capacity, inventory)
    validate_executable_capacity(None, inventory)
    with pytest.raises(FrozenInstanceError):
        capacity.bid_notional = 1.0
    for symbol, bid, ask in (("ETHUSDT", 999.0, 2.0), ("TESTUSDT", 1001.0, 2.0), ("TESTUSDT", 999.0, 3.0)):
        with pytest.raises(ValueError):
            validate_executable_capacity(ExecutableCapacity(symbol, bid, ask), inventory)
    for total in (None, object()):
        with pytest.raises(ValueError):
            validate_executable_capacity(capacity, total)
    with pytest.raises(ValueError):
        validate_executable_capacity(object(), inventory)
    for symbol in (None, True, "", " TESTUSDT", "TESTUSDT "):
        with pytest.raises(ValueError):
            ExecutableCapacity(symbol, 0.0, 0.0)
    for invalid in (None, True, "1", -1, float("nan"), float("inf"), 10**400):
        for bid, ask in ((invalid, 0.0), (0.0, invalid)):
            with pytest.raises(ValueError):
                ExecutableCapacity("TESTUSDT", bid, ask)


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


# Keep tests callable without arguments so the global unittest runner also runs them.
INVALID_NUMBERS = (
    None,
    True,
    False,
    "1",
    [],
    1j,
    float("nan"),
    float("inf"),
    -float("inf"),
    10**1000,
)


def test_inventory_state_rejects_other_invalid_symbols_and_quantity_types():
    for symbol in (None, True, [], b"TESTUSDT"):
        with pytest.raises(ValueError, match="symbol"):
            InventoryState(symbol, 1.0, 10.0)
    for field in ("base_quantity", "quote_quantity"):
        for invalid in (True, False, "1", [], 1j, 10**1000):
            values = dict(symbol="TESTUSDT", base_quantity=1.0, quote_quantity=10.0)
            values[field] = invalid
            with pytest.raises(ValueError, match=field):
                InventoryState(**values)


def test_inventory_config_rejects_invalid_numeric_types_and_nonfinite_values():
    valid = dict(
        target_base_ratio=0.5,
        k_skew_strength=0.2,
        min_base_ratio=0.2,
        max_base_ratio=0.8,
    )
    for field in valid:
        for invalid in INVALID_NUMBERS:
            with pytest.raises(ValueError, match=field):
                InventoryConfig(**(valid | {field: invalid}))


def test_inventory_numeric_helpers_reject_invalid_inputs_with_value_error():
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    cases = (
        (
            calculate_base_ratio,
            dict(inventory=inventory, reference_price=100.0),
            ("reference_price",),
        ),
        (
            calculate_inventory_capacities,
            dict(inventory=inventory, reference_price=100.0),
            ("reference_price",),
        ),
        (
            calculate_inventory_skew,
            dict(base_ratio=0.4, target_base_ratio=0.5),
            ("base_ratio", "target_base_ratio"),
        ),
        (
            calculate_inventory_adjusted_k,
            dict(bid_k=1.0, ask_k=1.0, inventory_skew=0.2, k_skew_strength=0.5),
            ("bid_k", "ask_k", "inventory_skew", "k_skew_strength"),
        ),
        (
            cap_target_notionals,
            dict(
                bid_target_notional=15.0,
                ask_target_notional=20.0,
                bid_capacity=10.0,
                ask_capacity=30.0,
            ),
            (
                "bid_target_notional",
                "ask_target_notional",
                "bid_capacity",
                "ask_capacity",
            ),
        ),
        (
            apply_inventory_ratio_limits,
            dict(
                bid_target_notional=15.0,
                ask_target_notional=20.0,
                base_ratio=0.5,
                min_base_ratio=0.2,
                max_base_ratio=0.8,
            ),
            (
                "bid_target_notional",
                "ask_target_notional",
                "base_ratio",
                "min_base_ratio",
                "max_base_ratio",
            ),
        ),
    )
    for function, valid, fields in cases:
        for field in fields:
            for invalid in INVALID_NUMBERS:
                with pytest.raises(ValueError, match=field):
                    function(**(valid | {field: invalid}))


def test_inventory_helpers_reject_wrong_state_and_config_objects():
    config = make_inventory_config()
    inventory = InventoryState("TESTUSDT", 1.0, 100.0)
    for invalid in (None, False, "inventory", {}, object()):
        for function in (calculate_base_ratio, calculate_inventory_capacities):
            with pytest.raises(ValueError, match="inventory"):
                function(invalid, 100.0)
        with pytest.raises(ValueError, match="inventory"):
            calculate_inventory_skew_from_state(invalid, 100.0, 0.5)
        with pytest.raises(ValueError, match="inventory"):
            calculate_inventory_adjusted_k_from_state(invalid, 100.0, 1.0, 1.0, config)
        with pytest.raises(ValueError, match="config"):
            calculate_inventory_adjusted_k_from_state(
                inventory, 100.0, 1.0, 1.0, invalid
            )


def test_empty_inventory_does_not_bypass_argument_validation():
    inventory = InventoryState("TESTUSDT", 0.0, 0.0)
    config = make_inventory_config()
    for invalid in INVALID_NUMBERS + (0.0, -1.0):
        with pytest.raises(ValueError, match="reference_price"):
            calculate_inventory_skew_from_state(inventory, invalid, 0.5)
        with pytest.raises(ValueError, match="reference_price"):
            calculate_inventory_adjusted_k_from_state(
                inventory, invalid, 1.0, 1.0, config
            )
        for bid_k, ask_k, field in ((invalid, 1.0, "bid_k"), (1.0, invalid, "ask_k")):
            with pytest.raises(ValueError, match=field):
                calculate_inventory_adjusted_k_from_state(
                    inventory, 100.0, bid_k, ask_k, config
                )
    for invalid in INVALID_NUMBERS + (0.0, 1.0, -0.1, 1.1):
        with pytest.raises(ValueError, match="target_base_ratio"):
            calculate_inventory_skew_from_state(inventory, 100.0, invalid)


def test_cap_target_notionals_rejects_negative_arguments():
    valid = dict(
        bid_target_notional=15.0,
        ask_target_notional=20.0,
        bid_capacity=10.0,
        ask_capacity=30.0,
    )
    for field in valid:
        with pytest.raises(ValueError, match=field):
            cap_target_notionals(**(valid | {field: -1.0}))


def test_ratio_limits_reject_invalid_targets_and_limit_order():
    for bid_target, ask_target in ((-1.0, 10.0), (10.0, -1.0)):
        with pytest.raises(ValueError, match="target_notional"):
            apply_inventory_ratio_limits(bid_target, ask_target, 0.5, 0.2, 0.8)
    for minimum, maximum in ((-0.1, 0.8), (0.2, 1.1), (0.5, 0.5), (0.8, 0.2)):
        with pytest.raises(ValueError, match="base_ratio"):
            apply_inventory_ratio_limits(15.0, 20.0, 0.5, minimum, maximum)


def test_inventory_config_accepts_outer_bounds_and_zero_strength():
    for target in (0.2, 0.8):
        config = InventoryConfig(target, 0, 0, 1)
        assert config.target_base_ratio == target
        for skew in (-1, 1):
            assert calculate_inventory_adjusted_k(
                2.0, 3.0, skew, config.k_skew_strength
            ) == (2.0, 3.0)


def test_inventory_skew_extremes_and_asymmetric_target_composition():
    for target in (0.2, 0.8):
        config = InventoryConfig(target, 0.2, 0, 1)
        for inventory, ratio, skew in (
            (InventoryState("TESTUSDT", 0, 100), 0.0, -1.0),
            (InventoryState("TESTUSDT", target, 100 * (1 - target)), target, 0.0),
            (InventoryState("TESTUSDT", 1, 0), 1.0, 1.0),
        ):
            assert calculate_base_ratio(inventory, 100.0) == pytest.approx(ratio)
            assert calculate_inventory_skew(ratio, target) == skew
            assert calculate_inventory_skew_from_state(
                inventory, 100.0, target
            ) == pytest.approx(skew)
            assert calculate_inventory_adjusted_k_from_state(
                inventory, 100.0, 2.0, 3.0, config
            ) == pytest.approx(calculate_inventory_adjusted_k(2.0, 3.0, skew, 0.2))


def test_capacities_and_ratio_limits_remain_independent():
    for base, quote, capacities, targets in (
        (0, 100, (100, 0), (15, 0)),
        (1, 0, (0, 100), (0, 20)),
    ):
        inventory = InventoryState("TESTUSDT", base, quote)
        assert calculate_inventory_capacities(inventory, 100) == capacities
        assert cap_target_notionals(15, 20, *capacities) == targets
        assert (
            apply_inventory_ratio_limits(
                15, 20, calculate_base_ratio(inventory, 100), 0, 1
            )
            == targets
        )
    # Unused capacity on either side never augments the other side's budget.
    assert cap_target_notionals(15, 20, 5, 1000) == (5, 20)
    assert cap_target_notionals(15, 20, 1000, 5) == (15, 5)
    assert cap_target_notionals(0, 0, 1000, 1000) == (0, 0)
