from dataclasses import dataclass
import math


@dataclass(frozen=True)
class InventoryState:
    symbol: str
    base_quantity: float
    quote_quantity: float

    def __post_init__(self) -> None:
        if not isinstance(self.symbol, str) or not self.symbol:
            raise ValueError("symbol must be a non-empty string")

        if type(self.base_quantity) not in (int, float) or not math.isfinite(self.base_quantity) or self.base_quantity < 0:
            raise ValueError("base_quantity must be a finite nonnegative number")

        if type(self.quote_quantity) not in (int, float) or not math.isfinite(self.quote_quantity) or self.quote_quantity < 0:
            raise ValueError("quote_quantity must be a finite nonnegative number")

        if not math.isfinite(self.quote_quantity) or self.quote_quantity < 0:
            raise ValueError("quote_quantity must be finite and nonnegative")

@dataclass(frozen=True)
class InventoryConfig:
    target_base_ratio: float
    k_skew_strength: float
    min_base_ratio: float 
    max_base_ratio: float 
    def __post_init__(self) -> None:
        if not math.isfinite(self.target_base_ratio) or self.target_base_ratio <= 0 or self.target_base_ratio >= 1:
            raise ValueError("target_base_ratio must be finite and inside interval (0,1)")

        if not math.isfinite(self.k_skew_strength) or self.k_skew_strength < 0 or self.k_skew_strength >= 1:
            raise ValueError("k_skew_strength must be finite and inside interval [0,1)")

        if not math.isfinite(self.min_base_ratio) or self.min_base_ratio < 0 or self.min_base_ratio >= self.target_base_ratio:
            raise ValueError("min_base_ratio must be finite and below target_base_ratio")

        if not math.isfinite(self.max_base_ratio) or self.max_base_ratio <= self.target_base_ratio or self.max_base_ratio > 1:
            raise ValueError("max_base_ratio must be finite and above target_base_ratio")


def calculate_base_ratio(inventory: InventoryState, reference_price: float) -> float | None:
    if not math.isfinite(reference_price) or reference_price <= 0:
        raise ValueError("reference_price must be finite and positive")

    base_value = inventory.base_quantity * reference_price
    total_value = base_value + inventory.quote_quantity

    if total_value == 0:
        return None

    return base_value / total_value


def calculate_inventory_skew(base_ratio: float, target_base_ratio: float) -> float:
    if not math.isfinite(base_ratio) or base_ratio < 0 or base_ratio > 1:
        raise ValueError("base_ratio must be finite and inside interval [0,1]")

    if not math.isfinite(target_base_ratio) or target_base_ratio <= 0 or target_base_ratio >= 1:
        raise ValueError("target_base_ratio must be finite and inside interval (0,1)")

    if base_ratio < target_base_ratio:
        return (base_ratio - target_base_ratio) / target_base_ratio

    if base_ratio > target_base_ratio:
        return (base_ratio - target_base_ratio) / (1 - target_base_ratio)

    return 0.0


def calculate_inventory_adjusted_k(bid_k: float, ask_k: float, inventory_skew: float, k_skew_strength: float) -> tuple[float, float]:
    if not math.isfinite(bid_k) or bid_k <= 0:
        raise ValueError("bid_k must be finite and positive")

    if not math.isfinite(ask_k) or ask_k <= 0:
        raise ValueError("ask_k must be finite and positive")

    if not math.isfinite(inventory_skew) or inventory_skew < -1 or inventory_skew > 1:
        raise ValueError("inventory_skew must be finite and inside interval [-1,1]")

    if not math.isfinite(k_skew_strength) or k_skew_strength < 0 or k_skew_strength >= 1:
        raise ValueError("k_skew_strength must be finite and inside interval [0,1)")

    bid_k_eff = bid_k * (1 + k_skew_strength * inventory_skew)
    ask_k_eff = ask_k * (1 - k_skew_strength * inventory_skew)

    return bid_k_eff, ask_k_eff


def calculate_inventory_skew_from_state(inventory: InventoryState, reference_price: float, target_base_ratio: float) -> float | None:
    base_ratio = calculate_base_ratio(inventory, reference_price)

    if base_ratio is None:
        return None

    return calculate_inventory_skew(base_ratio, target_base_ratio)

def calculate_inventory_adjusted_k_from_state(inventory: InventoryState, reference_price: float, bid_k: float, ask_k: float, config: InventoryConfig) -> tuple[float, float] | None:
    inventory_skew = calculate_inventory_skew_from_state(inventory, reference_price, config.target_base_ratio)

    if inventory_skew is None:
        return None

    return calculate_inventory_adjusted_k(bid_k, ask_k, inventory_skew, config.k_skew_strength)


def calculate_inventory_capacities(inventory: InventoryState, reference_price: float) -> tuple[float, float]:
    if not math.isfinite(reference_price) or reference_price <= 0:
        raise ValueError("reference_price must be finite and positive")

    bid_capacity = inventory.quote_quantity
    ask_capacity = inventory.base_quantity * reference_price

    return bid_capacity, ask_capacity


def cap_target_notionals(bid_target_notional: float, ask_target_notional: float, bid_capacity: float, ask_capacity: float,) -> tuple[float, float]:
    effective_bid_target = min(bid_target_notional, bid_capacity)
    effective_ask_target = min(ask_target_notional, ask_capacity)

    return effective_bid_target, effective_ask_target


def apply_inventory_ratio_limits(bid_target_notional: float, ask_target_notional: float, base_ratio: float, min_base_ratio: float, max_base_ratio: float) -> tuple[float, float]:
    if not math.isfinite(base_ratio) or base_ratio < 0 or base_ratio > 1:
        raise ValueError("base_ratio must be finite and inside interval [0,1]")


    if base_ratio <= min_base_ratio:
        ask_target_notional = 0.0

    if base_ratio >= max_base_ratio:
        bid_target_notional = 0.0

    return bid_target_notional, ask_target_notional