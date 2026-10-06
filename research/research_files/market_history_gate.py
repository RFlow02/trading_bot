"""Public evidence acquisition on the runner-owned exchange; no separate client."""

import ccxt

from pair_selection.selector_files.market_history import (
    evaluate_market_history, history_evidence_fields,
)


async def fetch_market_history_evidence(exchange, symbol: str, configuration: dict) -> dict:
    """One sequential public request, no pagination/retry or announcement scraping.

    CCXT 4.5.78 MEXC spot uses startTime/endTime and filters since/limit after
    parsing. An explicit endTime avoids its implicit 500-day window; paginate
    False overrides adapter options. The endpoint end is exclusive, hence +1 ms
    in the frozen configuration. Timestamp units/order are never inferred here.
    """
    if not callable(getattr(exchange, "fetch_ohlcv", None)) or not exchange.has.get("fetchOHLCV"):
        raise ValueError("owned exchange does not support public fetch_ohlcv")
    try:
        candles = await exchange.fetch_ohlcv(
            symbol, timeframe=configuration["request_timeframe"],
            since=configuration["request_since_ms"], limit=configuration["request_limit"],
            params={"endTime": configuration["request_end_time_ms"], "paginate": False},
        )
    except (ccxt.BaseError, OSError) as error:
        # Transport/venue evidence failure excludes this symbol. Programming
        # errors (e.g. TypeError/AssertionError) propagate to the runner failure.
        return {**history_evidence_fields(configuration), "history_gate_status": "AGE_UNAVAILABLE",
                "request_attempted": True, "request_succeeded": False,
                "failure_reason": f"public OHLCV request failed: {type(error).__name__}: {error}"}
    return {**evaluate_market_history(candles, configuration["reference_time_ms"],
                                     configuration["min_market_history_days"]),
            "request_attempted": True, "request_succeeded": True}
