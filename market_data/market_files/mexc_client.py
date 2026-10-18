import asyncio
import time
from collections import deque
import math

from common.numbers import is_finite_number as _is_finite_number

from market_data.market_files.book_integrity import raw_book_consumable

TRADE_WINDOW_MS = 5000
ENTRY_MID_MAX_AGE_MS = 250
ENTRY_MID_TICKER_HISTORY_SIZE = 1000

VOLATILITY_SAMPLE_INTERVAL_SECONDS = 1.0
VOLATILITY_WINDOW_SIZE = 60
VOLATILITY_MAX_CLOCK_ROLLBACK_MS = 5_000


def _count_attempt_update(raw_state, channel):
    # No clock read or allocation when telemetry is OFF. Diagnostics cannot fail a feed task.
    counts = raw_state.get("_attempt_update_counts")
    if counts is not None:
        try:
            counts[channel] += 1
        except Exception:
            raw_state["_attempt_update_error"] = True


async def ticker_loop(exchange, symbol, raw_state, recorder=None, stream_generation=1):
    while True:
        ticker = await exchange.watch_ticker(symbol)
        _count_attempt_update(raw_state, "ticker_returns")

        ticker_received_ms = int(time.time() * 1000)
        if recorder is not None:
            ticker_received_monotonic_ns = time.monotonic_ns()
            recorder.record_ticker(symbol, stream_generation, ticker,
                                   ticker_received_ms, ticker_received_monotonic_ns)

        raw_state.update(
            best_bid=ticker["bid"],
            best_ask=ticker["ask"],
            bid_quantity=ticker["bidVolume"],
            ask_quantity=ticker["askVolume"],
            ticker_timestamp_ms=ticker["timestamp"],
            ticker_received_ms=ticker_received_ms,
        )

        best_bid = ticker["bid"]
        best_ask = ticker["ask"]
        ticker_timestamp_ms = ticker["timestamp"]

        if (
            ticker_timestamp_ms is not None
            and best_bid is not None
            and best_ask is not None
            and math.isfinite(best_bid)
            and math.isfinite(best_ask)
            and best_bid > 0
            and best_ask > 0
            and best_ask >= best_bid
        ):
            mid = best_bid + (best_ask - best_bid) / 2

            raw_state["ticker_history"].append(
                (ticker_timestamp_ms, mid)
            )


async def fetch_mexc_api_symbols(exchange):
    response = await exchange.spotPublicGetDefaultSymbols()

    api_symbols = response.get("data")

    if not isinstance(api_symbols, list):
        raise ValueError("MEXC defaultSymbols returned an invalid response.")

    return set(api_symbols)


async def depth_loop(exchange, symbol, raw_state, recorder=None, stream_generation=1):

    while True:
        order_book = await exchange.watch_order_book(symbol)
        _count_attempt_update(raw_state, "depth_returns")

        depth_received_ms = int(time.time() * 1000)
        if recorder is not None:
            depth_received_monotonic_ns = time.monotonic_ns()
            recorder.record_book(symbol, stream_generation, order_book,
                                 depth_received_ms, depth_received_monotonic_ns)

        if not raw_book_consumable(raw_state):
            continue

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

        "volatility_bps": None,
        "volatility_updated_ms": None,
        "volatility_mid_history": deque(maxlen=VOLATILITY_WINDOW_SIZE + 1),

        "entry_mid_alignment_counts": {
    "POST_TRADE": 0,
    "SAME_TIMESTAMP": 0,
    "PRE_TRADE_FRESH": 0,
    "PRE_TRADE_STALE": 0,
    "UNAVAILABLE": 0,
    },
        "entry_mid_alignment_last_status": None,
        "entry_mid_alignment_last_delta_ms": None,
        "ticker_history": deque(maxlen=ENTRY_MID_TICKER_HISTORY_SIZE),
        "post_trade_entry_mid_recovered": 0,
        "post_trade_entry_mid_unresolved": 0,
    }


def classify_entry_mid_alignment(ticker_timestamp_ms, trade_timestamp_ms, max_age_ms):
    if ticker_timestamp_ms is None or trade_timestamp_ms is None:
        return "UNAVAILABLE", None

    delta_ms = trade_timestamp_ms - ticker_timestamp_ms

    if delta_ms < 0:
        return "POST_TRADE", delta_ms

    if delta_ms == 0:
        return "SAME_TIMESTAMP", delta_ms

    if 0 < delta_ms <= max_age_ms:
        return "PRE_TRADE_FRESH", delta_ms

    if delta_ms > max_age_ms:
        return "PRE_TRADE_STALE", delta_ms
async def trade_loop(exchange, symbol, raw_state, trade_window, trade_events,
                     recorder=None, stream_generation=1):
    while True:
        trades = await exchange.watch_trades(symbol)
        _count_attempt_update(raw_state, "trade_returns")

        if recorder is not None:
            trade_received_ms = int(time.time() * 1000)
            trade_received_monotonic_ns = time.monotonic_ns()

        if not trades:
            continue

        if recorder is None:
            trade_received_ms = int(time.time() * 1000)

        for trade in trades:
            if recorder is not None:
                # One watch return is one receive boundary; keep individual trades.
                recorder.record_trade(symbol, stream_generation, trade,
                                      trade_received_ms, trade_received_monotonic_ns)
            exchange_timestamp_ms = trade["timestamp"]
            side = trade["side"]
            amount = trade["amount"]
            price = trade["price"]

            # 1. Diagnostica del ticker corrente rispetto al trade.
            alignment_status, alignment_delta_ms = classify_entry_mid_alignment(
                ticker_timestamp_ms=raw_state["ticker_timestamp_ms"],
                trade_timestamp_ms=exchange_timestamp_ms,
                max_age_ms=ENTRY_MID_MAX_AGE_MS,
            )

            raw_state["entry_mid_alignment_counts"][alignment_status] += 1
            raw_state["entry_mid_alignment_last_status"] = alignment_status
            raw_state["entry_mid_alignment_last_delta_ms"] = alignment_delta_ms

            # 2. Cerca un ticker sicuramente precedente al trade.
            if exchange_timestamp_ms is None:
                entry_mid = None
                entry_mid_delta_ms = None
            else:
                entry_mid, entry_mid_delta_ms = find_pre_trade_mid(
                    ticker_history=raw_state["ticker_history"],
                    trade_timestamp_ms=exchange_timestamp_ms,
                    max_age_ms=ENTRY_MID_MAX_AGE_MS,
                )

            # 3. Se il ticker corrente era post-trade, misura se la
            #    ticker history è riuscita a recuperare un entry_mid valido.
            if alignment_status == "POST_TRADE":
                if entry_mid is None:
                    raw_state["post_trade_entry_mid_unresolved"] += 1
                else:
                    raw_state["post_trade_entry_mid_recovered"] += 1

            # 4. Il flow continua a usare il contratto a 5 campi.
            flow_event = (
                trade_received_ms,
                exchange_timestamp_ms,
                side,
                amount,
                price,
            )

            # 5. Il trade event include il vero pre-trade entry_mid,
            #    oppure None se non è disponibile.
            trade_event = (
                trade_received_ms,
                exchange_timestamp_ms,
                side,
                amount,
                price,
                entry_mid,
            )

            # Optional consumer retention bound; fail before either append.
            # No maxlen eviction: original driver evidence remains explicit.
            retention = raw_state.get("trade_retention_limit")
            if retention is not None:
                if type(retention) is not int or retention < 1:
                    raise ValueError("positive trade retention limit required")
                if len(trade_window) >= retention or len(trade_events) >= retention:
                    raise ValueError("TRADE_RETENTION_CAPACITY_EXCEEDED")
            trade_window.append(flow_event)
            trade_events.append(trade_event)
            _count_attempt_update(raw_state, "trade_events")

        raw_state.update(
            trade_timestamp_ms=trades[-1]["timestamp"],
            trade_received_ms=trade_received_ms,
        )

def entry_mid_alignment_ratios(counts):
    total = sum(counts.values())

    if total == 0:
        return {status: 0.0 for status in counts}

    return {
        status: count / total
        for status, count in counts.items()
    }

def entry_mid_alignment_snapshot(raw_state):
        counts = raw_state["entry_mid_alignment_counts"]
        ratios = entry_mid_alignment_ratios(counts)

        return {
        "total": sum(counts.values()),
        "counts": counts.copy(),
        "ratios": ratios,
        "last_status": raw_state["entry_mid_alignment_last_status"],
        "last_delta_ms": raw_state["entry_mid_alignment_last_delta_ms"],
    }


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


def calculate_sampled_volatility_bps(mid_history, window_size: int) -> float | None:
    """Population sigma of consecutive log returns, in bps, over the latest window.

    Samples are (timestamp_ms, positive mid), strictly ordered in time. The caller
    supplies roughly equally spaced samples; gaps are not rescaled or backfilled.
    A valid incomplete window returns None, not zero.
    """
    if type(window_size) is not int or window_size <= 0:
        raise ValueError("window_size must be a positive integer")
    try:
        samples = list(mid_history)
    except TypeError as exc:
        raise ValueError(
            "mid_history must be an iterable of timestamp/mid pairs"
        ) from exc

    window = samples[-(window_size + 1) :]
    previous_timestamp = None
    for sample in window:
        if not isinstance(sample, (tuple, list)) or len(sample) != 2:
            raise ValueError("samples must be (timestamp_ms, mid) pairs")
        timestamp, mid = sample
        if not _is_finite_number(timestamp) or timestamp < 0:
            raise ValueError("timestamps must be finite nonnegative numbers")
        if previous_timestamp is not None and timestamp <= previous_timestamp:
            raise ValueError("sample timestamps must be strictly increasing")
        if not _is_finite_number(mid) or mid <= 0:
            raise ValueError("mid prices must be finite and positive")
        previous_timestamp = timestamp

    if len(window) < window_size + 1:
        return None

    returns = []
    for i in range(len(window) - 1):
        _, start_mid = window[i]
        _, end_mid = window[i + 1]
        ratio = end_mid / start_mid
        if not _is_finite_number(ratio) or ratio <= 0:
            raise ValueError("mid price ratio is outside the representable range")
        returns.append(10000 * math.log(ratio))

    mean = sum(returns) / len(returns)
    variance = sum((value - mean) ** 2 for value in returns) / len(returns)
    return math.sqrt(variance)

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


def update_volatility_sample(
    raw_state,
    sample_timestamp_ms: int,
    window_size: int = VOLATILITY_WINDOW_SIZE,
) -> float | None:
    """Sample the current mid even when the book has not changed."""

   
    if type(window_size) is not int or window_size <= 0:
        raise ValueError("window_size must be a positive integer")
    if type(sample_timestamp_ms) is not int or sample_timestamp_ms < 0:
        raise ValueError("sample_timestamp_ms must be a nonnegative integer")
    history = raw_state["volatility_mid_history"]
    if not isinstance(history, deque):
        raise ValueError("volatility_mid_history must be a deque")
    if history.maxlen is not None and history.maxlen < window_size + 1:
        raise ValueError("volatility_mid_history capacity must be at least window_size + 1")
    # Ignore wall-clock rollback/duplicates without changing the published state.
    # The pure calculator still rejects non-monotonic histories.
    if history and sample_timestamp_ms <= history[-1][0]:
        if history[-1][0] - sample_timestamp_ms > VOLATILITY_MAX_CLOCK_ROLLBACK_MS:
            history.clear()
            raw_state.update(volatility_bps=None, volatility_updated_ms=None)
            return None
        return raw_state["volatility_bps"]
        

    best_bid = raw_state["best_bid"]
    best_ask = raw_state["best_ask"]
    if (
        not _is_finite_number(best_bid)
        or not _is_finite_number(best_ask)
        or best_bid <= 0
        or best_ask <= 0
        or best_ask < best_bid
    ):
        return None

    mid = best_bid + (best_ask - best_bid) / 2
    sample = (sample_timestamp_ms, mid)
    # Validate before mutating the history or published estimate.
    volatility_bps = calculate_sampled_volatility_bps(
        [*history, sample], window_size=window_size
    )
    history.append(sample)
    raw_state.update(
        volatility_bps=volatility_bps,
        volatility_updated_ms=(
            sample_timestamp_ms if volatility_bps is not None else None
        ),
    )
    return volatility_bps

async def volatility_loop(raw_state):
    while True:
        await asyncio.sleep(
            VOLATILITY_SAMPLE_INTERVAL_SECONDS
        )

        sample_timestamp_ms = int(time.time() * 1000)

        update_volatility_sample(
            raw_state,
            sample_timestamp_ms,
        )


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
        _count_attempt_update(raw_state, "flow_recomputes")

        await asyncio.sleep(0.1)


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


def start_market_stream(exchange, symbol: str, recorder=None):
    """Return raw state, independent flow/event deques, and caller-owned tasks."""
    attributes = getattr(exchange, "__dict__", {})
    if attributes.get("id", getattr(type(exchange), "id", None)) == "mexc" and "book_supervisor" not in attributes:
        raise ValueError("MEXC streams require the repository-owned ValidatedMexc adapter")
    raw_state = create_raw_state()
    supervisor = attributes.get("book_supervisor")
    if supervisor is not None:
        supervisor.register(symbol, raw_state)
    trade_window = deque()
    trade_events = deque()

    recording_args = {} if recorder is None else {
        "recorder": recorder, "stream_generation": recorder.start_stream(symbol),
    }

    ticker_task = asyncio.create_task(ticker_loop(exchange, symbol, raw_state, **recording_args), name=f"{symbol}:ticker")
    depth_task = asyncio.create_task(depth_loop(exchange, symbol, raw_state, **recording_args), name=f"{symbol}:depth")
    trade_task = asyncio.create_task(trade_loop(exchange, symbol, raw_state, trade_window, trade_events, **recording_args), name=f"{symbol}:trade")
    flow_task = asyncio.create_task(flow_loop(raw_state, trade_window), name=f"{symbol}:flow")
    volatility_task = asyncio.create_task(volatility_loop(raw_state), name=f"{symbol}:volatility")

    tasks = [ticker_task, depth_task, trade_task, flow_task, volatility_task]

    return raw_state, trade_window, trade_events, tasks


async def start_market_streams(exchange, symbols, recorder=None):
    attributes = getattr(exchange, "__dict__", {})
    if attributes.get("id", getattr(type(exchange), "id", None)) == "mexc" and "book_supervisor" not in attributes:
        raise ValueError("MEXC streams require the repository-owned ValidatedMexc adapter")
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
                **({} if recorder is None else {"recorder": recorder}),
            )

            streams[symbol] = {
                "raw_state": raw_state,
                "trade_window": trade_window,
                "trade_events": trade_events,
                "tasks": tasks,
            }
            if recorder is not None:
                streams[symbol].update(symbol=symbol, recorder=recorder,
                                       stream_generation=recorder.generation_for(symbol),
                                       raw_recording_stopped=False)

    except Exception:
        if streams:
            await stop_market_streams(streams)

        raise

    return streams


async def stop_market_streams(streams) -> None:
    """Cancel and await all owned tasks, including already-failed tasks."""
    all_tasks = []

    for stream in streams.values():
        recorder = stream.get("recorder")
        if recorder is not None and not stream["raw_recording_stopped"]:
            failure = get_stream_failure(stream)
            if failure is not None:
                recorder.record_stream_failure(stream["symbol"], stream["stream_generation"], failure)
        all_tasks.extend(stream["tasks"])

    for task in all_tasks:
        task.cancel()

    await asyncio.gather(*all_tasks, return_exceptions=True)
    for stream in streams.values():
        recorder = stream.get("recorder")
        if recorder is not None and not stream["raw_recording_stopped"]:
            recorder.stop_stream(stream["symbol"], stream["stream_generation"])
            stream["raw_recording_stopped"] = True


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


def is_state_ready(raw_state) -> bool:
    if not raw_book_consumable(raw_state):
        return False
    return all(raw_state[field] is not None for field in REQUIRED_READY_FIELDS)
