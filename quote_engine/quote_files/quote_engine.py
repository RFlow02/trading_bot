"""Build quote decisions from market data without managing or executing orders."""

from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import math

from common.numbers import is_finite_number

from market_data.market_files.market_state import MarketState

from quote_engine.quote_files.inventory import (
    InventoryState,
    ExecutableCapacity,
    validate_executable_capacity,
    InventoryConfig,
    calculate_inventory_adjusted_k_from_state,
    calculate_inventory_capacities,
    cap_target_notionals,
    calculate_base_ratio,
    apply_inventory_ratio_limits,
)

from quote_engine.quote_files.volatility import VolatilityConfig, calculate_volatility_adjusted_k_from_market


from quote_engine.quote_files.sizing import (
    SizingConfig,
    cap_target_notionals_by_depth,
)


@dataclass(frozen=True)
class QuoteLevel:
    """One maker-side level; notional is a quote-currency amount."""

    side: str
    level: int
    price: float
    notional: float
    distance_bps: float

    def __post_init__(self) -> None:
        if self.side not in ("BID", "ASK"):
            raise ValueError("side must be 'BID' or 'ASK'")

        if not math.isfinite(self.level) or self.level < 1 or type(self.level) is not int:
            raise ValueError("level must be finite and >= 1")

        if not math.isfinite(self.price) or self.price <= 0:
            raise ValueError("price must be finite and positive")

        if not math.isfinite(self.notional) or self.notional <= 0:
            raise ValueError("notional must be finite and positive")

        if not math.isfinite(self.distance_bps) or self.distance_bps <= 0:
            raise ValueError("distance_bps must be finite and positive")


@dataclass(frozen=True)
class QuoteConfig:
    """Strategy geometry and side budgets, independent of exchange constraints."""

    num_levels: int

    bid_k: float
    ask_k: float

    bid_step: float
    ask_step: float

    bid_target_notional: float
    ask_target_notional: float

    bid_size_decay: float
    ask_size_decay: float

    min_spread_bps: float

    def __post_init__(self) -> None:
        if type(self.num_levels) is not int or self.num_levels <= 0:
            raise ValueError("num_levels must be a positive integer")

        # is_finite_number: int/float only, never bool (True would read as 1) or text (TypeError leak).
        for name in ("bid_k", "ask_k", "bid_step", "ask_step"):
            value = getattr(self, name)

            if not is_finite_number(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive")

        for name in ("bid_target_notional", "ask_target_notional", "min_spread_bps"):
            value = getattr(self, name)

            if not is_finite_number(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")

        for name in ("bid_size_decay", "ask_size_decay"):
            value = getattr(self, name)

            if not is_finite_number(value) or value <= 0 or value > 1:
                raise ValueError(f"{name} must be finite and inside interval (0,1]")
            if value ** (self.num_levels - 1) <= 0:
                # The last level's weight would underflow to zero and could never form a valid level.
                raise ValueError(f"{name} underflows to a zero weight at the last level")


@dataclass(frozen=True)
class QuoteDecision:
    """Validated output supporting two-sided, one-sided and NO_QUOTE decisions."""

    should_quote: bool
    symbol: str
    reference_price: float | None
    spread_bps: float | None
    bids: tuple[QuoteLevel, ...]
    asks: tuple[QuoteLevel, ...]
    reason: str

    def __post_init__(self) -> None:
        if not self.symbol:
            raise ValueError("symbol must not be empty")

        if not self.reason:
            raise ValueError("reason must not be empty")

        if self.reference_price is not None:
            if not math.isfinite(self.reference_price) or self.reference_price <= 0:
                raise ValueError("reference_price must be finite and positive, or None")

        if self.spread_bps is not None:
            if not math.isfinite(self.spread_bps) or self.spread_bps < 0:
                raise ValueError("spread_bps must be finite and nonnegative, or None")

        if not self.should_quote:
            if self.bids or self.asks:
                raise ValueError("NO_QUOTE decision cannot contain quote levels")
            return

        if not self.bids and not self.asks:
            raise ValueError("QUOTE decision must contain at least one quote level")

        if self.reference_price is None or self.spread_bps is None:
            raise ValueError("QUOTE decision requires reference_price and spread_bps")

        if self.spread_bps <= 0:
            raise ValueError("QUOTE decision requires positive spread_bps")

        if any(level.side != "BID" for level in self.bids):
            raise ValueError("bids must contain only BID levels")

        if any(level.side != "ASK" for level in self.asks):
            raise ValueError("asks must contain only ASK levels")

        if any(
            self.bids[i].price <= self.bids[i + 1].price
            for i in range(len(self.bids) - 1)
        ):
            raise ValueError("bid prices must be strictly decreasing")

        if any(
            self.asks[i].price >= self.asks[i + 1].price
            for i in range(len(self.asks) - 1)
        ):
            raise ValueError("ask prices must be strictly increasing")

        if self.bids and self.asks:
            if self.bids[0].price >= self.asks[0].price:
                raise ValueError("quote decision must not be crossed or locked")


@dataclass(frozen=True)
class InstrumentConstraints:
    """Technical price increment and minimum quote-currency order notional."""

    tick_size: float
    minimum_order_notional: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.tick_size) or self.tick_size <= 0:
            raise ValueError("tick_size must be finite and positive")

        if (
            not math.isfinite(self.minimum_order_notional)
            or self.minimum_order_notional < 0
        ):
            raise ValueError("minimum_order_notional must be finite and nonnegative")


def quantize_price(price: float, tick_size: float, side: str) -> float:
    """Round BID down and ASK up, snapping within 1e-6 ticks of the grid."""
    if not math.isfinite(price) or price <= 0:
        raise ValueError("price must be finite and positive")

    if not math.isfinite(tick_size) or tick_size <= 0:
        raise ValueError("tick_size must be finite and positive")

    if side not in ("BID", "ASK"):
        raise ValueError("side must be BID or ASK")

    price_decimal = Decimal(str(price))
    tick_decimal = Decimal(str(tick_size))

    if side == "BID":
        rounding = ROUND_FLOOR
    else:
        rounding = ROUND_CEILING

    ticks_exact = price_decimal / tick_decimal
    nearest = ticks_exact.to_integral_value()

    if abs(ticks_exact - nearest) <= Decimal("1e-6"):
        ticks = nearest
    else:
        ticks = ticks_exact.to_integral_value(rounding=rounding)

    return float(ticks * tick_decimal)


def calculate_market_geometry(
    best_bid: float, best_ask: float
) -> tuple[float, float, float]:
    """Return midpoint, spread in bps and half-spread for a valid top of book."""
    for name, value in (("best_bid", best_bid), ("best_ask", best_ask)):
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be finite and positive")
    if best_ask <= best_bid:
        raise ValueError("best_ask must be greater than best_bid")

    reference_price = (best_bid + best_ask) / 2
    if not math.isfinite(reference_price):
        # The sum overflows only near the float limit; halves first keep it finite. Ordinary inputs unchanged.
        reference_price = best_bid / 2 + best_ask / 2
    spread = best_ask - best_bid
    spread_bps = spread * 10000 / reference_price
    if not math.isfinite(spread_bps):
        spread_bps = spread / reference_price * 10000
    half_spread_bps = spread_bps / 2

    return reference_price, spread_bps, half_spread_bps


def calculate_level_distance(
    level: int,
    k: float,
    step: float,
    half_spread_bps: float,
) -> float:
    """Return theoretical distance in bps for a one-based level."""
    distance_bps = half_spread_bps * (k + step * (level - 1))
    return distance_bps


def calculate_level_price(
    reference_price: float, distance_bps: float, side: str
) -> float:
    if side == "BID":
        price = reference_price * (1 - (distance_bps / 10000))
    elif side == "ASK":
        price = reference_price * (1 + (distance_bps / 10000))
    else:
        raise ValueError("side can only be BID or ASK to calculate level_price")

    return price


def build_side_geometry(
    reference_price: float,
    half_spread_bps: float,
    num_levels: int,
    k: float,
    step: float,
    side: str,
) -> tuple[tuple[int, float, float], ...]:
    """Return theoretical (level, price, distance_bps) tuples before quantization."""
    levels = []

    for level in range(1, num_levels + 1):
        distance_bps = calculate_level_distance(level, k, step, half_spread_bps)
        price = calculate_level_price(reference_price, distance_bps, side)

        levels.append((level, price, distance_bps))

    return tuple(levels)


def calculate_level_notionals(
    num_levels: int, target_notional: float, decay: float
) -> tuple[float, ...]:
    """Allocate the side budget by normalized geometric weights."""
    weights = []

    for level in range(1, num_levels + 1):
        weight = decay ** (level - 1)
        weights.append(weight)

    total_weight = sum(weights)

    notionals = []

    for weight in weights:
        notional = target_notional * (weight / total_weight)
        notionals.append(notional)

    return tuple(notionals)


def build_side_quotes(
    reference_price: float,
    half_spread_bps: float,
    num_levels: int,
    k: float,
    step: float,
    side: str,
    target_notional: float,
    decay: float,
) -> tuple[QuoteLevel, ...]:
    """Build theoretical levels; a zero side budget produces no levels."""
    if target_notional == 0:
        return ()

    geometry = build_side_geometry(
        reference_price, half_spread_bps, num_levels, k, step, side
    )

    notionals = calculate_level_notionals(num_levels, target_notional, decay)

    levels = []

    for geometry_item, notional in zip(geometry, notionals):
        level, price, distance_bps = geometry_item

        quote_level = QuoteLevel(
            side=side,
            level=level,
            price=price,
            notional=notional,
            distance_bps=distance_bps,
        )

        levels.append(quote_level)

    return tuple(levels)


def build_quote_ladder(
    reference_price: float, half_spread_bps: float, config: QuoteConfig
) -> tuple[tuple[QuoteLevel, ...], tuple[QuoteLevel, ...]]:
    bids = build_side_quotes(
        reference_price,
        half_spread_bps,
        config.num_levels,
        config.bid_k,
        config.bid_step,
        "BID",
        config.bid_target_notional,
        config.bid_size_decay,
    )
    asks = build_side_quotes(
        reference_price,
        half_spread_bps,
        config.num_levels,
        config.ask_k,
        config.ask_step,
        "ASK",
        config.ask_target_notional,
        config.ask_size_decay,
    )

    return bids, asks


def get_no_quote_reason(
    best_bid: float | None, best_ask: float | None, config: QuoteConfig
) -> str | None:
    for value in (best_bid, best_ask):
        if not is_finite_number(value) or value <= 0:
            return "invalid_market_data"

    if best_ask <= best_bid:
        return "invalid_top_of_book"
    if config.bid_target_notional == 0 and config.ask_target_notional == 0:
        return "no_active_side"

    _, spread_bps, _ = calculate_market_geometry(best_bid, best_ask)

    if spread_bps < config.min_spread_bps:
        return "spread_below_minimum"

    return None


def has_invalid_quote_geometry(
    reference_price: float, half_spread_bps: float, config: QuoteConfig
) -> bool:
    for side, k, step, target_notional in (
        ("BID", config.bid_k, config.bid_step, config.bid_target_notional),
        ("ASK", config.ask_k, config.ask_step, config.ask_target_notional),
    ):
        if target_notional == 0:
            continue

        for level in range(1, config.num_levels + 1):
            distance_bps = calculate_level_distance(level, k, step, half_spread_bps)
            price = calculate_level_price(reference_price, distance_bps, side)

            if not math.isfinite(price) or price <= 0:
                return True

        decay = config.bid_size_decay if side == "BID" else config.ask_size_decay
        notionals = calculate_level_notionals(config.num_levels, target_notional, decay)
        if any(not math.isfinite(notional) or notional <= 0 for notional in notionals):
            # A budget so small that a level's share underflows cannot form a QuoteLevel.
            return True

    return False


def _validate_inventory_contract(
    market_state: MarketState,
    inventory: InventoryState | None,
    inventory_config: InventoryConfig | None,
) -> None:
    """Check paired total-inventory arguments and symbol before any quote gate."""
    if (inventory is None) != (inventory_config is None):
        raise ValueError("inventory and inventory_config must be provided together")
    if inventory is None:
        return
    if not isinstance(inventory, InventoryState):
        raise ValueError("inventory must be an InventoryState")
    if not isinstance(inventory_config, InventoryConfig):
        raise ValueError("inventory_config must be an InventoryConfig")
    if inventory.symbol != market_state.symbol:
        raise ValueError("inventory symbol must match market_state symbol")


def _get_volatility_data_reason(market_state: MarketState) -> str | None:
    """Return the existing unavailable/invalid reason for an enabled volatility layer."""
    volatility_bps = market_state.volatility_bps
    if volatility_bps is None:
        return "volatility_unavailable"
    try:
        valid_volatility = (
            type(volatility_bps) in (int, float)
            and math.isfinite(volatility_bps)
            and volatility_bps >= 0
        )
    except OverflowError:
        valid_volatility = False
    if not valid_volatility:
        return "invalid_volatility_data"
    return None


def _get_depth_data_reason(market_state: MarketState) -> str | None:
    """Return the existing unavailable/invalid reason for an enabled depth layer."""
    bid_depth = market_state.bid_depth
    ask_depth = market_state.ask_depth
    if bid_depth is None or ask_depth is None:
        return "depth_unavailable"
    try:
        valid_depth = (
            type(bid_depth) in (int, float)
            and type(ask_depth) in (int, float)
            and math.isfinite(bid_depth)
            and math.isfinite(ask_depth)
            and bid_depth >= 0
            and ask_depth >= 0
        )
    except OverflowError:
        valid_depth = False
    if not valid_depth:
        return "invalid_depth_data"
    return None


def _build_effective_config(
    market_state: MarketState,
    config: QuoteConfig,
    reference_price: float,
    spread_bps: float,
    inventory: InventoryState | None,
    inventory_config: InventoryConfig | None,
    volatility_config: VolatilityConfig | None,
    sizing_config: SizingConfig | None,
    executable_capacity: ExecutableCapacity | None = None,
) -> QuoteConfig:
    """Apply volatility, then inventory, then depth sizing to already-validated data."""
    effective_config = config
    if volatility_config is not None:
        effective_config = apply_volatility_adjustment(
            effective_config, market_state.volatility_bps, spread_bps, volatility_config
        )
    if inventory is not None:
        effective_config = apply_inventory_adjustment(
            effective_config, inventory, inventory_config, reference_price,
            executable_capacity=executable_capacity,
        )
    if sizing_config is not None:
        effective_bid_target, effective_ask_target = cap_target_notionals_by_depth(
            market_state.bid_depth,
            market_state.ask_depth,
            effective_config.bid_target_notional,
            effective_config.ask_target_notional,
            sizing_config.max_depth_participation_ratio,
        )
        effective_config = replace(
            effective_config,
            bid_target_notional=effective_bid_target,
            ask_target_notional=effective_ask_target,
        )
    return effective_config


def _no_quote(
    symbol: str,
    reason: str,
    reference_price: float | None = None,
    spread_bps: float | None = None,
) -> QuoteDecision:
    """Construct an empty decision, preserving geometry when it is available."""
    return QuoteDecision(
        should_quote=False,
        symbol=symbol,
        reference_price=reference_price,
        spread_bps=spread_bps,
        bids=(),
        asks=(),
        reason=reason,
    )


def generate_quotes(
    market_state: MarketState,
    config: QuoteConfig,
    constraints: InstrumentConstraints,
    inventory: InventoryState | None = None,
    inventory_config: InventoryConfig | None = None,
    volatility_config: VolatilityConfig | None = None,
    sizing_config: SizingConfig | None = None,
    executable_capacity: ExecutableCapacity | None = None,
) -> QuoteDecision:
    """Build quotes from a state already checked by the caller for freshness/health.

    This pure policy layer does not supervise streams or validate state age.
    Total inventory drives strategy. Executable capacity only caps physical side
    targets; None retains total-capital capacity for legacy callers.
    """
    _validate_inventory_contract(market_state, inventory, inventory_config)
    validate_executable_capacity(executable_capacity, inventory)

    reason = get_no_quote_reason(market_state.best_bid, market_state.best_ask, config)
    if reason is not None:
        return _no_quote(market_state.symbol, reason)

    if (
        inventory is not None
        and inventory.base_quantity == 0
        and inventory.quote_quantity == 0
    ):
        return _no_quote(market_state.symbol, "no_inventory")

    reference_price, spread_bps, half_spread_bps = calculate_market_geometry(
        market_state.best_bid, market_state.best_ask
    )

    if volatility_config is not None:
        reason = _get_volatility_data_reason(market_state)
        if reason is not None:
            return _no_quote(market_state.symbol, reason, reference_price, spread_bps)

    if sizing_config is not None:
        reason = _get_depth_data_reason(market_state)
        if reason is not None:
            return _no_quote(market_state.symbol, reason, reference_price, spread_bps)

    effective_config = _build_effective_config(
        market_state,
        config,
        reference_price,
        spread_bps,
        inventory,
        inventory_config,
        volatility_config,
        sizing_config,
        executable_capacity,
    )

    if has_invalid_quote_geometry(reference_price, half_spread_bps, effective_config):
        return _no_quote(
            market_state.symbol, "invalid_quote_geometry", reference_price, spread_bps
        )

    bids, asks = build_quote_ladder(reference_price, half_spread_bps, effective_config)

    if has_invalid_quantized_geometry(
        bids, constraints.tick_size, reference_price
    ) or has_invalid_quantized_geometry(asks, constraints.tick_size, reference_price):
        return _no_quote(
            market_state.symbol, "invalid_quote_geometry", reference_price, spread_bps
        )

    bids = normalize_side_quotes(bids, reference_price, constraints.tick_size)
    asks = normalize_side_quotes(asks, reference_price, constraints.tick_size)

    bids = filter_minimum_notional(bids, constraints.minimum_order_notional)
    asks = filter_minimum_notional(asks, constraints.minimum_order_notional)
    if not bids and not asks:
        return _no_quote(
            market_state.symbol, "below_minimum_notional", reference_price, spread_bps
        )

    return QuoteDecision(
        should_quote=True,
        symbol=market_state.symbol,
        reference_price=reference_price,
        spread_bps=spread_bps,
        bids=bids,
        asks=asks,
        reason="quote_generated",
    )

def normalize_side_quotes(
    levels: tuple[QuoteLevel, ...], reference_price: float, tick_size: float
) -> tuple[QuoteLevel, ...]:
    """Quantize and merge one side, summing notionals and renumbering levels."""
    if not levels:
        return ()

    side = levels[0].side

    if any(level.side != side for level in levels):
        raise ValueError("levels must contain only one side")

    merged_notionals = {}

    for level in levels:
        price = quantize_price(level.price, tick_size, side)

        if price in merged_notionals:
            merged_notionals[price] += level.notional
        else:
            merged_notionals[price] = level.notional

    if side == "BID":
        prices = sorted(merged_notionals.keys(), reverse=True)
    else:
        prices = sorted(merged_notionals.keys())

    normalized_levels = []

    for level_number, price in enumerate(prices, start=1):
        notional = merged_notionals[price]
        distance_bps = abs(price - reference_price) * 10000 / reference_price
        if not math.isfinite(distance_bps):
            distance_bps = abs(price - reference_price) / reference_price * 10000  # overflow near float max only

        normalized_level = QuoteLevel(
            side=side,
            level=level_number,
            price=price,
            notional=notional,
            distance_bps=distance_bps,
        )

        normalized_levels.append(normalized_level)

    return tuple(normalized_levels)


def filter_minimum_notional(
    levels: tuple[QuoteLevel, ...], minimum_order_notional: float
) -> tuple[QuoteLevel, ...]:
    """Drop undersized levels and renumber survivors without redistributing notional."""
    valid_levels = []

    for level in levels:
        if level.notional >= minimum_order_notional:
            valid_levels.append(level)

    filtered_levels = []

    for level_number, level in enumerate(valid_levels, start=1):
        filtered_level = QuoteLevel(
            side=level.side,
            level=level_number,
            price=level.price,
            notional=level.notional,
            distance_bps=level.distance_bps,
        )

        filtered_levels.append(filtered_level)

    return tuple(filtered_levels)


def has_invalid_quantized_geometry(
    levels: tuple[QuoteLevel, ...], tick_size: float, reference_price: float | None = None
) -> bool:
    """Check prices before normalization can construct invalid QuoteLevel objects.

    With a reference price, a level quantized onto or through it (zero distance, e.g. a vanishing k) is invalid.
    """
    for level in levels:
        price = quantize_price(level.price, tick_size, level.side)

        if not math.isfinite(price) or price <= 0:
            return True
        if reference_price is not None and (
            (level.side == "BID" and price >= reference_price)
            or (level.side == "ASK" and price <= reference_price)
        ):
            return True

    return False


def apply_inventory_adjustment(config: QuoteConfig, inventory: InventoryState, inventory_config: InventoryConfig, reference_price: float, executable_capacity: ExecutableCapacity | None = None) -> QuoteConfig:
    """Cap physical targets separately; total balances still drive ratios and skew."""
    bid_capacity, ask_capacity = calculate_inventory_capacities(inventory, reference_price, executable_capacity)

    effective_bid_target, effective_ask_target = cap_target_notionals(config.bid_target_notional, config.ask_target_notional, bid_capacity, ask_capacity)

    base_ratio = calculate_base_ratio(inventory, reference_price)

    if base_ratio is not None:
        effective_bid_target, effective_ask_target = apply_inventory_ratio_limits(effective_bid_target, effective_ask_target, base_ratio, inventory_config.min_base_ratio, inventory_config.max_base_ratio)


    adjusted_k = calculate_inventory_adjusted_k_from_state(
        inventory,
        reference_price,
        config.bid_k,
        config.ask_k,
        inventory_config,
    )

    if adjusted_k is None:
        bid_k_eff = config.bid_k
        ask_k_eff = config.ask_k
    else:
        bid_k_eff, ask_k_eff = adjusted_k

    return replace(
    config,
    bid_k=bid_k_eff,
    ask_k=ask_k_eff,
    bid_target_notional=effective_bid_target,
    ask_target_notional=effective_ask_target,
)


def apply_volatility_adjustment(config: QuoteConfig, volatility_bps: float, spread_bps: float, volatility_config: VolatilityConfig) -> QuoteConfig:
    bid_k_eff, ask_k_eff = calculate_volatility_adjusted_k_from_market(
        volatility_bps,
        spread_bps,
        config.bid_k,
        config.ask_k,
        volatility_config,
    )

    return replace(config, bid_k=bid_k_eff, ask_k=ask_k_eff)