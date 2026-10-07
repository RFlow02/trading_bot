"""Pure snapshot adapter; market ages stay in the MarketState clock domain."""

from decimal import Context, Decimal, ROUND_HALF_EVEN, localcontext

from common.quantities import to_decimal
from market_data.market_files.market_state import MarketState
from risk.risk_files.risk_models import MarketInputs, Reading


# Arithmetic precision for Decimal market geometry, never a Risk threshold.
# Context is constructed locally so ambient precision, rounding and traps do not leak in.
MARKET_DECIMAL_PRECISION = 34


def _validate_state(market_state: MarketState) -> None:
    if not isinstance(market_state, MarketState):
        raise ValueError("market_state must be a MarketState")


def _market_decimal(value: int | float) -> Decimal:
    # Exact Decimal(int) avoids Python's integer-to-string digit limit.
    return to_decimal(Decimal(value) if type(value) is int else value)


def _top_of_book(market_state: MarketState):
    bid, ask = market_state.best_bid, market_state.best_ask
    if type(bid) not in (int, float) or type(ask) not in (int, float):
        return Reading.unavailable("INVALID_BOOK_DATA"), None, None
    bid, ask = _market_decimal(bid), _market_decimal(ask)
    if not bid.is_finite() or not ask.is_finite() or not 0 < bid < ask:
        return Reading.available(False), None, None
    return Reading.available(True), bid, ask


def _market_age(local_timestamp_ms, source_timestamp_ms) -> Reading[int]:
    if type(local_timestamp_ms) is not int or local_timestamp_ms < 0:
        return Reading.unavailable("INVALID_TIMESTAMP")
    if source_timestamp_ms is None:
        return Reading.unavailable("NOT_YET_OBSERVED")
    if type(source_timestamp_ms) is not int or source_timestamp_ms < 0:
        return Reading.unavailable("INVALID_TIMESTAMP")
    if source_timestamp_ms > local_timestamp_ms:
        return Reading.unavailable("CLOCK_REGRESSION")
    return Reading.available(local_timestamp_ms - source_timestamp_ms)


def _volatility(value) -> Reading[Decimal]:
    if value is None:
        return Reading.unavailable("NOT_YET_OBSERVED")
    if type(value) not in (int, float):
        return Reading.unavailable("INVALID_VOLATILITY")
    value = _market_decimal(value)
    if not value.is_finite() or value < 0:
        return Reading.unavailable("INVALID_VOLATILITY")
    return Reading.available(value)


def build_mark_price(market_state: MarketState) -> Reading[Decimal]:
    """Return the Decimal mid of a valid top; never read a clock or estimate a mark."""
    _validate_state(market_state)
    _, bid, ask = _top_of_book(market_state)
    if bid is None:
        return Reading.unavailable("NO_VALID_MARK")
    with localcontext(Context(prec=MARKET_DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN)):
        return Reading.available(bid + (ask - bid) / Decimal("2"))


def build_market_inputs(market_state: MarketState) -> MarketInputs:
    """Translate observed values only; snapshot freshness at the current cycle is G10."""
    _validate_state(market_state)
    book_valid, bid, ask = _top_of_book(market_state)
    spread = Reading.unavailable("NO_VALID_BOOK")
    if bid is not None:
        with localcontext(Context(prec=MARKET_DECIMAL_PRECISION, rounding=ROUND_HALF_EVEN)):
            mid = bid + (ask - bid) / Decimal("2")
            spread = Reading.available((ask - bid) / mid * Decimal("10000"))
    local_ms = market_state.local_timestamp_ms
    return MarketInputs(
        book_valid=book_valid,
        ticker_age_ms=_market_age(local_ms, market_state.ticker_received_ms),
        depth_age_ms=_market_age(local_ms, market_state.depth_received_ms),
        trade_age_ms=_market_age(local_ms, market_state.trade_received_ms),
        volatility_age_ms=_market_age(local_ms, market_state.volatility_updated_ms),
        spread_bps=spread,
        volatility_bps=_volatility(market_state.volatility_bps),
    )
