"""Venue-neutral calculations; exact legacy defaults and bodies retained."""
from market_data.market_files.book_integrity import raw_book_consumable

REQUIRED_READY_FIELDS = (
    "best_bid",
    "best_ask",
    "bid_quantity",
    "ask_quantity",
    "bid_depth",
    "ask_depth",
    "buy_volume_5s",
    "sell_volume_5s",
    "ticker_timestamp_ms",
    "ticker_received_ms",
    "depth_timestamp_ms",
    "depth_received_ms",
    "trade_timestamp_ms",
    "trade_received_ms",
)


def calculate_depth(
    order_book, distance_percentage: float = 0.5
) -> tuple[float, float] | None:
    """Return quote-notional depth, or None when either book side is empty."""
    if not order_book["bids"] or not order_book["asks"]:
        return None

    best_bid = order_book["bids"][0][0]
    best_ask = order_book["asks"][0][0]

    minimum_bid_price = best_bid * (1 - distance_percentage / 100)
    maximum_ask_price = best_ask * (1 + distance_percentage / 100)

    bid_depth = 0.0
    ask_depth = 0.0
    for price, quantity in order_book["bids"]:
        if price >= minimum_bid_price:
            bid_depth += price * quantity

    for price, quantity in order_book["asks"]:
        if price <= maximum_ask_price:
            ask_depth += price * quantity

    return bid_depth, ask_depth


def find_pre_trade_mid(ticker_history, trade_timestamp_ms, max_age_ms):
    best_timestamp_ms = None
    best_mid = None

    for ticker_timestamp_ms, mid in ticker_history:
        if ticker_timestamp_ms >= trade_timestamp_ms:
            continue

        delta_ms = trade_timestamp_ms - ticker_timestamp_ms

        if delta_ms > max_age_ms:
            continue

        if best_timestamp_ms is None or ticker_timestamp_ms > best_timestamp_ms:
            best_timestamp_ms = ticker_timestamp_ms
            best_mid = mid

    if best_timestamp_ms is None:
        return None, None

    return best_mid, trade_timestamp_ms - best_timestamp_ms


def is_state_fresh(
    raw_state,
    now_ms,
    max_ticker_age_ms,
    max_depth_age_ms,
    max_flow_age_ms,
):
    if not raw_book_consumable(raw_state):
        return False
    ticker_received_ms = raw_state["ticker_received_ms"]
    depth_received_ms = raw_state["depth_received_ms"]
    flow_updated_ms = raw_state["flow_updated_ms"]

    if (
        ticker_received_ms is None
        or depth_received_ms is None
        or flow_updated_ms is None
    ):
        return False

    ticker_age_ms = now_ms - ticker_received_ms
    depth_age_ms = now_ms - depth_received_ms
    flow_age_ms = now_ms - flow_updated_ms

    return (
        0 <= ticker_age_ms <= max_ticker_age_ms
        and 0 <= depth_age_ms <= max_depth_age_ms
        and 0 <= flow_age_ms <= max_flow_age_ms
    )


def is_state_ready(raw_state) -> bool:
    if not raw_book_consumable(raw_state):
        return False
    return all(raw_state[field] is not None for field in REQUIRED_READY_FIELDS)

