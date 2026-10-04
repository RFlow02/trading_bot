import asyncio
import math
import time
import ccxt

from market_data.market_files.market_state import MarketState, build_market_state

from market_data.market_files.mexc_client import (
    start_market_streams,
    stop_market_streams,
    get_stream_failure,
    is_state_ready,
    is_state_fresh,
)

from pair_selection.selector_files.pair_metrics_updated import (
    fixed_horizon_returns,
    rolling_volatility,
    markout_curve,
    markout_profile,
    entry_edge_bps,
)

from pair_selection.selector_files.pair_selector import build_pair_profile

# Flow/OBI directional validation is research-only (see AGENTS.md);
# the observer only collects samples and delegates the analysis.
from research.research_files.directional_validation import (
    build_directional_sample,
    run_directional_validation,
    format_directional_validation,
)

from collections.abc import Callable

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


async def remove_failed_streams(
    streams,
    active_symbols,
):
    failures = {}

    for symbol in active_symbols:
        failure = get_stream_failure(
            streams[symbol]
        )

        if failure is not None:
            failures[symbol] = failure

    if not failures:
        return active_symbols, {}

    failed_streams = {
        symbol: streams[symbol]
        for symbol in failures
    }

    await stop_market_streams(
        failed_streams
    )

    for symbol in failures:
        del streams[symbol]

    remaining_symbols = [
        symbol
        for symbol in active_symbols
        if symbol not in failures
    ]

    return remaining_symbols, failures


def get_market_tick_size(exchange, symbol):
    if exchange.precisionMode != ccxt.TICK_SIZE:
        raise ValueError(
            "exchange precision mode must be TICK_SIZE"
        )

    market = exchange.market(symbol)

    precision = market.get("precision")

    if not isinstance(precision, dict):
        raise ValueError(
            f"Missing precision metadata for {symbol}"
        )

    tick_size = precision.get("price")

    if (
        tick_size is None
        or isinstance(tick_size, bool)
        or not isinstance(tick_size, (int, float))
        or tick_size <= 0
    ):
        raise ValueError(
            f"Invalid price tick size for {symbol}"
        )

    try:
        tick_size = float(tick_size)
    except OverflowError as exc:
        raise ValueError(f"Invalid price tick size for {symbol}") from exc

    if not math.isfinite(tick_size):
        raise ValueError(f"Invalid price tick size for {symbol}")

    return tick_size

async def observe_pair_profiles(
    exchange,
    symbols,
    sample_interval_seconds,
    sample_attempts,
    max_warmup_attempts,
    max_ticker_age_ms,
    max_depth_age_ms,
    max_flow_age_ms,
    volatility_horizon_seconds,
    volatility_window_size,
    max_return_lag_seconds,
    spread_threshold_bps,
    order_notional,
    max_depth_participation_ratio,
    volatility_thresholds_bps,
    max_gap_seconds,
    markout_horizons,
    markout_max_lag_seconds,
    on_market_state: Callable[[MarketState], None] | None = None,
    recorder=None,
):
    streams = {}

    try:
        # =========================
        # LOAD MARKET METADATA
        # =========================

        await exchange.load_markets()

        tick_sizes = {
            symbol: get_market_tick_size(exchange, symbol)
            for symbol in symbols
        }

        # =========================
        # START STREAMS
        # =========================

        streams = await start_market_streams(
            exchange,
            symbols,
            **({} if recorder is None else {"recorder": recorder}),
        )

        # =========================
        # CREATE BUFFERS
        # =========================

        buffers = {
            symbol: create_observation_buffer(symbol)
            for symbol in symbols
        }

        # =========================
        # WARM-UP
        # =========================

        warmed_symbols = set()

        for _ in range(max_warmup_attempts):
            await asyncio.sleep(
                sample_interval_seconds
            )

            now_ms = int(time.time() * 1000)

            for symbol in symbols:
                if symbol in warmed_symbols:
                    continue

                raw_state = streams[symbol]["raw_state"]

                ready = is_state_ready(
                    raw_state
                )

                fresh = is_state_fresh(
                    raw_state,
                    now_ms,
                    max_ticker_age_ms=max_ticker_age_ms,
                    max_depth_age_ms=max_depth_age_ms,
                    max_flow_age_ms=max_flow_age_ms,
                )

                if ready and fresh:
                    warmed_symbols.add(symbol)

            if len(warmed_symbols) == len(symbols):
                break

        active_symbols = [
            symbol
            for symbol in symbols
            if symbol in warmed_symbols
        ]

        skipped_symbols = [
            symbol
            for symbol in symbols
            if symbol not in warmed_symbols
        ]

        if not active_symbols:
            raise TimeoutError(
                "No pair completed the warm-up in time."
            )

        print("\nWarm-up completed.")
        print(
            "Active symbols:",
            len(active_symbols),
        )

        for symbol in active_symbols:
            print(
                "  READY -",
                symbol,
            )

        if skipped_symbols:
            print("\nSkipped symbols:")

            for symbol in skipped_symbols:
                print(
                    "  SKIP -",
                    symbol,
                )

            skipped_streams = {
                symbol: streams[symbol]
                for symbol in skipped_symbols
            }

            await stop_market_streams(
                skipped_streams
            )

            for symbol in skipped_symbols:
                del streams[symbol]

        # Scartiamo i trade raccolti durante
        # il warm-up.
        for symbol in active_symbols:
            streams[symbol][
                "trade_events"
            ].clear()

        # =========================
        # OBSERVATION
        # =========================

        for _ in range(sample_attempts):
            await asyncio.sleep(
                sample_interval_seconds
            )

            now_ms = int(time.time() * 1000)

            (
                active_symbols,
                runtime_failures,
            ) = await remove_failed_streams(
                streams,
                active_symbols,
            )

            if runtime_failures:
                print(
                    "\nRuntime stream failures:"
                )

                for symbol, reason in (
                    runtime_failures.items()
                ):
                    print(
                        f"  DROP - {symbol}: {reason}"
                    )

            if not active_symbols:
                break

            for symbol in active_symbols:
                raw_state = streams[
                    symbol
                ]["raw_state"]

                trade_events = streams[
                    symbol
                ]["trade_events"]

                # Ogni trade viene consumato
                # una sola volta.
                consume_trade_events(
                    buffers[symbol],
                    trade_events,
                )

                ready = is_state_ready(
                    raw_state
                )

                fresh = is_state_fresh(
                    raw_state,
                    now_ms,
                    max_ticker_age_ms=max_ticker_age_ms,
                    max_depth_age_ms=max_depth_age_ms,
                    max_flow_age_ms=max_flow_age_ms,
                )

                if not (ready and fresh):
                    continue

                state = build_market_state(
                    symbol=symbol,
                    raw_state=raw_state,
                    local_timestamp_ms=now_ms,
                )

                notify_market_state(state, on_market_state)

                record_market_state(
                    buffers[symbol],
                    state,
                )

            (
                active_symbols,
                final_runtime_failures,
            ) = await remove_failed_streams(
                streams,
                active_symbols,
            )

            if final_runtime_failures:
                print(
                    "\nFinal runtime stream failures:"
                )

                for symbol, reason in (
                    final_runtime_failures.items()
                ):
                    print(
                        f"  DROP - {symbol}: {reason}"
                    )

        # =========================
        # BUILD PROFILES
        # =========================

        profiles = []
        skipped_profiles = {}

        for symbol in active_symbols:
            buffer = buffers[symbol]

            sample_count = len(
                buffer["mid_samples"]
            )

            if sample_count == 0:
                skipped_profiles[
                    symbol
                ] = "no usable market samples"

                continue

            if not (
                len(
                    buffer[
                        "spread_samples"
                    ]
                )
                == sample_count
                == len(
                    buffer[
                        "bid_depth_samples"
                    ]
                )
                == len(
                    buffer[
                        "ask_depth_samples"
                    ]
                )
            ):
                raise ValueError(
                    f"Inconsistent observation "
                    f"buffer for {symbol}."
                )

            # =====================
            # DIRECTIONAL VALIDATION (research-only)
            # =====================

            directional_validation_profile = run_directional_validation(
                directional_samples=buffer["directional_samples"],
                mid_samples=buffer["mid_samples"],
                max_lag_seconds=max_return_lag_seconds,
                tick_size=tick_sizes[symbol],
            )

            print(
                format_directional_validation(
                    symbol,
                    directional_validation_profile,
                )
            )

            # =====================
            # RETURNS
            # =====================

            returns = fixed_horizon_returns(
                buffer["mid_samples"],
                horizon_seconds=(
                    volatility_horizon_seconds
                ),
                max_lag_seconds=(
                    max_return_lag_seconds
                ),
            )

            if not returns:
                skipped_profiles[symbol] = (
                    "no valid fixed-horizon "
                    "returns"
                )

                continue

            # =====================
            # VOLATILITY
            # =====================

            volatilities = rolling_volatility(
                returns,
                window_size=(
                    volatility_window_size
                ),
            )

            if not volatilities:
                skipped_profiles[symbol] = (
                    "no rolling volatility values"
                )

                continue

            # =====================
            # MARKOUT SAMPLES
            # =====================

            markout_samples = (
                build_markout_samples(
                    fill_proxy_samples=buffer[
                        "fill_proxy_samples"
                    ],
                    mid_samples=buffer[
                        "mid_samples"
                    ],
                    horizons=(
                        markout_horizons
                    ),
                    max_lag_seconds=(
                        markout_max_lag_seconds
                    ),
                )
            )

            # =====================
            # MARKOUT STATISTICS
            # =====================

            markout_stats = markout_profile(
                markout_samples["BID"],
                markout_samples["ASK"],
            )

            # =====================
            # POST-FILL MOVE
            # =====================

            post_fill_move_samples = (
                build_post_fill_move_samples(
                    fill_proxy_samples=buffer[
                        "fill_proxy_samples"
                    ],
                    mid_samples=buffer[
                        "mid_samples"
                    ],
                    horizons=(
                        markout_horizons
                    ),
                    max_lag_seconds=(
                        markout_max_lag_seconds
                    ),
                )
            )

            post_fill_move_stats = (
                markout_profile(
                    post_fill_move_samples[
                        "BID"
                    ],
                    post_fill_move_samples[
                        "ASK"
                    ],
                )
            )

            # =====================
            # PAIR PROFILE
            # =====================

            profile = build_pair_profile(
                symbol=symbol,
                window_start=buffer[
                    "window_start"
                ],
                window_end=buffer[
                    "window_end"
                ],
                spread_samples=buffer[
                    "spread_samples"
                ],
                bid_depth_samples=buffer[
                    "bid_depth_samples"
                ],
                ask_depth_samples=buffer[
                    "ask_depth_samples"
                ],
                returns=returns,
                volatilities=volatilities,
                spread_threshold_bps=(
                    spread_threshold_bps
                ),
                order_notional=(
                    order_notional
                ),
                max_depth_participation_ratio=(
                    max_depth_participation_ratio
                ),
                volatility_thresholds_bps=(
                    volatility_thresholds_bps
                ),
                volatility_horizon_seconds=(
                    volatility_horizon_seconds
                ),
                volatility_window_size=(
                    volatility_window_size
                ),
                max_gap_seconds=(
                    max_gap_seconds
                ),
                markout_profile=(
                    markout_stats
                ),
                post_fill_move_profile=(
                    post_fill_move_stats
                ),
            )

            profiles.append(profile)

        # =========================
        # FINAL VALIDATION
        # =========================

        if skipped_profiles:
            print(
                "\nProfiles skipped:"
            )

            for symbol, reason in (
                skipped_profiles.items()
            ):
                print(
                    f"  SKIP - "
                    f"{symbol}: {reason}"
                )

        if not profiles:
            raise ValueError(
                "No valid pair profiles "
                "could be built."
            )

        return profiles

    finally:
        if streams:
            await stop_market_streams(
                streams
            )


def notify_market_state(state: MarketState, on_market_state: Callable[[MarketState], None] | None,) -> None:
    if on_market_state is None:
        return 


    if not isinstance(state, MarketState):
        raise ValueError("state must be a MarketState")

    on_market_state(state)
