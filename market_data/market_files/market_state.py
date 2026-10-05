from dataclasses import dataclass
from market_data.market_files.book_integrity import raw_book_consumable


@dataclass
class MarketState:
    symbol: str
    local_timestamp_ms: int

    ticker_timestamp_ms: int
    ticker_received_ms: int

    depth_timestamp_ms: int
    depth_received_ms: int

    trade_timestamp_ms: int
    trade_received_ms: int

    best_bid: float
    best_ask: float
    bid_quantity: float
    ask_quantity: float

    bid_depth: float
    ask_depth: float

    buy_volume_5s: float
    sell_volume_5s: float

    volatility_bps: float | None = None
    volatility_updated_ms: int | None = None



def build_market_state(symbol: str, raw_state, local_timestamp_ms: int) -> MarketState:
    """Copy a ready raw state without converting exchange or receive timestamps."""
    if not raw_book_consumable(raw_state):
        raise ValueError("market depth unavailable: book is not ACTIVE")
    best_bid = raw_state["best_bid"]
    best_ask = raw_state["best_ask"]

    bid_quantity = raw_state["bid_quantity"]
    ask_quantity = raw_state["ask_quantity"]

    bid_depth = raw_state["bid_depth"]
    ask_depth = raw_state["ask_depth"]

    buy_volume_5s = raw_state["buy_volume_5s"]
    sell_volume_5s = raw_state["sell_volume_5s"]

    volatility_bps = raw_state.get("volatility_bps")
    volatility_updated_ms = raw_state.get("volatility_updated_ms")

    ticker_timestamp_ms = raw_state["ticker_timestamp_ms"]
    ticker_received_ms = raw_state["ticker_received_ms"]

    depth_timestamp_ms = raw_state["depth_timestamp_ms"]
    depth_received_ms = raw_state["depth_received_ms"]

    trade_timestamp_ms = raw_state["trade_timestamp_ms"]
    trade_received_ms = raw_state["trade_received_ms"]

    return MarketState(
        symbol=symbol,
        local_timestamp_ms=local_timestamp_ms,
        ticker_timestamp_ms=ticker_timestamp_ms,
        ticker_received_ms=ticker_received_ms,
        depth_timestamp_ms=depth_timestamp_ms,
        depth_received_ms=depth_received_ms,
        trade_timestamp_ms=trade_timestamp_ms,
        trade_received_ms=trade_received_ms,
        best_bid=best_bid,
        best_ask=best_ask,
        bid_quantity=bid_quantity,
        ask_quantity=ask_quantity,
        bid_depth=bid_depth,
        ask_depth=ask_depth,
        buy_volume_5s=buy_volume_5s,
        sell_volume_5s=sell_volume_5s,
        volatility_bps=volatility_bps,
        volatility_updated_ms=volatility_updated_ms,
    )
