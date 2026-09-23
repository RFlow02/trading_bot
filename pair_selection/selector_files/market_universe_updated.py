"""Technical spot-market eligibility and minimum-notional budget checks.

Inputs are CCXT-shaped dictionaries, but importing this module requires neither
CCXT nor network access. Prices and budgets use the market's quote currency.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from typing import Any


def _is_finite(value: float | None) -> bool:
    """Check scalar availability and finiteness without coercing strings."""
    try:
        return math.isfinite(value)
    except (TypeError, ValueError, OverflowError):
        return False


def filter_gate0(
    markets: Mapping[str, Mapping[str, Any]], api_symbols: Collection[str]
) -> tuple[dict[str, Mapping[str, Any]], dict[str, int]]:
    """Return eligible markets and cumulative gate counts.

    Require active USDT spot markets, API-enabled market IDs and LIMIT_MAKER
    in the supplied exchange metadata. Missing metadata fails its gate.
    """
    eligible_markets = {}
    stats = {
        "total_markets": 0,
        "spot_usdt_markets": 0,
        "active_spot_usdt_markets": 0,
        "api_enabled_spot_usdt": 0,
        "limit_maker_supported": 0,
        "eligible_markets": 0,
    }

    for symbol, market in markets.items():
        stats["total_markets"] += 1
        if not (market.get("quote") == "USDT" and market.get("spot", False)):
            continue
        stats["spot_usdt_markets"] += 1

        if not market.get("active", False):
            continue
        stats["active_spot_usdt_markets"] += 1

        if market.get("id") not in api_symbols:
            continue
        stats["api_enabled_spot_usdt"] += 1

        info = market.get("info") or {}
        order_types = info.get("orderTypes") or []
        if "LIMIT_MAKER" not in order_types:
            continue
        stats["limit_maker_supported"] += 1

        eligible_markets[symbol] = market
        stats["eligible_markets"] += 1

    return eligible_markets, stats


def minimum_order_notional(
    market: Mapping[str, Any], price: float | None
) -> float | None:
    """Return max(cost minimum, amount minimum * price) for known limits.

    Missing limits contribute no candidate. Invalid price, negative/nonfinite
    limits, or no known minimum gives None. This is the original minimum-only
    check: it does not round lot sizes or account for fees or maximum limits.
    """
    if not _is_finite(price) or price <= 0:
        return None

    limits = market.get("limits") or {}
    amount_min = (limits.get("amount") or {}).get("min")
    cost_min = (limits.get("cost") or {}).get("min")
    candidates = []

    for limit in (amount_min, cost_min):
        if limit is not None and (not _is_finite(limit) or limit < 0):
            return None

    if cost_min is not None:
        candidates.append(cost_min)
    if amount_min is not None:
        candidates.append(amount_min * price)
    if not candidates:
        return None
    return max(candidates)


def is_budget_compatible(
    market: Mapping[str, Any], price: float | None, budget: float | None
) -> bool:
    """Return whether a finite, nonnegative budget covers the known minimum."""
    if not _is_finite(budget) or budget < 0:
        return False
    minimum_notional = minimum_order_notional(market, price)
    return minimum_notional is not None and budget >= minimum_notional


def filter_budget_compatible(
    eligible_markets: Mapping[str, Mapping[str, Any]],
    tickers: Mapping[str, Mapping[str, Any]],
    budget: float | None,
) -> dict[str, Mapping[str, Any]]:
    """Return markets whose minimum notional at quoted mid fits the budget.

    Skip missing tickers and missing, nonfinite, nonpositive or crossed quotes.
    Returned market records are the original objects, not copies.
    """
    compatible_markets = {}
    for symbol, market in eligible_markets.items():
        ticker = tickers.get(symbol)
        if ticker is None:
            continue
        bid = ticker.get("bid")
        ask = ticker.get("ask")
        if (
            not _is_finite(bid)
            or not _is_finite(ask)
            or bid <= 0
            or ask <= 0
            or ask < bid
        ):
            continue
        mid_price = (bid + ask) / 2
        if is_budget_compatible(market, mid_price, budget):
            compatible_markets[symbol] = market
    return compatible_markets


def prescreen_market_making_candidates(
    compatible_markets,
    tickers,
    min_quote_volume,
    min_spread_bps,
    max_spread_bps=None,
):
    candidates = []

    for symbol in compatible_markets:
        ticker = tickers.get(symbol)

        if ticker is None:
            continue

        bid = ticker.get("bid")
        ask = ticker.get("ask")
        quote_volume = ticker.get("quoteVolume")

        if (
            not _is_finite(bid)
            or not _is_finite(ask)
            or bid <= 0
            or ask <= 0
            or ask < bid
        ):
            continue

        if (
            not _is_finite(quote_volume)
            or quote_volume <= 0
        ):
            continue

        if quote_volume < min_quote_volume:
            continue

        mid = (bid + ask) / 2

        spread_bps = (
            (ask - bid)
            * 10000
            / mid
        )

        if spread_bps < min_spread_bps:
            continue

        if (
            max_spread_bps is not None
            and spread_bps > max_spread_bps
        ):
            continue

        candidates.append({
            "symbol": symbol,
            "spread_bps": spread_bps,
            "quote_volume": quote_volume,
        })

    candidates.sort(
        key=lambda candidate: (
            -candidate["spread_bps"],
            -candidate["quote_volume"],
            candidate["symbol"],
        )
    )

    return candidates

def build_candidate_shortlist(
    markets,
    api_symbols,
    tickers,
    budget,
    min_quote_volume,
    min_spread_bps,
    max_spread_bps,
    count,
):
    eligible_markets, stats = filter_gate0(
        markets,
        api_symbols,
    )

    compatible_markets = filter_budget_compatible(
        eligible_markets,
        tickers,
        budget,
    )

    prescreen_candidates = prescreen_market_making_candidates(
        compatible_markets,
        tickers,
        min_quote_volume,
        min_spread_bps,
        max_spread_bps,
    )

    active_candidates = sorted(
        prescreen_candidates,
        key=lambda candidate: candidate["quote_volume"],
        reverse=True,
    )

    selected_candidates = active_candidates[:count]

    symbols = [
        candidate["symbol"]
        for candidate in selected_candidates
    ]

    return symbols


    