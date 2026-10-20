"""Pure observation buffers and sample math shared by venue adapters."""
import math
from market_data.market_files.market_state import MarketState
from pair_selection.selector_files.pair_metrics_updated import markout_curve, entry_edge_bps
from research.research_files.directional_validation import build_directional_sample

def create_observation_buffer(symbol: str):
    """Create per-observation samples; fill proxies are not executed orders."""
    
    return {
        "symbol": symbol,
        "window_start": None,
        "window_end": None,
        "spread_samples": [],
        "bid_depth_samples": [],
        "ask_depth_samples": [],
        "mid_samples": [],
        "fill_proxy_samples": [],
        "directional_samples" : [], 
    }


def consume_trade_events(buffer, trade_events) -> None:
    """Drain events once, using local receive time and the opposite maker side."""
    while trade_events:
        received_ms, exchange_timestamp_ms, taker_side, amount, price, entry_mid = trade_events.popleft()

        if taker_side == "sell":
            maker_side = "BID"

        elif taker_side == "buy":
            maker_side = "ASK"

        else:
            continue

        fill_proxy = {
            "fill_time": received_ms / 1000.0,
            "fill_price": price,
            "entry_mid" : entry_mid,
            "side": maker_side,
            "amount": amount,
            "exchange_timestamp_ms": exchange_timestamp_ms,
        }

        buffer["fill_proxy_samples"].append(fill_proxy)


def record_market_state(buffer, state: MarketState) -> None:
    if buffer["symbol"] != state.symbol:
        raise ValueError(f"Buffer for {buffer['symbol']} cannot record {state.symbol}")

    # Reject the entire sample before changing any buffer or window boundary.
    bid, ask = state.best_bid, state.best_ask
    if (
        bid is None or ask is None
        or not math.isfinite(bid) or not math.isfinite(ask)
        or bid <= 0 or ask <= 0 or ask < bid
    ):
        return

    timestamp_seconds = state.local_timestamp_ms / 1000.0

    if buffer["window_end"] is not None and timestamp_seconds < buffer["window_end"]:
        return

    # Avoid intermediate overflow for large, otherwise valid finite prices.
    mid = bid + (ask - bid) / 2
    spread_bps = ((ask - bid) / mid) * 10000

    # Built before any mutation so an invalid signal input leaves the buffer untouched.
    directional_sample = build_directional_sample(timestamp_seconds, mid, state)

    if buffer["window_start"] is None:
        buffer["window_start"] = timestamp_seconds

    buffer["window_end"] = timestamp_seconds

    buffer["spread_samples"].append((timestamp_seconds, spread_bps))

    buffer["bid_depth_samples"].append((timestamp_seconds, state.bid_depth))

    buffer["ask_depth_samples"].append((timestamp_seconds, state.ask_depth))

    buffer["mid_samples"].append((timestamp_seconds, mid))

    buffer["directional_samples"].append(directional_sample)


def build_markout_samples(fill_proxy_samples, mid_samples, horizons, max_lag_seconds):
    markout_samples = {
        "BID": {horizon: [] for horizon in horizons},
        "ASK": {horizon: [] for horizon in horizons},
    }

    for fill_proxy in fill_proxy_samples:
        side = fill_proxy["side"]

        curve = markout_curve(
            fill_time=fill_proxy["fill_time"],
            fill_price=fill_proxy["fill_price"],
            side=side,
            mid_samples=mid_samples,
            horizon_seconds=horizons,
            max_lag_seconds=max_lag_seconds,
        )

        for horizon, markout in curve.items():

            if markout is None:
                continue

            markout_samples[side][horizon].append(markout)

    return markout_samples


def build_post_fill_move_samples(fill_proxy_samples, mid_samples, horizons, max_lag_seconds):
    post_fill_samples = {
        "BID": {horizon: [] for horizon in horizons},
        "ASK": {horizon: [] for horizon in horizons},
    }

    for fill_proxy in fill_proxy_samples:
        side = fill_proxy["side"]
        entry_mid = fill_proxy.get("entry_mid")

        if entry_mid is None:
            continue

        entry_edge = entry_edge_bps(fill_proxy["fill_price"], entry_mid, side)

        if entry_edge is None:
            continue

        curve = markout_curve(
            fill_time=fill_proxy["fill_time"],
            fill_price=fill_proxy["fill_price"],
            side=side,
            mid_samples=mid_samples,
            horizon_seconds=horizons,
            max_lag_seconds=max_lag_seconds,
        )

        for horizon, gross_markout in curve.items():
            if gross_markout is None:
                continue

            post_fill_move = gross_markout - entry_edge
            post_fill_samples[side][horizon].append(post_fill_move)

    return post_fill_samples

