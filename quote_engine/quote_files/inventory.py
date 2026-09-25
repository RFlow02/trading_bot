"""Inventory valuation, quoting skew, physical capacities and strategic side limits."""

from dataclasses import dataclass
import math


def _is_finite_number(value: object) -> bool:
    """Accept built-in int/float values, excluding bool and unrepresentable integers."""
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _validate_positive_number(value: float, name: str) -> None:
    if not _is_finite_number(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")


def _validate_target_base_ratio(target_base_ratio: float) -> None:
    if not _is_finite_number(target_base_ratio) or not 0 < target_base_ratio < 1:
        raise ValueError(
            "target_base_ratio must be a finite number inside interval (0,1)"
        )


@dataclass(frozen=True)
class InventoryState:
    """Observed base and quote balances for one pair; quantities are not notionals."""

    symbol: str
    base_quantity: float
    quote_quantity: float

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol:
            raise ValueError("symbol must be a non-empty string")

        if not _is_finite_number(self.base_quantity) or self.base_quantity < 0:
            raise ValueError("base_quantity must be a finite nonnegative number")

        if not _is_finite_number(self.quote_quantity) or self.quote_quantity < 0:
            raise ValueError("quote_quantity must be a finite nonnegative number")


@dataclass(frozen=True)
class InventoryConfig:
    """Strategic skew and ratio limits; 0 <= min < target < max <= 1."""

    target_base_ratio: float
    k_skew_strength: float
    min_base_ratio: float
    max_base_ratio: float

    def __post_init__(self) -> None:
        _validate_target_base_ratio(self.target_base_ratio)

        if (
            not _is_finite_number(self.k_skew_strength)
            or self.k_skew_strength < 0
            or self.k_skew_strength >= 1
        ):
            raise ValueError("k_skew_strength must be finite and inside interval [0,1)")

        if (
            not _is_finite_number(self.min_base_ratio)
            or self.min_base_ratio < 0
            or self.min_base_ratio >= self.target_base_ratio
        ):
            raise ValueError(
                "min_base_ratio must be finite and satisfy 0 <= min_base_ratio < target_base_ratio"
            )

        if (
            not _is_finite_number(self.max_base_ratio)
            or self.max_base_ratio <= self.target_base_ratio
            or self.max_base_ratio > 1
        ):
            raise ValueError(
                "max_base_ratio must be finite and satisfy target_base_ratio < max_base_ratio <= 1"
            )


def calculate_base_ratio(
    inventory: InventoryState, reference_price: float
) -> float | None:
    """Value base in quote currency; return its portfolio share, or None for zero value."""
    if not isinstance(inventory, InventoryState):
        raise ValueError("inventory must be an InventoryState")
    _validate_positive_number(reference_price, "reference_price")

    base_value = inventory.base_quantity * reference_price
    total_value = base_value + inventory.quote_quantity

    if total_value == 0:
        return None

    return base_value / total_value


def calculate_inventory_skew(base_ratio: float, target_base_ratio: float) -> float:
    """Normalize around the target asymmetrically: ratio 0 maps to -1, ratio 1 to +1."""
    if not _is_finite_number(base_ratio) or base_ratio < 0 or base_ratio > 1:
        raise ValueError("base_ratio must be finite and inside interval [0,1]")

    _validate_target_base_ratio(target_base_ratio)

    if base_ratio < target_base_ratio:
        return (base_ratio - target_base_ratio) / target_base_ratio

    if base_ratio > target_base_ratio:
        return (base_ratio - target_base_ratio) / (1 - target_base_ratio)

    return 0.0


def calculate_inventory_adjusted_k(
    bid_k: float, ask_k: float, inventory_skew: float, k_skew_strength: float
) -> tuple[float, float]:
    """Positive skew increases bid_k and decreases ask_k; negative skew reverses this."""
    _validate_positive_number(bid_k, "bid_k")

    _validate_positive_number(ask_k, "ask_k")

    if (
        not _is_finite_number(inventory_skew)
        or inventory_skew < -1
        or inventory_skew > 1
    ):
        raise ValueError("inventory_skew must be finite and inside interval [-1,1]")

    if (
        not _is_finite_number(k_skew_strength)
        or k_skew_strength < 0
        or k_skew_strength >= 1
    ):
        raise ValueError("k_skew_strength must be finite and inside interval [0,1)")

    bid_k_eff = bid_k * (1 + k_skew_strength * inventory_skew)
    ask_k_eff = ask_k * (1 - k_skew_strength * inventory_skew)

    return bid_k_eff, ask_k_eff


def calculate_inventory_skew_from_state(
    inventory: InventoryState, reference_price: float, target_base_ratio: float
) -> float | None:
    """Compose valuation and skew; empty inventory returns None after input validation."""
    base_ratio = calculate_base_ratio(inventory, reference_price)

    if base_ratio is None:
        _validate_target_base_ratio(target_base_ratio)
        return None

    return calculate_inventory_skew(base_ratio, target_base_ratio)


def calculate_inventory_adjusted_k_from_state(
    inventory: InventoryState,
    reference_price: float,
    bid_k: float,
    ask_k: float,
    config: InventoryConfig,
) -> tuple[float, float] | None:
    """Compose inventory skew and k adjustment; empty inventory returns None."""
    if not isinstance(config, InventoryConfig):
        raise ValueError("config must be an InventoryConfig")

    inventory_skew = calculate_inventory_skew_from_state(
        inventory, reference_price, config.target_base_ratio
    )

    if inventory_skew is None:
        _validate_positive_number(bid_k, "bid_k")
        _validate_positive_number(ask_k, "ask_k")
        return None

    return calculate_inventory_adjusted_k(
        bid_k, ask_k, inventory_skew, config.k_skew_strength
    )


def calculate_inventory_capacities(
    inventory: InventoryState, reference_price: float
) -> tuple[float, float]:
    """Return physical BID/ASK capacities in quote currency, independent of ratio limits."""
    if not isinstance(inventory, InventoryState):
        raise ValueError("inventory must be an InventoryState")
    _validate_positive_number(reference_price, "reference_price")

    bid_capacity = inventory.quote_quantity
    ask_capacity = inventory.base_quantity * reference_price

    return bid_capacity, ask_capacity


def cap_target_notionals(
    bid_target_notional: float,
    ask_target_notional: float,
    bid_capacity: float,
    ask_capacity: float,
) -> tuple[float, float]:
    """Cap each side independently at its capacity, without reallocating capital."""
    for name, value in (
        ("bid_target_notional", bid_target_notional),
        ("ask_target_notional", ask_target_notional),
        ("bid_capacity", bid_capacity),
        ("ask_capacity", ask_capacity),
    ):
        if not _is_finite_number(value) or value < 0:
            raise ValueError(f"{name} must be a finite nonnegative number")

    effective_bid_target = min(bid_target_notional, bid_capacity)
    effective_ask_target = min(ask_target_notional, ask_capacity)

    return effective_bid_target, effective_ask_target


def apply_inventory_ratio_limits(
    bid_target_notional: float,
    ask_target_notional: float,
    base_ratio: float,
    min_base_ratio: float,
    max_base_ratio: float,
) -> tuple[float, float]:
    """Disable ASK at/below min and BID at/above max; do not change the other target."""
    if not _is_finite_number(base_ratio) or base_ratio < 0 or base_ratio > 1:
        raise ValueError("base_ratio must be finite and inside interval [0,1]")

    for name, value in (
        ("bid_target_notional", bid_target_notional),
        ("ask_target_notional", ask_target_notional),
    ):
        if not _is_finite_number(value) or value < 0:
            raise ValueError(f"{name} must be a finite nonnegative number")

    for name, value in (
        ("min_base_ratio", min_base_ratio),
        ("max_base_ratio", max_base_ratio),
    ):
        if not _is_finite_number(value) or not 0 <= value <= 1:
            raise ValueError(f"{name} must be a finite number inside interval [0,1]")
    if min_base_ratio >= max_base_ratio:
        raise ValueError("min_base_ratio must be less than max_base_ratio")

    if base_ratio <= min_base_ratio:
        ask_target_notional = 0.0

    if base_ratio >= max_base_ratio:
        bid_target_notional = 0.0

    return bid_target_notional, ask_target_notional
