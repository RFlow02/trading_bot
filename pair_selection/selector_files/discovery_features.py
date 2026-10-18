"""Cheap descriptive discovery features from public metadata, tickers and recent public trades.

Pure functions: no exchange, clock or selector. They describe a candidate's structure and observability;
none of them is an edge, a profit estimate or a Pair Selector gate. Venue fields are used as published
(never inferred from symbol spelling); a missing or malformed field is UNKNOWN, never a pass.
"""
import math
import statistics

from pair_selection.selector_files.discovery_policy import number

UNKNOWN = "UNKNOWN"


def tick_size(market):
    precision = market.get("precision") if isinstance(market, dict) else None
    value = precision.get("price") if isinstance(precision, dict) else None
    return float(value) if number(value, positive=True) else None


def spread_ticks(ticker, tick):
    """Quoted spread in price ticks (structure: 1 tick means a crowded queue, many ticks room inside)."""
    if tick is None or not isinstance(ticker, dict):
        return None
    bid, ask = ticker.get("bid"), ticker.get("ask")
    if not number(bid, positive=True) or not number(ask, positive=True) or ask < bid:
        return None
    ticks = (ask - bid) / tick
    return ticks if math.isfinite(ticks) else None


def concept_plates(market):
    """The venue's own sector tags (MEXC info.conceptPlates), sorted; None when absent or malformed."""
    info = market.get("info") if isinstance(market, dict) else None
    plates = info.get("conceptPlates") if isinstance(info, dict) else None
    if not isinstance(plates, list) or not all(type(p) is str and p for p in plates):
        return None
    return sorted(set(plates))


def venue_listing_age_days(market, snapshot_ms):
    """Days since the venue's declared first open (info.firstOpenTime): a venue claim, not a history proof."""
    info = market.get("info") if isinstance(market, dict) else None
    first = info.get("firstOpenTime") if isinstance(info, dict) else None
    if type(first) is not int or first <= 0 or type(snapshot_ms) is not int or first > snapshot_ms:
        return None
    return (snapshot_ms - first) / 86_400_000


def describe(market, ticker, snapshot_ms):
    tick = tick_size(market)
    plates = concept_plates(market)
    return dict(tick_size=tick, spread_ticks=spread_ticks(ticker, tick),
                concept_plates=plates if plates is not None else UNKNOWN,
                venue_listing_age_days=venue_listing_age_days(market, snapshot_ms))


def snapshot_medians(symbol, snapshots):
    """Median spread (bps, the frozen prescreen arithmetic) and quote volume across ticker snapshots."""
    spreads, volumes = [], []
    for tickers in snapshots:
        ticker = tickers.get(symbol) if isinstance(tickers, dict) else None
        if not isinstance(ticker, dict):
            return None
        bid, ask, volume = ticker.get("bid"), ticker.get("ask"), ticker.get("quoteVolume")
        if not number(bid, positive=True) or not number(ask, positive=True) or ask < bid \
                or not number(volume, positive=True):
            return None
        mid = (bid + ask) / 2
        spreads.append((ask - bid) * 10000 / mid)
        volumes.append(volume)
    return dict(spread_bps_median=statistics.median(spreads), quote_volume_median=statistics.median(volumes),
                spread_bps_range=max(spreads) - min(spreads), snapshots=len(spreads))


def trade_rates(trades):
    """Per-side public trade arrival rates (per second) from one recent-trades sample.

    A BID fill proxy needs a taker sell and an ASK proxy a taker buy, so these are upper bounds on the
    rate at which post-fill samples can appear. Returns None when the sample cannot support a rate.
    """
    if not isinstance(trades, list) or len(trades) < 2:
        return None
    times, sides = [], {"buy": 0, "sell": 0}
    for trade in trades:
        if not isinstance(trade, dict) or type(trade.get("timestamp")) is not int or trade.get("side") not in sides:
            return None
        times.append(trade["timestamp"])
        sides[trade["side"]] += 1
    span = (max(times) - min(times)) / 1000
    if span <= 0:
        return None
    return dict(span_seconds=span, trades=len(trades), bid_rate=sides["sell"] / span, ask_rate=sides["buy"] / span)


def poisson_at_least(k, mean):
    """P(N >= k) for N ~ Poisson(mean), exact by the finite complement sum."""
    if mean <= 0:
        return 0.0 if k > 0 else 1.0
    term, below = math.exp(-mean), 0.0
    for n in range(k):
        below += term
        term *= mean / (n + 1)
    return max(0.0, 1.0 - below)


def post_fill_feasibility(rates, duration_seconds, required_per_side):
    """Probability, under a Poisson arrival model, that both sides can reach the selector's sample minimum.

    An upper bound: every post-fill sample needs a trade on its side, but not every trade becomes one.
    """
    if rates is None:
        return None
    sides = {side: poisson_at_least(required_per_side, rates[side + "_rate"] * duration_seconds)
             for side in ("bid", "ask")}
    return dict(per_side=sides, both=sides["bid"] * sides["ask"], required_per_side=required_per_side,
                duration_seconds=duration_seconds, model="POISSON_UPPER_BOUND_ON_POST_FILL_SAMPLES")
