import asyncio
import time
from collections import deque
import math

import ccxt.pro

TRADE_WINDOW_MS = 5000


async def ticker_loop(exchange, symbol, raw_state):
    while True:
        ticker = await exchange.watch_ticker(symbol)

        ticker_received_ms = int(time.time() * 1000)

        raw_state.update(
            best_bid=ticker["bid"],
            best_ask=ticker["ask"],
            bid_quantity=ticker["bidVolume"],
            ask_quantity=ticker["askVolume"],
            ticker_timestamp_ms=ticker["timestamp"],
            ticker_received_ms=ticker_received_ms,
        )


async def fetch_mexc_api_symbols(exchange):
    response = await exchange.spotPublicGetDefaultSymbols()

    api_symbols = response.get("data")

    if not isinstance(api_symbols, list):
        raise ValueError("MEXC defaultSymbols returned an invalid response.")

    return set(api_symbols)


async def depth_loop(exchange, symbol, raw_state):

    while True:
        order_book = await exchange.watch_order_book(symbol)

        depth_received_ms = int(time.time() * 1000)

        depth = calculate_depth(order_book)
        if depth is None:
            # A new incomplete book invalidates the previous depth immediately.
            # Keep the task alive; the next complete book restores readiness.
            raw_state.update(
                bid_depth=None,
                ask_depth=None,
                depth_timestamp_ms=None,
                depth_received_ms=None,
            )
            continue

        bid_depth, ask_depth = depth

        raw_state.update(
            bid_depth=bid_depth,
            ask_depth=ask_depth,
            depth_timestamp_ms=order_book["timestamp"],
            depth_received_ms=depth_received_ms,
        )


def calculate_depth(
    order_book, distance_percentage: float = 0.5
) -> tuple[float, float] | None:
    """Return quote-notional depth, or None when either book side is empty."""
    if not order_book["bids"] or not order_book["asks"]:
        return None

    best_bid = order_book["bids"][0][0]
    best_ask = order_book["asks"][0][0]

    mid = (best_ask + best_bid) / 2

    minimum_bid_price = mid * (1 - distance_percentage / 100)
    maximum_ask_price = mid * (1 + distance_percentage / 100)

    bid_depth = 0.0
    ask_depth = 0.0
    for price, quantity in order_book["bids"]:
        if price >= minimum_bid_price:
            bid_depth += price * quantity

    for price, quantity in order_book["asks"]:
        if price <= maximum_ask_price:
            ask_depth += price * quantity

    return bid_depth, ask_depth


def create_raw_state():
    return {
        "best_bid": None,
        "best_ask": None,
        "bid_quantity": None,
        "ask_quantity": None,
        "ticker_timestamp_ms": None,
        "ticker_received_ms": None,
        "bid_depth": None,
        "ask_depth": None,
        "depth_timestamp_ms": None,
        "depth_received_ms": None,
        "buy_volume_5s": None,
        "sell_volume_5s": None,
        "trade_timestamp_ms": None,
        "trade_received_ms": None,
        "flow_updated_ms": None,
    }


async def trade_loop(exchange, symbol, raw_state, trade_window, trade_events):
    while True:
        trades = await exchange.watch_trades(symbol)

        if not trades:
            continue

        trade_received_ms = int(time.time() * 1000)

        best_bid = raw_state["best_bid"]
        best_ask = raw_state["best_ask"]

        if best_bid is not None and best_ask is not None and math.isfinite(best_bid) and math.isfinite(best_ask) and best_bid > 0 and best_ask > 0 and best_ask >= best_bid:
            entry_mid = best_bid + (best_ask - best_bid) / 2
        else:
            entry_mid = None

        for trade in trades:
            exchange_timestamp_ms = trade["timestamp"]
            side = trade["side"]
            amount = trade["amount"]
            price = trade["price"]

            flow_event = (trade_received_ms, exchange_timestamp_ms, side, amount, price,)
            trade_event = (trade_received_ms, exchange_timestamp_ms, side, amount, price, entry_mid)

            trade_window.append(flow_event)
            trade_events.append(trade_event)

        raw_state.update(
            trade_timestamp_ms=trades[-1]["timestamp"],
            trade_received_ms=trade_received_ms,
        )


def calculate_flow_5s(trade_window: deque, now_ms: int) -> tuple[float, float]:
    """Prune only the rolling flow window; volumes remain in base units."""
    while trade_window and now_ms - trade_window[0][0] > TRADE_WINDOW_MS:
        trade_window.popleft()

    buy_volume_5s = 0.0
    sell_volume_5s = 0.0

    for received_ms, exchange_timestamp_ms, side, amount, price in trade_window:
        if side == "buy":
            buy_volume_5s += amount

        elif side == "sell":
            sell_volume_5s += amount

    return buy_volume_5s, sell_volume_5s


async def flow_loop(raw_state, trade_window):
    while True:
        now_ms = int(time.time() * 1000)

        buy_volume_5s, sell_volume_5s = calculate_flow_5s(
            trade_window,
            now_ms,
        )

        raw_state.update(
            buy_volume_5s=buy_volume_5s,
            sell_volume_5s=sell_volume_5s,
            flow_updated_ms=now_ms,
        )

        await asyncio.sleep(0.1)


def is_state_fresh(
    raw_state,
    now_ms,
    max_ticker_age_ms,
    max_depth_age_ms,
    max_flow_age_ms,
):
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
        ticker_age_ms <= max_ticker_age_ms
        and depth_age_ms <= max_depth_age_ms
        and flow_age_ms <= max_flow_age_ms
    )


def start_market_stream(exchange, symbol: str):
    """Return raw state, independent flow/event deques, and caller-owned tasks."""
    raw_state = create_raw_state()
    trade_window = deque()
    trade_events = deque()

    ticker_task = asyncio.create_task(ticker_loop(exchange, symbol, raw_state), name=f"{symbol}:ticker")
    depth_task = asyncio.create_task(depth_loop(exchange, symbol, raw_state), name=f"{symbol}:depth")
    trade_task = asyncio.create_task(trade_loop(exchange, symbol, raw_state, trade_window, trade_events), name=f"{symbol}:trade")
    flow_task = asyncio.create_task(flow_loop(raw_state, trade_window), name=f"{symbol}:flow")

    tasks = [ticker_task, depth_task, trade_task, flow_task]

    return raw_state, trade_window, trade_events, tasks


async def start_market_streams(exchange, symbols):
    symbol_list = list(symbols)

    seen_symbols = set()
    duplicate_symbols = []

    for symbol in symbol_list:
        if symbol in seen_symbols and symbol not in duplicate_symbols:
            duplicate_symbols.append(symbol)

        seen_symbols.add(symbol)

    if duplicate_symbols:
        duplicates = ", ".join(duplicate_symbols)

        raise ValueError(
            f"Duplicate symbols are not allowed: {duplicates}"
        )

    streams = {}

    try:
        for symbol in symbol_list:
            raw_state, trade_window, trade_events, tasks = start_market_stream(
                exchange,
                symbol,
            )

            streams[symbol] = {
                "raw_state": raw_state,
                "trade_window": trade_window,
                "trade_events": trade_events,
                "tasks": tasks,
            }

    except Exception:
        if streams:
            await stop_market_streams(streams)

        raise

    return streams


async def stop_market_streams(streams) -> None:
    """Cancel and await all owned tasks, including already-failed tasks."""
    all_tasks = []

    for stream in streams.values():
        all_tasks.extend(stream["tasks"])

    for task in all_tasks:
        task.cancel()

    await asyncio.gather(*all_tasks, return_exceptions=True)


def get_stream_failure(stream) -> str | None:
    """Return a diagnostic if one persistent stream task stopped unexpectedly."""

    for task in stream["tasks"]:
        if not task.done():
            continue

        task_name = task.get_name()

        if task.cancelled():
            return f"{task_name} cancelled unexpectedly"

        exception = task.exception()

        if exception is not None:
            return (
                f"{task_name} failed: "
                f"{type(exception).__name__}: {exception}"
            )

        return f"{task_name} exited unexpectedly"

    return None


def is_state_ready(raw_state) -> bool:
    required_fields = (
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

    return all(raw_state[field] is not None for field in required_fields)
