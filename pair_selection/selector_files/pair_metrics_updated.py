"""Neutral market measurements, independent of exchange/network integrations.

Times are seconds; prices, quantities and notionals must use consistent units.
Distribution inputs must contain finite numbers (not missing observations).
Undefined scalar/summary metrics return None; sequence builders return empty
lists when no observations are available. These conventions preserve the API.
Flow metrics are diagnostics, not classifiers or market-selection rankings.
"""

from __future__ import annotations

from collections.abc import Sequence

import math


def _is_finite(value: float | None) -> bool:
    """Check scalar availability and finiteness without coercing strings."""
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


# Spread metrics


def spread_bps(bid: float | None, ask: float | None) -> float | None:
    """Return the quoted spread divided by mid, in bps; invalid quotes return None."""
    if (
        not _is_finite(bid)
        or not _is_finite(ask)
        or bid <= 0
        or (ask <= 0)
        or (ask < bid)
    ):
        return None
    mid_price = (bid + ask) / 2
    spread = ask - bid
    spread_in_bps = spread * 10000 / mid_price
    return spread_in_bps


def median_value(values: Sequence[float] | None) -> float | None:
    """Return the median of finite numeric values, or None for an empty input."""
    if not values:
        return None
    ordered_values = sorted(values)
    n = len(ordered_values)
    if n % 2 != 0:
        median = ordered_values[n // 2]
    else:
        median = (ordered_values[n // 2 - 1] + ordered_values[n // 2]) / 2
    return median


def percentile(values: Sequence[float] | None, p: float) -> float | None:
    """Linearly interpolate finite values at p in [0, 1]; empty/invalid p returns None."""
    if not values:
        return None
    if not _is_finite(p) or not 0 <= p <= 1:
        return None
    ordered_values = sorted(values)
    n = len(ordered_values)
    index = p * (n - 1)
    lower_index = int(index)
    upper_index = min(lower_index + 1, n - 1)
    weight = index - lower_index
    lower_value = ordered_values[lower_index]
    upper_value = ordered_values[upper_index]
    percentile_value = lower_value + weight * (upper_value - lower_value)
    return percentile_value


def spread_profile(values: Sequence[float] | None):
    """Summarize finite spread observations in bps; empty input returns None."""
    if not values:
        return None
    profile = {
        "count": len(values),
        "p25_bps": percentile(values, 0.25),
        "p50_bps": median_value(values),
        "p75_bps": percentile(values, 0.75),
        "p90_bps": percentile(values, 0.9),
    }
    return profile


def time_weighted_mean(
    samples: Sequence[tuple[float, float | None]], max_gap_seconds: float | None = None
) -> float | None:
    """Return the duration-weighted mean of (seconds, value) samples, or None."""
    intervals = weighted_intervals(samples, max_gap_seconds)
    if not intervals:
        return None
    weighted_sum = 0
    total_time = 0
    for value, duration in intervals:
        weighted_sum += value * duration
        total_time += duration
    return weighted_sum / total_time


def weighted_intervals(
    samples: Sequence[tuple[float, float | None]], max_gap_seconds: float | None = None
) -> list[tuple[float, float]]:
    """Return (value, duration) pairs, holding each sample until the next.

    Skip missing/nonfinite values, nonpositive or nonfinite time deltas, and
    intervals exceeding max_gap_seconds. Do not sort or bridge skipped intervals.
    The final sample has no duration; timestamps should be chronological."""
    intervals = []
    for i in range(len(samples) - 1):
        current_time, current_value = samples[i]
        next_time, _ = samples[i + 1]
        delta_t = next_time - current_time
        if not _is_finite(current_value) or not _is_finite(delta_t) or delta_t <= 0:
            continue
        if max_gap_seconds is not None and delta_t > max_gap_seconds:
            continue
        intervals.append((current_value, delta_t))
    return intervals


def time_weighted_percentile(
    samples: Sequence[tuple[float, float | None]],
    p: float,
    max_gap_seconds: float | None = None,
) -> float | None:
    """Return the stepwise duration-weighted quantile at p in [0, 1], or None."""
    intervals = weighted_intervals(samples, max_gap_seconds)
    if not _is_finite(p) or not 0 <= p <= 1:
        return None
    if not intervals:
        return None
    ordered_intervals = sorted(intervals)
    total_time = 0
    for value, duration in ordered_intervals:
        total_time += duration
    target_time = p * total_time
    cumulative_time = 0
    for value, duration in ordered_intervals:
        cumulative_time += duration
        if cumulative_time >= target_time:
            return value


def spread_persistence(
    samples: Sequence[tuple[float, float | None]],
    min_spread_bps: float,
    max_gap_seconds: float | None = None,
) -> float | None:
    """Return the fraction of valid sampled time at or above min_spread_bps, or None."""
    intervals = weighted_intervals(samples, max_gap_seconds)
    if not intervals:
        return None
    time_valid = 0
    time_above = 0
    for value, duration in intervals:
        time_valid += duration
        if value >= min_spread_bps:
            time_above += duration
    if time_valid == 0:
        return None
    return time_above / time_valid


def time_weighted_spread_profile(
    samples: Sequence[tuple[float, float | None]],
    min_spread_bps: float | None = None,
    max_gap_seconds: float | None = None,
):
    """Summarize spread samples in bps using valid interval durations, or return None."""
    intervals = weighted_intervals(samples, max_gap_seconds)
    if not intervals:
        return None
    valid_time = 0
    for value, duration in intervals:
        valid_time += duration
    if min_spread_bps is not None:
        persistence = spread_persistence(samples, min_spread_bps, max_gap_seconds)
    else:
        persistence = None
    profile = {
        "valid_time_seconds": valid_time,
        "time_weighted_mean_bps": time_weighted_mean(samples, max_gap_seconds),
        "p25_time_weighted_bps": time_weighted_percentile(
            samples, 0.25, max_gap_seconds
        ),
        "p50_time_weighted_bps": time_weighted_percentile(
            samples, 0.5, max_gap_seconds
        ),
        "p75_time_weighted_bps": time_weighted_percentile(
            samples, 0.75, max_gap_seconds
        ),
        "p90_time_weighted_bps": time_weighted_percentile(
            samples, 0.9, max_gap_seconds
        ),
        "min_spread_threshold_bps": min_spread_bps,
        "spread_persistence_ratio": persistence,
    }
    return profile


# Frequency and cycle metrics


def frequency_profiles(
    eligible_time_seconds: float,
    started_cycles: int,
    completed_cycles: int,
    ask_to_bid_cycles: int,
    bid_to_ask_cycles: int,
    cycle_durations: Sequence[float] | None,
    timed_out_cycles: int,
):
    """Summarize supplied cycle counts and durations; rates use completed cycles.

    Counts must be mutually consistent and durations in seconds. No eligible
    time gives None rates; no started cycles gives a None completion ratio."""
    eligible_hours = eligible_time_seconds / 3600
    open_cycles = started_cycles - timed_out_cycles - completed_cycles
    if eligible_hours > 0:
        cycles_per_hour = completed_cycles / eligible_hours
        bid_to_ask_per_hour = bid_to_ask_cycles / eligible_hours
        ask_to_bid_per_hour = ask_to_bid_cycles / eligible_hours
    else:
        cycles_per_hour = None
        bid_to_ask_per_hour = None
        ask_to_bid_per_hour = None
    if started_cycles > 0:
        completion_ratio = completed_cycles / started_cycles
    else:
        completion_ratio = None
    median_cycle_seconds = median_value(cycle_durations)
    p90_cycle_seconds = percentile(cycle_durations, 0.9)
    profile = {
        "eligible_time_seconds": eligible_time_seconds,
        "started_cycles": started_cycles,
        "open_cycles": open_cycles,
        "completed_cycles": completed_cycles,
        "timed_out_cycles": timed_out_cycles,
        "ask_to_bid_cycles": ask_to_bid_cycles,
        "bid_to_ask_cycles": bid_to_ask_cycles,
        "bid_to_ask_cycles_per_hour": bid_to_ask_per_hour,
        "ask_to_bid_cycles_per_hour": ask_to_bid_per_hour,
        "cycles_per_hour": cycles_per_hour,
        "completion_ratio": completion_ratio,
        "median_cycle_seconds": median_cycle_seconds,
        "p90_cycle_seconds": p90_cycle_seconds,
    }
    return profile


def probe_prices(mid_price: float, distance_bps: float) -> tuple[float, float]:
    """Return symmetric bid/ask probes around a positive finite mid.

    Require finite 0 <= distance_bps < 10000 so both probes stay positive;
    invalid parameters raise ValueError."""
    if not _is_finite(mid_price) or mid_price <= 0:
        raise ValueError("mid_price must be positive and finite")
    if not _is_finite(distance_bps) or not 0 <= distance_bps < 10000:
        raise ValueError("distance_bps must be finite and in [0, 10000)")
    distance = distance_bps / 10000
    bid_probe = mid_price * (1 - distance)
    ask_probe = mid_price * (1 + distance)
    return (bid_probe, ask_probe)


def detect_cycles_dynamic(
    events: Sequence[tuple[float, float, str, float]],
    distance_bps: float,
    max_cycle_seconds: float,
):
    """Count completed cycles in (seconds, price, BUY/SELL, mid) events.

    Probes follow mid while WAITING and freeze at entry. Timeout is strictly
    greater than max_cycle_seconds; that event may start a new cycle. Open
    cycles at the end stay open. Events must be chronological (ties allowed),
    with finite timestamps and positive finite prices; invalid input raises
    ValueError. Mid is used for probes only while WAITING."""
    probe_prices(1.0, distance_bps)
    if not _is_finite(max_cycle_seconds) or max_cycle_seconds < 0:
        raise ValueError("max_cycle_seconds must be finite and nonnegative")
    previous_time = None
    state = "WAITING"
    started_cycles = 0
    completed_cycles = 0
    timed_out_cycles = 0
    bid_to_ask_cycles = 0
    ask_to_bid_cycles = 0
    cycle_durations = []
    entry_time = None
    active_bid_probe = None
    active_ask_probe = None
    for timestamp, price, side, mid_price in events:
        if not _is_finite(timestamp) or (
            previous_time is not None and timestamp < previous_time
        ):
            raise ValueError("event timestamps must be finite and nondecreasing")
        if (
            not _is_finite(price)
            or price <= 0
            or (not _is_finite(mid_price))
            or (mid_price <= 0)
        ):
            raise ValueError("event prices and mids must be positive and finite")
        if side not in ("BUY", "SELL"):
            raise ValueError("event side must be BUY or SELL")
        previous_time = timestamp
        if state != "WAITING" and timestamp - entry_time > max_cycle_seconds:
            timed_out_cycles += 1
            state = "WAITING"
            entry_time = None
            active_bid_probe = None
            active_ask_probe = None
        if state == "WAITING":
            current_bid_probe, current_ask_probe = probe_prices(mid_price, distance_bps)
            if side == "SELL" and price <= current_bid_probe:
                state = "BID_HIT"
                started_cycles += 1
                entry_time = timestamp
                active_bid_probe = current_bid_probe
                active_ask_probe = current_ask_probe
            elif side == "BUY" and price >= current_ask_probe:
                state = "ASK_HIT"
                started_cycles += 1
                entry_time = timestamp
                active_bid_probe = current_bid_probe
                active_ask_probe = current_ask_probe
        if state == "BID_HIT" and side == "BUY" and (price >= active_ask_probe):
            completed_cycles += 1
            bid_to_ask_cycles += 1
            cycle_durations.append(timestamp - entry_time)
            state = "WAITING"
            entry_time = None
            active_bid_probe = None
            active_ask_probe = None
        elif state == "ASK_HIT" and side == "SELL" and (price <= active_bid_probe):
            completed_cycles += 1
            ask_to_bid_cycles += 1
            cycle_durations.append(timestamp - entry_time)
            state = "WAITING"
            entry_time = None
            active_bid_probe = None
            active_ask_probe = None
    return {
        "started_cycles": started_cycles,
        "completed_cycles": completed_cycles,
        "timed_out_cycles": timed_out_cycles,
        "bid_to_ask_cycles": bid_to_ask_cycles,
        "ask_to_bid_cycles": ask_to_bid_cycles,
        "cycle_durations": cycle_durations,
    }


def frequency_by_distance_dynamic(
    events: Sequence[tuple[float, float, str, float]],
    distances_bps: Sequence[float],
    max_cycle_seconds: float,
    eligible_time_seconds: float,
):
    """Return cycle profiles keyed by probe distance; events must be a reusable sequence."""
    results = {}
    for distance_bps in distances_bps:
        cycles = detect_cycles_dynamic(events, distance_bps, max_cycle_seconds)
        profile = frequency_profiles(
            eligible_time_seconds=eligible_time_seconds,
            started_cycles=cycles["started_cycles"],
            completed_cycles=cycles["completed_cycles"],
            timed_out_cycles=cycles["timed_out_cycles"],
            ask_to_bid_cycles=cycles["ask_to_bid_cycles"],
            bid_to_ask_cycles=cycles["bid_to_ask_cycles"],
            cycle_durations=cycles["cycle_durations"],
        )
        results[distance_bps] = profile
    return results


# Depth and fillability metrics


def estimated_fill_time(
    queue_ahead: float | None, aggressive_flow_per_second: float | None
) -> float | None:
    """Return queue / flow in seconds, or None; queue and flow must use matching units."""
    if (
        not _is_finite(queue_ahead)
        or not _is_finite(aggressive_flow_per_second)
        or queue_ahead < 0
        or (aggressive_flow_per_second <= 0)
    ):
        return None
    fill_time = queue_ahead / aggressive_flow_per_second
    return fill_time


def queue_consumption_rate(
    queue_ahead: float | None, aggressive_flow_per_second: float | None
) -> float | None:
    """Return flow per second / queue, or None for invalid inputs or zero queue."""
    if (
        not _is_finite(queue_ahead)
        or not _is_finite(aggressive_flow_per_second)
        or queue_ahead < 0
        or (aggressive_flow_per_second < 0)
    ):
        return None
    if queue_ahead == 0:
        return None
    consumption_rate = aggressive_flow_per_second / queue_ahead
    return consumption_rate


def depth_participation(
    our_order_size: float | None, relevant_depth: float | None
) -> float | None:
    """Return order size / relevant depth in matching units, or None for invalid inputs."""
    if (
        not _is_finite(our_order_size)
        or not _is_finite(relevant_depth)
        or our_order_size < 0
        or (relevant_depth <= 0)
    ):
        return None
    depth_ratio = our_order_size / relevant_depth
    return depth_ratio


def flow_participation(
    our_executed_notional: float | None, market_aggressive_flow: float | None
) -> float | None:
    """Return executed notional / aggressive flow in matching units, or None."""
    if (
        not _is_finite(our_executed_notional)
        or not _is_finite(market_aggressive_flow)
        or our_executed_notional < 0
        or (market_aggressive_flow <= 0)
    ):
        return None
    flow_ratio = our_executed_notional / market_aggressive_flow
    return flow_ratio


def instantaneous_depth_profile(
    queue_ahead: float | None,
    aggressive_flow_per_second: float | None,
    our_order_size: float | None,
    relevant_depth: float | None,
    our_executed_notional: float | None,
    market_aggressive_flow: float | None,
):
    """Combine instantaneous queue, depth and flow ratios; unavailable metrics are None."""
    fill_time = estimated_fill_time(queue_ahead, aggressive_flow_per_second)
    consumption_rate = queue_consumption_rate(queue_ahead, aggressive_flow_per_second)
    depth_ratio = depth_participation(our_order_size, relevant_depth)
    flow_ratio = flow_participation(our_executed_notional, market_aggressive_flow)
    profile = {
        "estimated_fill_time_seconds": fill_time,
        "queue_consumption_rate": consumption_rate,
        "depth_participation_ratio": depth_ratio,
        "flow_participation_ratio": flow_ratio,
    }
    return profile


def depth_persistence(
    samples: Sequence[tuple[float, float | None]],
    min_depth: float,
    max_gap_seconds: float | None = None,
) -> float | None:
    """Return the fraction of valid sampled time at or above min_depth, or None."""
    intervals = weighted_intervals(samples, max_gap_seconds)
    if not intervals:
        return None
    time_valid = 0
    time_above = 0
    for value, duration in intervals:
        time_valid += duration
        if value >= min_depth:
            time_above += duration
    persistence = time_above / time_valid
    return persistence


def replenishment_ratio(
    consumed_depth: float | None, replenished_depth: float | None
) -> float | None:
    """Return replenished / depleted depth, or None if depletion is zero or inputs invalid."""
    if (
        not _is_finite(consumed_depth)
        or not _is_finite(replenished_depth)
        or consumed_depth <= 0
        or (replenished_depth < 0)
    ):
        return None
    replenishment = replenished_depth / consumed_depth
    return replenishment


def depth_changes(
    samples: Sequence[tuple[float, float | None]], max_gap_seconds: float | None = None
):
    """Sum depletion and replenishment between (seconds, depth) snapshots.

    Snapshot differences cannot distinguish aggressive consumption from
    cancellations. Depths should be nonnegative. Skip missing or nonfinite
    depths, nonpositive/
    nonfinite time deltas and excessive gaps; never sort or bridge gaps."""
    total_depleted = 0
    total_replenished = 0
    for i in range(len(samples) - 1):
        current_time, current_depth = samples[i]
        next_time, next_depth = samples[i + 1]
        delta_t = next_time - current_time
        if (
            not _is_finite(current_depth)
            or not _is_finite(next_depth)
            or not _is_finite(delta_t)
            or delta_t <= 0
        ):
            continue
        if max_gap_seconds is not None and delta_t > max_gap_seconds:
            continue
        delta_depth = next_depth - current_depth
        if delta_depth > 0:
            total_replenished += delta_depth
        elif delta_depth < 0:
            total_depleted += -delta_depth
    return {"total_depleted": total_depleted, "total_replenished": total_replenished}


def temporal_depth_profile(
    depth_samples: Sequence[tuple[float, float | None]],
    min_depth: float,
    max_gap_seconds: float | None = None,
):
    """Combine depth persistence and snapshot changes; depths must use matching units."""
    persistence = depth_persistence(depth_samples, min_depth, max_gap_seconds)
    changes = depth_changes(depth_samples, max_gap_seconds)
    replenishment = replenishment_ratio(
        changes["total_depleted"], changes["total_replenished"]
    )
    return {
        "depth_persistence_ratio": persistence,
        "total_depleted_depth": changes["total_depleted"],
        "total_replenished_depth": changes["total_replenished"],
        "replenishment_ratio": replenishment,
    }


def depth_fillability_profile(instantaneous_profile, temporal_profile):
    """Merge instantaneous and temporal profiles; temporal keys take precedence."""
    profile = {**instantaneous_profile, **temporal_profile}
    return profile


# Volatility metrics


def log_return_bps(
    previous_mid: float | None, current_mid: float | None
) -> float | None:
    """Return 10000 * log(current_mid / previous_mid), or None for invalid prices."""
    if (
        not _is_finite(previous_mid)
        or not _is_finite(current_mid)
        or previous_mid <= 0
        or (current_mid <= 0)
    ):
        return None
    r = 10000 * math.log(current_mid / previous_mid)
    return r


def fixed_horizon_returns(
    samples: Sequence[tuple[float, float | None]],
    horizon_seconds: float,
    max_lag_seconds: float = 0.25,
) -> list[float]:
    """Return log returns in bps using the first sample at or after the target horizon.

    For each start sample:
    - target_time = start_time + horizon_seconds
    - use the first chronological sample at or after target_time
    - accept it only if it is no more than max_lag_seconds late

    Samples must be chronological (seconds, mid) pairs.
    No interpolation is applied.
    """

    if (
        not _is_finite(horizon_seconds)
        or horizon_seconds <= 0
    ):
        raise ValueError(
            "horizon_seconds must be positive and finite."
        )

    if (
        not _is_finite(max_lag_seconds)
        or max_lag_seconds < 0
    ):
        raise ValueError(
            "max_lag_seconds must be nonnegative and finite."
        )

    returns = []

    for i in range(len(samples)):
        start_time, start_mid = samples[i]

        target_time = start_time + horizon_seconds

        for j in range(i + 1, len(samples)):
            end_time, end_mid = samples[j]

            if end_time < target_time:
                continue

            lag_seconds = end_time - target_time

            if lag_seconds > max_lag_seconds:
                break

            r = log_return_bps(
                start_mid,
                end_mid,
            )

            if r is not None:
                returns.append(r)

            break

    return returns


def standard_deviation(values: Sequence[float] | None) -> float | None:
    """Return population standard deviation (divisor N) of finite values, or None."""
    if not values:
        return None
    mean = sum(values) / len(values)
    squared_deviations = 0
    for value in values:
        squared_deviations += (value - mean) ** 2
    variance = squared_deviations / len(values)
    sigma = math.sqrt(variance)
    return sigma


def rolling_volatility(values: Sequence[float] | None, window_size: int) -> list[float]:
    """Return population deviations for complete overlapping windows of finite values.

    Empty input or a noninteger, nonpositive or oversized window returns [];
    no partial windows."""
    volatilities = []
    if (
        not values
        or not isinstance(window_size, int)
        or window_size <= 0
        or (window_size > len(values))
    ):
        return volatilities
    for i in range(len(values) - window_size + 1):
        window = values[i : i + window_size]
        sigma = standard_deviation(window)
        volatilities.append(sigma)
    return volatilities


def volatility_profile(volatilities: Sequence[float] | None):
    """Summarize finite volatility values in bps, or None for an empty distribution."""
    if not volatilities:
        return None
    q50 = median_value(volatilities)
    q75 = percentile(volatilities, 0.75)
    q90 = percentile(volatilities, 0.9)
    q95 = percentile(volatilities, 0.95)
    q99 = percentile(volatilities, 0.99)
    if q50 > 0:
        heteroskedasticity_ratio = q90 / q50
    else:
        heteroskedasticity_ratio = None
    return {
        "sigma_q50_bps": q50,
        "sigma_q75_bps": q75,
        "sigma_q90_bps": q90,
        "sigma_q95_bps": q95,
        "sigma_q99_bps": q99,
        "heteroskedasticity_ratio": heteroskedasticity_ratio,
    }


def tail_probability(
    returns: Sequence[float] | None, threshold_bps: float
) -> float | None:
    """Return the fraction of finite returns with abs(return) strictly above threshold_bps."""
    if not returns or not _is_finite(threshold_bps) or threshold_bps < 0:
        return None
    tail_count = 0
    for r in returns:
        if abs(r) > threshold_bps:
            tail_count += 1
    return tail_count / len(returns)


def tail_probability_by_distance(
    returns: Sequence[float] | None, thresholds_bps: Sequence[float]
):
    """Return tail probabilities keyed by each supplied threshold in bps."""
    results = {}
    for threshold_bps in thresholds_bps:
        probability = tail_probability(returns, threshold_bps)
        results[threshold_bps] = probability
    return results


def full_volatility_profile(
    returns: Sequence[float] | None,
    volatilities: Sequence[float] | None,
    thresholds_bps: Sequence[float],
    horizon_seconds: float,
    window_size: int,
):
    """Combine return tails and volatility quantiles with horizon/window metadata.

    Missing returns/volatilities count as zero. An empty volatility distribution
    produces None for each quantile and the heteroskedasticity ratio."""
    distribution = volatility_profile(volatilities)
    if distribution is None:
        distribution = {
            "sigma_q50_bps": None,
            "sigma_q75_bps": None,
            "sigma_q90_bps": None,
            "sigma_q95_bps": None,
            "sigma_q99_bps": None,
            "heteroskedasticity_ratio": None,
        }
    tails = tail_probability_by_distance(returns, thresholds_bps)
    profile = {
        "horizon_seconds": horizon_seconds,
        "rolling_window_size": window_size,
        "return_count": len(returns) if returns is not None else 0,
        "volatility_count": len(volatilities) if volatilities is not None else 0,
        **distribution,
        "tail_probability_by_distance_bps": tails,
    }
    return profile


# Markout and edge retention metrics


def markout_bps(
    fill_price: float | None, future_mid: float | None, side: str
) -> float | None:
    """Return side-specific markout in bps of fill price; favorable is positive on both sides.

    Side must be BID or ASK; invalid side or prices return None."""
    if (
        not _is_finite(fill_price)
        or not _is_finite(future_mid)
        or fill_price <= 0
        or (future_mid <= 0)
    ):
        return None
    if side == "BID":
        markout = (future_mid - fill_price) * (10000 / fill_price)
    elif side == "ASK":
        markout = (fill_price - future_mid) * (10000 / fill_price)
    else:
        return None
    return markout


def markout_curve(
    fill_time: float,
    fill_price: float | None,
    side: str,
    mid_samples: Sequence[tuple[float, float | None]],
    horizon_seconds: Sequence[float],
    max_lag_seconds: float = 0.25,
):
    """Map horizons to markouts using the first sample at or after each target.

    For each horizon:
    - target_time = fill_time + horizon
    - use the first chronological mid sample at or after target_time
    - accept it only if it is no more than max_lag_seconds late

    Missing horizons are omitted.
    Matched invalid prices produce None.
    No interpolation is applied.
    """

    if (
        not _is_finite(max_lag_seconds)
        or max_lag_seconds < 0
    ):
        raise ValueError(
            "max_lag_seconds must be nonnegative and finite."
        )

    results = {}

    for horizon in horizon_seconds:
        if (
            not _is_finite(horizon)
            or horizon < 0
        ):
            raise ValueError(
                "markout horizons must be nonnegative and finite."
            )

        target_time = fill_time + horizon

        for timestamp, future_mid in mid_samples:
            if timestamp < target_time:
                continue

            lag_seconds = (
                timestamp - target_time
            )

            if lag_seconds > max_lag_seconds:
                break

            markout = markout_bps(
                fill_price,
                future_mid,
                side,
            )

            results[horizon] = markout

            break

    return results

def entry_edge_bps(
    fill_price: float | None, entry_mid: float | None, side: str
) -> float | None:
    """Return entry edge relative to fill price in bps, favorable positive for BID and ASK."""
    if (
        not _is_finite(fill_price)
        or not _is_finite(entry_mid)
        or fill_price <= 0
        or (entry_mid <= 0)
    ):
        return None
    if side == "BID":
        edge = (entry_mid - fill_price) * (10000 / fill_price)
    elif side == "ASK":
        edge = (fill_price - entry_mid) * (10000 / fill_price)
    else:
        return None
    return edge


def post_fill_move_bps(fill_price: float | None, entry_mid: float | None, future_mid: float | None, side: str ) -> float | None:
    gross_markout = markout_bps(fill_price, future_mid, side)
    entry_edge = entry_edge_bps(fill_price, entry_mid, side)

    if gross_markout is None or entry_edge is None:
        return None

    post_fill_move = gross_markout - entry_edge

    return post_fill_move



def edge_retention(markout: float | None, entry_edge: float | None) -> float | None:
    """Return markout / entry_edge, or None for missing/nonfinite values or zero edge."""
    if not _is_finite(markout) or not _is_finite(entry_edge) or entry_edge == 0:
        return None
    return markout / entry_edge


def edge_retention_curve(markouts, entry_edge: float | None):
    """Map each supplied markout horizon to its edge retention, retaining None values."""
    results = {}
    for horizon, markout in markouts.items():
        retention = edge_retention(markout, entry_edge)
        results[horizon] = retention
    return results


def negative_ratio(values: Sequence[float] | None) -> float | None:
    """Return the fraction of finite values strictly below zero, or None for empty input."""
    negative_count = 0
    if not values:
        return None
    for value in values:
        if value < 0:
            negative_count += 1
    return negative_count / len(values)


def markout_summary(values: Sequence[float] | None):
    """Summarize finite markouts in bps for one side and horizon; empty input gives None."""
    if not values:
        return None
    return {
        "count": len(values),
        "median_markout_bps": median_value(values),
        "negative_ratio": negative_ratio(values),
    }


def markout_profile_by_horizon(markouts_by_horizon):
    """Summarize each horizon for a single side without pooling horizons."""
    profile = {}
    for horizon, values in markouts_by_horizon.items():
        summary = markout_summary(values)
        profile[horizon] = summary
    return profile


def markout_profile(bid_markouts, ask_markouts):
    """Return separate BID and ASK summaries; favorable markouts are positive on both sides."""
    return {
        "BID": markout_profile_by_horizon(bid_markouts),
        "ASK": markout_profile_by_horizon(ask_markouts),
    }


def retention_summary(values: Sequence[float] | None):
    """Summarize finite retention ratios for one side/horizon, or None for empty input."""
    if not values:
        return None
    return {
        "count": len(values),
        "median_retention": median_value(values),
        "negative_retention_ratio": negative_ratio(values),
    }


def retention_profile_by_horizon(retentions_by_horizon):
    """Summarize retention ratios independently for each supplied horizon."""
    profile = {}
    for horizon, values in retentions_by_horizon.items():
        profile[horizon] = retention_summary(values)
    return profile


def markout_retention_profile(
    bid_markouts, ask_markouts, bid_retentions, ask_retentions
):
    """Combine markout and retention summaries, keeping BID and ASK separate."""
    profile = {
        "BID": {
            "markout": markout_profile_by_horizon(bid_markouts),
            "retention": retention_profile_by_horizon(bid_retentions),
        },
        "ASK": {
            "markout": markout_profile_by_horizon(ask_markouts),
            "retention": retention_profile_by_horizon(ask_retentions),
        },
    }
    return profile


# Flow quality diagnostics


def flow_to_depth_ratio(
    aggressive_flow_notional: float | None, average_relevant_depth: float | None
) -> float | None:
    """Return aggressive notional / average relevant depth in matching units, or None."""
    if (
        not _is_finite(aggressive_flow_notional)
        or not _is_finite(average_relevant_depth)
        or aggressive_flow_notional < 0
        or (average_relevant_depth <= 0)
    ):
        return None
    flow_depth_ratio = aggressive_flow_notional / average_relevant_depth
    return flow_depth_ratio


def price_impact_per_flow(
    mid_change_bps: float | None, aggressive_flow_notional: float | None
) -> float | None:
    """Return absolute mid change in bps / aggressive notional, or None for invalid inputs."""
    if (
        not _is_finite(aggressive_flow_notional)
        or not _is_finite(mid_change_bps)
        or aggressive_flow_notional <= 0
    ):
        return None
    impact = abs(mid_change_bps) / aggressive_flow_notional
    return impact


def signed_flow(buy_flow: float | None, sell_flow: float | None) -> float | None:
    """Return buy minus sell flow in matching units, or None for invalid inputs."""
    if (
        not _is_finite(buy_flow)
        or not _is_finite(sell_flow)
        or buy_flow < 0
        or (sell_flow < 0)
    ):
        return None
    net_flow = buy_flow - sell_flow
    return net_flow


def flow_direction_consistency(observations) -> float | None:
    """Return the sign-agreement fraction, skipping missing/nonfinite and zero observations."""
    consistent = 0
    usable = 0
    for net_flow, mid_change_bps in observations:
        if not _is_finite(net_flow) or not _is_finite(mid_change_bps):
            continue
        if net_flow == 0 or mid_change_bps == 0:
            continue
        usable += 1
        if net_flow > 0 and mid_change_bps > 0 or (net_flow < 0 and mid_change_bps < 0):
            consistent += 1
    if usable == 0:
        return None
    return consistent / usable


def inter_trade_times(timestamps: Sequence[float]) -> list[float]:
    """Return positive finite adjacent timestamp differences in seconds; do not sort."""
    intervals = []
    for i in range(len(timestamps) - 1):
        delta_t = timestamps[i + 1] - timestamps[i]
        if _is_finite(delta_t) and delta_t > 0:
            intervals.append(delta_t)
    return intervals


def inter_trade_time_cv(timestamps: Sequence[float]) -> float | None:
    """Return population standard deviation / mean of valid inter-trade intervals, or None."""
    intervals = inter_trade_times(timestamps)
    if not intervals:
        return None
    mean_interval = sum(intervals) / len(intervals)
    if mean_interval <= 0:
        return None
    sigma_interval = standard_deviation(intervals)
    coefficient_of_variation = sigma_interval / mean_interval
    return coefficient_of_variation


def trade_size_concentration(trade_sizes: Sequence[float]) -> float | None:
    """Return sum of squared size shares, or None for invalid sizes or zero total."""
    if not trade_sizes:
        return None
    if any((not _is_finite(size) or size < 0 for size in trade_sizes)):
        return None
    total_size = sum(trade_sizes)
    if total_size <= 0:
        return None
    concentration = 0
    for size in trade_sizes:
        share = size / total_size
        concentration += math.pow(share, 2)
    return concentration


def side_alternation_ratio(sides: Sequence[str]) -> float | None:
    """Return the fraction of adjacent side labels that differ, or None for fewer than two."""
    transition_count = len(sides) - 1
    if transition_count <= 0:
        return None
    changes = 0
    for i in range(len(sides) - 1):
        if sides[i] != sides[i + 1]:
            changes += 1
    return changes / transition_count


def flow_quality_profile(
    aggressive_flow_notional: float | None,
    average_relevant_depth: float | None,
    mid_change_bps: float | None,
    flow_observations,
    timestamps: Sequence[float],
    trade_sizes: Sequence[float],
    sides: Sequence[str],
):
    """Combine neutral flow diagnostics; these do not classify wash trading or profitability."""
    flow_depth_ratio = flow_to_depth_ratio(
        aggressive_flow_notional, average_relevant_depth
    )
    impact = price_impact_per_flow(mid_change_bps, aggressive_flow_notional)
    direction_consistency = flow_direction_consistency(flow_observations)
    inter_trade_cv = inter_trade_time_cv(timestamps)
    size_concentration = trade_size_concentration(trade_sizes)
    alternation_ratio = side_alternation_ratio(sides)
    return {
        "flow_to_depth_ratio": flow_depth_ratio,
        "price_impact_per_flow": impact,
        "flow_direction_consistency": direction_consistency,
        "inter_trade_time_cv": inter_trade_cv,
        "trade_size_concentration": size_concentration,
        "side_alternation_ratio": alternation_ratio,
    }


def pearson_correlation(samples):
    if len(samples) < 2:
        return None

    signals = [sample[1] for sample in samples]
    returns = [sample[2] for sample in samples]

    mean_signal = sum(signals) / len(signals)
    mean_return = sum(returns) / len(returns)

    numerator = 0.0
    signal_squared_deviation = 0.0
    return_squared_deviation = 0.0

    for signal, future_return in zip(signals, returns):
        signal_deviation = signal - mean_signal
        return_deviation = future_return - mean_return

        numerator += (signal_deviation * return_deviation)
        signal_squared_deviation += signal_deviation ** 2
        return_squared_deviation += return_deviation ** 2

    denominator = math.sqrt(signal_squared_deviation * return_squared_deviation)

    if denominator == 0:
        return None

    return numerator / denominator


def rank_values(values):
    indexed_values = list(enumerate(values))
    indexed_values.sort(key=lambda item: item[1])

    ranks = [0.0] * len(values)

    i = 0

    while i < len(indexed_values):
        current_value = indexed_values[i][1]

        j = i

        while (
            j + 1 < len(indexed_values)
            and indexed_values[j + 1][1] == current_value
        ):
            j += 1

        average_rank = ((i + 1) + (j + 1)) / 2

        for k in range(i, j + 1):
            original_index = indexed_values[k][0]
            ranks[original_index] = average_rank

        i = j + 1

    return ranks


def spearman_correlation(samples):
    if len(samples) < 2:
        return None

    signals = [sample[1] for sample in samples]
    returns = [sample[2] for sample in samples]

    signal_ranks = rank_values(signals)
    return_ranks = rank_values(returns)

    ranked_samples = []

    for sample, signal_rank, return_rank in zip(samples, signal_ranks, return_ranks):
        timestamp = sample[0]

        ranked_samples.append((timestamp, signal_rank, return_rank))

    return pearson_correlation(ranked_samples)


def directional_hit_summary(samples):
    hits = 0
    usable = 0

    for sample in samples:
        signal = sample[1]
        future_return = sample[2]

        if signal == 0 or future_return == 0:
            continue

        usable += 1

        if (
            (signal > 0 and future_return > 0)
            or (signal < 0 and future_return < 0)
        ):
            hits += 1

    if usable == 0:
        hit_rate = None
    else:
        hit_rate = hits / usable

    return {
        "usable_count": usable,
        "hit_rate": hit_rate,
    }


def directional_hit_rate(samples):
    return directional_hit_summary(samples)["hit_rate"]


def signal_bucket(signal):
    if not math.isfinite(signal):
        raise ValueError("signal must be finite")

    if signal < -1 or signal > 1:
        raise ValueError("signal must be inside [-1, 1]")

    if signal < -0.6:
        return "strong_negative"

    if signal < -0.2:
        return "negative"

    if signal <= 0.2:
        return "neutral"

    if signal <= 0.6:
        return "positive"

    return "strong_positive"


def bucket_return_profile(samples):
    buckets = {
        "strong_negative": [],
        "negative": [],
        "neutral": [],
        "positive": [],
        "strong_positive": [],
    }

    for sample in samples:
        signal = sample[1]
        future_return = sample[2]

        bucket = signal_bucket(signal)

        buckets[bucket].append(future_return)

    profile = {}

    for bucket_name, returns in buckets.items():
        count = len(returns)

        if count == 0:
            mean_return = None
        else:
            mean_return = sum(returns) / count

        profile[bucket_name] = {
            "count": count,
            "mean_return_bps": mean_return,
            "median_return_bps": median_value(returns),
        }

    return profile


def thin_overlapping_samples(samples, min_spacing_seconds):
    if not math.isfinite(min_spacing_seconds) or min_spacing_seconds < 0:
        raise ValueError(
            "min_spacing_seconds must be nonnegative and finite"
        )

    if not samples:
        return []

    thinned = [samples[0]]

    last_kept_timestamp = samples[0][0]

    for sample in samples[1:]:
        timestamp = sample[0]

        elapsed = timestamp - last_kept_timestamp

        if elapsed < min_spacing_seconds:
            continue

        thinned.append(sample)
        last_kept_timestamp = timestamp

    return thinned


def price_move_ticks(start_mid, future_mid, tick_size):
    if (not _is_finite(start_mid) or not _is_finite(future_mid) or not _is_finite(tick_size) or start_mid <= 0 or future_mid <= 0 or tick_size <= 0):
        return None


    move_ticks = (future_mid - start_mid) / tick_size

    return move_ticks
   


def tick_move_summary(samples):
    if not samples:
        return {
            "count": 0,
            "mean_abs_ticks": None,
            "median_abs_ticks": None,
            "one_tick_or_more_ratio": None,
        }

    absolute_moves = [
        abs(sample[2])
        for sample in samples
    ]

    count = len(absolute_moves)

    return {
        "count": count,
        "mean_abs_ticks": sum(absolute_moves) / count,
        "median_abs_ticks": median_value(absolute_moves),
        "one_tick_or_more_ratio": (
            sum(move >= 1 for move in absolute_moves)
            / count
        ),
    }

# Backward-compatible spelling for existing callers.
istantaneous_depth_profile = instantaneous_depth_profile
