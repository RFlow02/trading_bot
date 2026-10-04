from dataclasses import dataclass
from decimal import Decimal, localcontext

from common.numbers import is_finite_number
from common.quantities import add_quantities, to_decimal

from pair_selection.selector_files.pair_metrics_updated import (
    markout_bps,
    median_value,
    percentile,
    post_fill_move_bps,
    spread_bps,
    negative_ratio,
)

from research.research_files.simulation_observations import (
    SimulationObservations,
    SimulationStepObservation,
)

@dataclass(frozen=True)
class DistributionSummary:
    count: int
    mean: float | None
    p05: float | None
    p25: float | None
    p50: float | None
    p75: float | None
    p95: float | None

@dataclass(frozen=True)
class OrderFillSummary:
    placed_orders: int
    orders_with_fill: int
    fully_filled_orders: int
    partially_filled_orders: int
    unfilled_orders: int

    order_fill_ratio: float | None
    quantity_fill_ratio: float | None

@dataclass(frozen=True)
class AdverseSelectionSummary:
    distribution: DistributionSummary
    adverse_ratio: float | None


@dataclass(frozen=True)
class InventoryExposureSample:
    """Research proxy using post-feedback balances and the decision snapshot mark."""

    sequence: int
    symbol: str
    base_quantity: Decimal
    quote_quantity: Decimal
    midpoint: Decimal
    inventory_value_quote: Decimal
    marked_equity_quote: Decimal
    inventory_fraction: Decimal | None


@dataclass(frozen=True)
class InventorySummary:
    """Step-weighted inventory proxy; irregular durations do not receive time weights."""

    samples: tuple[InventoryExposureSample, ...]
    base_inventory_distribution: DistributionSummary
    inventory_fraction_distribution: DistributionSummary
    max_inventory_value_quote: Decimal | None
    max_inventory_fraction: Decimal | None
    mean_inventory_fraction: Decimal | None
    final_inventory_state: SimulationStepObservation | None


@dataclass(frozen=True)
class HorizonCoverageSummary:
    eligible_fills: int
    sampled_fills: int
    coverage_ratio: float | None


def inventory_exposure_samples(
    observations: SimulationObservations,
) -> tuple[InventoryExposureSample, ...]:
    """Research proxy: mark post-feedback balances at the decision snapshot midpoint.

    Balances are end-of-step accounting values, while the midpoint belongs to
    the market snapshot used for that step's decision. This is not a true
    end-of-step market mark. Analytics cover one symbol without freshness policy.
    Monetary arithmetic uses Decimal without rounding products or equity sums.
    Fractions use the caller's Decimal precision; zero equity gives None.
    Fees and realized P&L already affect the balances and are not applied again.
    Steps remain in simulation order; no local/exchange clock comparison is used.
    """
    samples = []
    symbol = None
    previous_sequence = 0

    for step in observations.steps:
        if not isinstance(step, SimulationStepObservation):
            raise ValueError("inventory steps must be SimulationStepObservation values")
        if type(step.sequence) is not int or step.sequence <= previous_sequence:
            raise ValueError("inventory step sequences must be positive and increasing")
        if not isinstance(step.symbol, str) or not step.symbol.strip():
            raise ValueError("inventory symbol must be a non-empty string")
        if symbol is not None and step.symbol != symbol:
            raise ValueError("inventory analytics require a single symbol")
        if (
            not is_finite_number(step.best_bid)
            or not is_finite_number(step.best_ask)
            or step.best_bid <= 0
            or step.best_ask <= 0
            or step.best_bid > step.best_ask
        ):
            raise ValueError("inventory midpoint requires finite positive uncrossed quotes")
        for name, quantity in (
            ("base_quantity", step.base_quantity),
            ("quote_quantity", step.quote_quantity),
        ):
            if (
                not isinstance(quantity, Decimal)
                or not quantity.is_finite()
                or quantity < 0
            ):
                raise ValueError(f"{name} must be a finite non-negative Decimal")

        bid, ask = to_decimal(step.best_bid), to_decimal(step.best_ask)
        with localcontext() as context:
            fraction_precision = context.prec
            # Allow exact price alignment and multiplication before computing ratios.
            context.prec = max(
                context.prec,
                max(bid.adjusted(), ask.adjusted())
                - min(bid.as_tuple().exponent, ask.as_tuple().exponent) + 2,
            )
            midpoint = (bid + ask) / Decimal("2")
            context.prec = max(
                context.prec,
                len(step.base_quantity.as_tuple().digits)
                + len(midpoint.as_tuple().digits),
            )
            inventory_value = step.base_quantity * midpoint
            equity = add_quantities(step.quote_quantity, inventory_value)
            context.prec = fraction_precision
            fraction = inventory_value / equity if equity > 0 else None

        samples.append(
            InventoryExposureSample(
                sequence=step.sequence,
                symbol=step.symbol,
                base_quantity=step.base_quantity,
                quote_quantity=step.quote_quantity,
                midpoint=midpoint,
                inventory_value_quote=inventory_value,
                marked_equity_quote=equity,
                inventory_fraction=fraction,
            )
        )
        symbol = step.symbol
        previous_sequence = step.sequence

    return tuple(samples)


def _summarize_decimal_distribution(
    values: tuple[Decimal, ...],
) -> DistributionSummary:
    float_values = tuple(float(value) for value in values)
    if any(
        not is_finite_number(converted) or (value != 0 and converted == 0)
        for value, converted in zip(values, float_values)
    ):
        raise ValueError("inventory distribution cannot be represented by finite floats")
    summary = summarize_distribution(float_values)
    if any(
        value is not None and not is_finite_number(value)
        for value in (
            summary.mean, summary.p05, summary.p25, summary.p50, summary.p75, summary.p95
        )
    ):
        raise ValueError("inventory distribution cannot be represented by finite floats")
    return summary


def summarize_inventory(
    observations: SimulationObservations,
) -> InventorySummary:
    """Summarize equally weighted proxy marks; omit only zero-equity fractions.

    Distributions are step-weighted, not time-weighted, even for irregular step
    durations. The mark pairs post-feedback balances with the decision midpoint,
    rather than a true end-of-step market snapshot.
    Existing float distribution helpers supply the percentiles. Decimal samples,
    maxima and mean fraction are retained; the final state is the last immutable
    step observation. Empty input has empty distributions and no final state.
    """
    samples = inventory_exposure_samples(observations)
    fractions = tuple(
        sample.inventory_fraction
        for sample in samples
        if sample.inventory_fraction is not None
    )
    total_fraction = Decimal("0")
    for fraction in fractions:
        total_fraction = add_quantities(total_fraction, fraction)
    with localcontext():
        mean_fraction = total_fraction / Decimal(len(fractions)) if fractions else None
    return InventorySummary(
        samples=samples,
        base_inventory_distribution=_summarize_decimal_distribution(
            tuple(sample.base_quantity for sample in samples)
        ),
        inventory_fraction_distribution=_summarize_decimal_distribution(fractions),
        max_inventory_value_quote=max(
            (sample.inventory_value_quote for sample in samples), default=None
        ),
        max_inventory_fraction=max(fractions, default=None),
        mean_inventory_fraction=mean_fraction,
        final_inventory_state=observations.steps[-1] if observations.steps else None,
    )


def summarize_distribution(
    values: tuple[float, ...],
) -> DistributionSummary:
    if not values:
        return DistributionSummary(
            count=0,
            mean=None,
            p05=None,
            p25=None,
            p50=None,
            p75=None,
            p95=None,
        )

    return DistributionSummary(
        count=len(values),
        mean=sum(values) / len(values),
        p05=percentile(values, 0.05),
        p25=percentile(values, 0.25),
        p50=median_value(values),
        p75=percentile(values, 0.75),
        p95=percentile(values, 0.95),
    )

def market_spread_samples(
    observations: SimulationObservations,
) -> tuple[float, ...]:
    samples = []

    for step in observations.steps:
        value = spread_bps(
            step.best_bid,
            step.best_ask,
        )

        if value is not None:
            samples.append(value)

    return tuple(samples)

def strategy_spread_samples(
    observations: SimulationObservations,
) -> tuple[float, ...]:
    samples = []

    for step in observations.steps:
        if not step.quote_bid_prices or not step.quote_ask_prices:
            continue

        best_our_bid = max(step.quote_bid_prices)
        best_our_ask = min(step.quote_ask_prices)

        value = spread_bps(
            best_our_bid,
            best_our_ask,
        )

        if value is not None:
            samples.append(value)

    return tuple(samples)


def summarize_horizon_coverage(
    observations: SimulationObservations,
    samples: dict[str, dict[int, tuple[float, ...]]],
) -> dict[str, dict[int, HorizonCoverageSummary]]:
    """Count existing samples against all applied fills for each side and horizon.

    Missing future mids or entry mids still contribute to the denominator.
    No midpoint matching or clock conversion is performed here.
    """
    eligible_by_side = {"BID": 0, "ASK": 0}
    for fill in observations.fills:
        eligible_by_side[fill.side] += 1

    coverage = {}
    for side, side_samples in samples.items():
        eligible_fills = eligible_by_side[side]
        side_coverage = {}
        for horizon_ms, values in side_samples.items():
            sampled_fills = len(values)
            if sampled_fills > eligible_fills:
                raise ValueError("sampled fills cannot exceed eligible fills")
            side_coverage[horizon_ms] = HorizonCoverageSummary(
                eligible_fills=eligible_fills,
                sampled_fills=sampled_fills,
                coverage_ratio=sampled_fills / eligible_fills if eligible_fills else None,
            )
        coverage[side] = side_coverage
    return coverage


def markout_samples_by_horizon(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
) -> dict[str, dict[int, tuple[float, ...]]]:
    mid_samples = [
        (
            step.ticker_timestamp_ms,
            (step.best_bid + step.best_ask) / 2,
        )
        for step in observations.steps
    ]

    samples = {
        "BID": {horizon_ms: [] for horizon_ms in horizons_ms},
        "ASK": {horizon_ms: [] for horizon_ms in horizons_ms},
    }

    for fill in observations.fills:
        for horizon_ms in horizons_ms:
            target_ms = fill.exchange_timestamp_ms + horizon_ms

            for timestamp_ms, future_mid in mid_samples:
                if timestamp_ms < target_ms:
                    continue

                lag_ms = timestamp_ms - target_ms

                if lag_ms > max_lag_ms:
                    break

                value = markout_bps(
                    fill.fill_price,
                    future_mid,
                    fill.side,
                )

                if value is not None:
                    samples[fill.side][horizon_ms].append(value)

                break

    return {
        side: {
            horizon_ms: tuple(values)
            for horizon_ms, values in side_samples.items()
        }
        for side, side_samples in samples.items()
    }

def summarize_markouts_by_horizon(
    samples: dict[str, dict[int, tuple[float, ...]]],
) -> dict[str, dict[int, DistributionSummary]]:
    return {
        side: {
            horizon_ms: summarize_distribution(values)
            for horizon_ms, values in side_samples.items()
        }
        for side, side_samples in samples.items()
    }

def markout_profile(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
) -> dict[str, dict[int, DistributionSummary]]:
    samples = markout_samples_by_horizon(
        observations=observations,
        horizons_ms=horizons_ms,
        max_lag_ms=max_lag_ms,
    )

    return summarize_markouts_by_horizon(samples)


def markout_coverage_profile(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
) -> dict[str, dict[int, HorizonCoverageSummary]]:
    """Expose total-markout coverage without changing the existing matching rule."""
    samples = markout_samples_by_horizon(
        observations=observations,
        horizons_ms=horizons_ms,
        max_lag_ms=max_lag_ms,
    )
    return summarize_horizon_coverage(observations, samples)


def _entry_mid_for_fill(
    observations: SimulationObservations,
    fill_timestamp_ms: int,
    max_entry_age_ms: int = 250,
) -> float | None:
    entry_mid = None
    entry_timestamp_ms = None

    for step in observations.steps:
        timestamp_ms = step.ticker_timestamp_ms

        # Entry mid must be strictly before the fill.
        if timestamp_ms >= fill_timestamp_ms:
            continue

        if (
            entry_timestamp_ms is None
            or timestamp_ms > entry_timestamp_ms
        ):
            entry_timestamp_ms = timestamp_ms
            entry_mid = (step.best_bid + step.best_ask) / 2

    if entry_timestamp_ms is None:
        return None

    if fill_timestamp_ms - entry_timestamp_ms > max_entry_age_ms:
        return None

    return entry_mid

def post_fill_move_samples_by_horizon(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
    max_entry_age_ms: int = 250,
) -> dict[str, dict[int, tuple[float, ...]]]:
    mid_samples = [
        (
            step.ticker_timestamp_ms,
            (step.best_bid + step.best_ask) / 2,
        )
        for step in observations.steps
    ]

    samples = {
        "BID": {horizon_ms: [] for horizon_ms in horizons_ms},
        "ASK": {horizon_ms: [] for horizon_ms in horizons_ms},
    }

    for fill in observations.fills:
        entry_mid = _entry_mid_for_fill(
            observations=observations,
            fill_timestamp_ms=fill.exchange_timestamp_ms,
            max_entry_age_ms=max_entry_age_ms,
        )

        if entry_mid is None:
            continue

        for horizon_ms in horizons_ms:
            target_ms = fill.exchange_timestamp_ms + horizon_ms

            for timestamp_ms, future_mid in mid_samples:
                if timestamp_ms < target_ms:
                    continue

                lag_ms = timestamp_ms - target_ms

                if lag_ms > max_lag_ms:
                    break

                value = post_fill_move_bps(
                    fill_price=fill.fill_price,
                    entry_mid=entry_mid,
                    future_mid=future_mid,
                    side=fill.side,
                )

                if value is not None:
                    samples[fill.side][horizon_ms].append(value)

                break

    return {
        side: {
            horizon_ms: tuple(values)
            for horizon_ms, values in side_samples.items()
        }
        for side, side_samples in samples.items()
    }

def post_fill_move_profile(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
    max_entry_age_ms: int = 250,
) -> dict[str, dict[int, DistributionSummary]]:
    samples = post_fill_move_samples_by_horizon(
        observations=observations,
        horizons_ms=horizons_ms,
        max_lag_ms=max_lag_ms,
        max_entry_age_ms=max_entry_age_ms,
    )

    return summarize_markouts_by_horizon(samples)


def post_fill_move_coverage_profile(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
    max_entry_age_ms: int = 250,
) -> dict[str, dict[int, HorizonCoverageSummary]]:
    """Coverage shared by post-fill movement and adverse-selection samples.

    All applied fills remain eligible, including those missing a valid entry mid.
    """
    samples = post_fill_move_samples_by_horizon(
        observations=observations,
        horizons_ms=horizons_ms,
        max_lag_ms=max_lag_ms,
        max_entry_age_ms=max_entry_age_ms,
    )
    return summarize_horizon_coverage(observations, samples)


def summarize_adverse_selection(
    values: tuple[float, ...],
) -> AdverseSelectionSummary:
    return AdverseSelectionSummary(
        distribution=summarize_distribution(values),
        adverse_ratio=negative_ratio(values),
    )

def adverse_selection_profile(
    observations: SimulationObservations,
    horizons_ms: tuple[int, ...] = (100, 500, 1000, 5000),
    max_lag_ms: int = 250,
    max_entry_age_ms: int = 250,
) -> dict[str, dict[int, AdverseSelectionSummary]]:
    samples = post_fill_move_samples_by_horizon(
        observations=observations,
        horizons_ms=horizons_ms,
        max_lag_ms=max_lag_ms,
        max_entry_age_ms=max_entry_age_ms,
    )

    return {
        side: {
            horizon_ms: summarize_adverse_selection(values)
            for horizon_ms, values in side_samples.items()
        }
        for side, side_samples in samples.items()
    }

def summarize_order_fills(
    observations: SimulationObservations,
) -> OrderFillSummary:
    """Measure fills only when each fill has one unambiguous originating PLACE."""
    placed_orders = observations.placed_orders
    placed_by_id = {}
    for order in placed_orders:
        if order.client_order_id in placed_by_id:
            raise ValueError(f"duplicate placed client_order_id: {order.client_order_id}")
        if not is_finite_number(order.original_quantity) or order.original_quantity <= 0:
            raise ValueError("original_quantity must be finite and positive")
        placed_by_id[order.client_order_id] = order

    filled_by_order: dict[str, Decimal] = {}
    seen_fill_ids = set()
    for fill in observations.fills:
        order = placed_by_id.get(fill.client_order_id)
        if order is None:
            raise ValueError(
                f"fill refers to an order not present in placed_orders: {fill.client_order_id}"
            )
        if fill.symbol != order.symbol or fill.side != order.side:
            raise ValueError("fill symbol and side must match its placed order")
        if fill.fill_id in seen_fill_ids:
            raise ValueError(f"duplicate applied fill_id: {fill.fill_id}")
        if not is_finite_number(fill.fill_quantity) or fill.fill_quantity <= 0:
            raise ValueError("fill_quantity must be finite and positive")
        seen_fill_ids.add(fill.fill_id)
        filled_by_order[fill.client_order_id] = add_quantities(
            filled_by_order.get(fill.client_order_id, Decimal("0")),
            to_decimal(fill.fill_quantity),
        )

    if not placed_orders:
        return OrderFillSummary(
            placed_orders=0,
            orders_with_fill=0,
            fully_filled_orders=0,
            partially_filled_orders=0,
            unfilled_orders=0,
            order_fill_ratio=None,
            quantity_fill_ratio=None,
        )

    orders_with_fill = 0
    fully_filled_orders = 0
    partially_filled_orders = 0

    total_placed_quantity = Decimal("0")
    total_filled_quantity = Decimal("0")

    for order in placed_orders:
        original_quantity = to_decimal(order.original_quantity)

        filled_quantity = filled_by_order.get(
            order.client_order_id,
            Decimal("0"),
        )

        total_placed_quantity = add_quantities(total_placed_quantity, original_quantity)
        total_filled_quantity = add_quantities(total_filled_quantity, filled_quantity)

        if filled_quantity <= 0:
            continue

        orders_with_fill += 1

        if filled_quantity > original_quantity:
            raise ValueError(
                f"filled quantity exceeds original quantity "
                f"for order {order.client_order_id}"
            )
        if filled_quantity == original_quantity:
            fully_filled_orders += 1
        else:
            partially_filled_orders += 1


    unfilled_orders = (
        len(placed_orders) - orders_with_fill
    )

    order_fill_ratio = (
        orders_with_fill / len(placed_orders)
    )

    quantity_fill_ratio = (
        float(
            total_filled_quantity
            / total_placed_quantity
        )
        if total_placed_quantity > 0
        else None
    )

    return OrderFillSummary(
        placed_orders=len(placed_orders),
        orders_with_fill=orders_with_fill,
        fully_filled_orders=fully_filled_orders,
        partially_filled_orders=partially_filled_orders,
        unfilled_orders=unfilled_orders,
        order_fill_ratio=order_fill_ratio,
        quantity_fill_ratio=quantity_fill_ratio,
    )
