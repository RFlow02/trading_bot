"""Research-only Flow/OBI directional validation.

Not part of the Quote Engine: Flow and OBI showed no usable predictive power on
the pairs tested so far (see AGENTS.md). The observer collects samples and
delegates the analysis here, so this module can evolve or be removed without
touching observation or quoting.
"""

import math

from pair_selection.selector_files.pair_metrics_updated import (
    log_return_bps,
    price_move_ticks,
    pearson_correlation,
    spearman_correlation,
    bucket_return_profile,
    thin_overlapping_samples,
    directional_hit_summary,
    tick_move_summary,
)

from quote_engine.quote_files.directional_signals import (
    calculate_flow_imbalance,
    calculate_order_book_imbalance,
)


DIRECTIONAL_HORIZONS_SECONDS = (1.0, 5.0, 10.0)


def build_directional_sample(timestamp_seconds, mid, state):
    """Return (timestamp, mid, flow_imbalance, obi); missing inputs stay None, not 0."""
    if state.buy_volume_5s is None or state.sell_volume_5s is None:
        flow_imbalance = None
    else:
        flow_imbalance = calculate_flow_imbalance(state.buy_volume_5s, state.sell_volume_5s)

    if state.bid_depth is None or state.ask_depth is None:
        obi = None
    else:
        obi = calculate_order_book_imbalance(state.bid_depth, state.ask_depth)

    return (timestamp_seconds, mid, flow_imbalance, obi)


def find_future_mid(mid_samples, start_time, horizon_seconds, max_lag_seconds):
    target_time = horizon_seconds + start_time

    for (timestamp, mid) in mid_samples:
        if timestamp < target_time:
            continue

        lag = timestamp - target_time

        if lag > max_lag_seconds:
            return None

        return mid

    return None



def build_directional_return_samples(directional_samples, mid_samples, horizons, max_lag_seconds, tick_size):
    results = []

    for timestamp, start_mid, flow_imbalance, obi in directional_samples:
        returns_bps = {}
        moves_ticks = {}

        for horizon in horizons:
            future_mid = find_future_mid(
                mid_samples,
                start_time=timestamp,
                horizon_seconds=horizon,
                max_lag_seconds=max_lag_seconds,
            )

            if future_mid is None:
                returns_bps[horizon] = None
                moves_ticks[horizon] = None
            else:
                returns_bps[horizon] = log_return_bps(start_mid, future_mid,)
                moves_ticks[horizon] = price_move_ticks(start_mid, future_mid, tick_size)

            

        results.append(
            {
                "timestamp": timestamp,
                "mid": start_mid,
                "flow_imbalance": flow_imbalance,
                "obi": obi,
                "returns_bps": returns_bps,
                "moves_ticks": moves_ticks,
            }
        )

    return results


def extract_signal_metric_samples(
    directional_return_samples,
    signal_name,
    horizon,
    metric_name,
):
    if signal_name not in ("flow_imbalance", "obi"):
        raise ValueError(
            "signal_name must be 'flow_imbalance' or 'obi'"
        )

    if metric_name not in ("returns_bps", "moves_ticks"):
        raise ValueError(
            "metric_name must be 'returns_bps' or 'moves_ticks'"
        )

    samples = []

    for sample in directional_return_samples:
        signal = sample[signal_name]
        outcome = sample[metric_name].get(horizon)

        if signal is None or outcome is None:
            continue

        if not math.isfinite(signal) or not math.isfinite(outcome):
            continue

        samples.append(
            (sample["timestamp"], signal, outcome)
        )

    return samples


def extract_signal_return_samples(
    directional_return_samples,
    signal_name,
    horizon,
):
    return extract_signal_metric_samples(
        directional_return_samples,
        signal_name,
        horizon,
        "returns_bps",
    )


def extract_signal_tick_samples(
    directional_return_samples,
    signal_name,
    horizon,
):
    return extract_signal_metric_samples(
        directional_return_samples,
        signal_name,
        horizon,
        "moves_ticks",
    )

def build_directional_validation_profile(
    directional_return_samples,
    horizons,
):
    profile = {
        "flow_imbalance": {},
        "obi": {},
    }

    for signal_name in ("flow_imbalance", "obi"):
        for horizon in horizons:
            return_samples = extract_signal_return_samples(
                directional_return_samples,
                signal_name,
                horizon,
            )

            tick_samples = extract_signal_tick_samples(
                directional_return_samples,
                signal_name,
                horizon,
            )

            thinned_returns = thin_overlapping_samples(
                return_samples,
                min_spacing_seconds=horizon,
            )

            thinned_ticks = thin_overlapping_samples(
                tick_samples,
                min_spacing_seconds=horizon,
            )

            hit_summary = directional_hit_summary(
                thinned_returns
            )

            profile[signal_name][horizon] = {
                "raw_count": len(return_samples),
                "count": len(thinned_returns),
                "usable_count": hit_summary["usable_count"],
                "pearson": pearson_correlation(thinned_returns),
                "spearman": spearman_correlation(thinned_returns),
                "hit_rate": hit_summary["hit_rate"],
                "buckets": bucket_return_profile(thinned_returns),
                "ticks": tick_move_summary(thinned_ticks),
            }

    return profile


def run_directional_validation(
    directional_samples,
    mid_samples,
    max_lag_seconds,
    tick_size,
    horizons=DIRECTIONAL_HORIZONS_SECONDS,
):
    """Pair each sample with future mids, then summarize every signal and horizon."""
    directional_return_samples = build_directional_return_samples(
        directional_samples=directional_samples,
        mid_samples=mid_samples,
        horizons=horizons,
        max_lag_seconds=max_lag_seconds,
        tick_size=tick_size,
    )

    return build_directional_validation_profile(
        directional_return_samples,
        horizons=horizons,
    )


def format_directional_validation(symbol, directional_validation_profile):
    """Render the report exactly as the observer printed it before the split."""
    lines = [f"\nDirectional validation - {symbol}"]

    for signal_name, signal_profile in directional_validation_profile.items():
        lines.append(f"  {signal_name}")

        for horizon, stats in signal_profile.items():
            lines.append(
                f"    +{horizon:g}s "
                f"raw={stats['raw_count']} "
                f"thinned={stats['count']} "
                f"usable={stats['usable_count']} "
                f"pearson={stats['pearson']} "
                f"spearman={stats['spearman']} "
                f"hit_rate={stats['hit_rate']} "
                f"median_abs_ticks={stats['ticks']['median_abs_ticks']} "
                f"move>=1tick={stats['ticks']['one_tick_or_more_ratio']}"
            )

    return "\n".join(lines)
