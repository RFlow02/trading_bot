"""Pure lower-bound evidence from canonical CCXT daily OHLCV, never listing age.

An exact MEXC spot trading start requires an official listing announcement.
The automated gate neither obtains nor scrapes those announcements.
"""

from collections.abc import Sequence
from datetime import datetime, timezone
import math

DAY_MS = 86_400_000
EVIDENCE_METHOD = "MEXC_PUBLIC_1D_KLINE_LOWER_BOUND"


def validate_min_market_history_days(value: int | None) -> None:
    """None disables the gate; otherwise require a positive built-in integer."""
    if value is not None and (type(value) is not int or value <= 0):
        raise ValueError("min_market_history_days must be a positive integer or None")


def _utc(milliseconds: int) -> str:
    seconds, remainder = divmod(milliseconds, 1000)
    return datetime.fromtimestamp(seconds, timezone.utc).replace(
        microsecond=remainder * 1000).isoformat(timespec="milliseconds")


def market_history_configuration(reference_time_ms: int, min_market_history_days: int) -> dict:
    """Freeze the cutoff and a two-candle UTC-day window, without reading a clock."""
    validate_min_market_history_days(min_market_history_days)
    if min_market_history_days is None:
        raise ValueError("enabled history gate requires min_market_history_days")
    if type(reference_time_ms) is not int or reference_time_ms <= 0:
        raise ValueError("reference_time_ms must be a positive built-in integer")
    cutoff = reference_time_ms - min_market_history_days * DAY_MS
    if cutoff <= 0:
        raise ValueError("market history cutoff must be a positive Unix timestamp")
    try:
        reference_utc, cutoff_utc = _utc(reference_time_ms), _utc(cutoff)
    except (ValueError, OverflowError, OSError) as error:
        raise ValueError("reference/cutoff must be representable UTC timestamps") from error
    return {
        "status": "ENABLED", "min_market_history_days": min_market_history_days,
        "reference_time_ms": reference_time_ms, "reference_time_utc": reference_utc,
        "cutoff_time_ms": cutoff, "cutoff_time_utc": cutoff_utc,
        "evidence_method": EVIDENCE_METHOD,
        "source_semantics": "History existence lower-bound proof; not an exact listing timestamp. "
                            "Exact spot trading start requires an official MEXC Spot listing announcement; "
                            "the runner does not scrape announcements.",
        "request_timeframe": "1d",
        "request_since_ms": max(0, (cutoff // DAY_MS - 1) * DAY_MS),
        "request_end_time_ms": cutoff + 1, "request_limit": 2,
        "automatic_pagination": False,
    }


def history_evidence_fields(configuration: dict) -> dict:
    """Common empty evidence fields for checked and explicitly unchecked rows."""
    return {
        "requested_min_history_days": configuration["min_market_history_days"],
        "cutoff_ms": configuration["cutoff_time_ms"],
        "candle_count_returned": None,
        "oldest_returned_candle_open_ms": None, "oldest_returned_candle_open_utc": None,
        "proof_candle_open_ms": None, "proof_candle_open_utc": None,
        "failure_reason": None,
    }


def _number(value) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def evaluate_market_history(candles, reference_time_ms: int, min_market_history_days: int) -> dict:
    """Require valid six-column CCXT OHLCV and an open timestamp <= cutoff.

    Timestamps are milliseconds, with no guessing or seconds conversion. Input
    ordering is irrelevant. Any malformed candle invalidates the entire batch;
    absent/insufficient evidence means AGE_UNAVAILABLE, never PAIR_TOO_NEW.
    A zero-volume candle is allowed; no volume/liquidity threshold is introduced.
    """
    configuration = market_history_configuration(reference_time_ms, min_market_history_days)
    result = {**history_evidence_fields(configuration), "history_gate_status": "AGE_UNAVAILABLE"}
    if not isinstance(candles, Sequence) or isinstance(candles, (str, bytes, bytearray)):
        result["failure_reason"] = "OHLCV response is not a candle sequence"
        return result
    result["candle_count_returned"] = len(candles)
    if not candles:
        result["failure_reason"] = "empty OHLCV response"
        return result
    timestamps = []
    for index, candle in enumerate(candles):
        if (not isinstance(candle, Sequence) or isinstance(candle, (str, bytes, bytearray))
                or len(candle) != 6):
            result["failure_reason"] = f"malformed candle at index {index}: expected six OHLCV columns"
            return result
        timestamp, opening, high, low, closing, volume = candle
        if (not _number(timestamp) or timestamp <= 0 or int(timestamp) != timestamp
                or timestamp > reference_time_ms):
            result["failure_reason"] = f"malformed candle at index {index}: invalid open timestamp in milliseconds"
            return result
        if (any(not _number(price) or price <= 0 for price in (opening, high, low, closing))
                or not _number(volume) or volume < 0
                or low > min(opening, closing) or high < max(opening, closing) or low > high):
            result["failure_reason"] = f"malformed candle at index {index}: invalid OHLCV values"
            return result
        timestamps.append(int(timestamp))
    oldest = min(timestamps)
    result.update(oldest_returned_candle_open_ms=oldest, oldest_returned_candle_open_utc=_utc(oldest))
    proven = [timestamp for timestamp in timestamps if timestamp <= configuration["cutoff_time_ms"]]
    if proven:
        proof = min(proven)
        result.update(history_gate_status="PASS_HISTORY_PROVEN", proof_candle_open_ms=proof,
                      proof_candle_open_utc=_utc(proof))
    else:
        result["failure_reason"] = "no candle open at or before cutoff; market history lower bound unproven"
    return result
