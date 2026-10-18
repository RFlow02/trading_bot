import asyncio
import math
import time
import ccxt

from market_data.market_files.market_state import MarketState, build_market_state
from market_data.market_files.book_integrity import raw_book_consumable

from market_data.market_files.mexc_client import (
    start_market_streams,
    stop_market_streams,
    get_stream_failure,
    is_state_ready,
    is_state_fresh,
    REQUIRED_READY_FIELDS,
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
    diagnostics=None,
    sample_evidence=None,
    attempt_telemetry=None,
    research_observation=None,
):
    """Observe existing profiles; optional diagnostics never change sampling or failures.

    Counters cover observation only (warm-up has its own count). Readiness and
    freshness skips can overlap. Coverage is available only from a built profile.
    """
    streams = {}
    if sample_evidence is not None:
        for symbol in symbols:
            sample_evidence[symbol] = dict(observation_buffer=None, markout_samples=None,
                post_fill_move_samples=None, post_fill_status="UNAVAILABLE",
                post_fill_reason="profile construction has not reached post-fill calculation")
    if diagnostics is not None:
        for symbol in symbols:
            diagnostics[symbol] = {
                "status": "NOT_STARTED", "sample_attempts": 0,
                "recorded_samples": 0, "skipped_not_ready": 0,
                "skipped_not_fresh": 0, "skipped_record_rejected": 0,
                "coverage_ratio": None, "warmup_attempts": 0,
                "warmup_status": "NOT_STARTED", "warmup_failure_reason": None,
                "runtime_stream_failure_reason": None,
                "profile_construction_status": "NOT_ATTEMPTED",
                "profile_construction_failure_reason": None,
            }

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
        if attempt_telemetry is not None:
            from market_data.market_files.attempt_telemetry import safe as telemetry_call
            telemetry_call(attempt_telemetry, "attach", streams)

        # =========================
        # CREATE BUFFERS
        # =========================

        buffers = {
            symbol: create_observation_buffer(symbol)
            for symbol in symbols
        }
        if sample_evidence is not None:
            for symbol, buffer in buffers.items():
                # Retain the observer's own samples, including partial buffers on failure.
                sample_evidence[symbol]["observation_buffer"] = buffer

        # =========================
        # WARM-UP
        # =========================

        warmed_symbols = set()
        warmup_started = time.monotonic() if diagnostics is not None else None
        now_ms = None
        if attempt_telemetry is not None:
            telemetry_call(attempt_telemetry, "phase", "WARMUP")

        for attempt_index in range(max_warmup_attempts):
            if attempt_telemetry is not None:
                cycle = telemetry_call(attempt_telemetry, "begin_cycle", "WARMUP", attempt_index, sample_interval_seconds)
            await asyncio.sleep(
                sample_interval_seconds
            )
            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "woke", cycle)

            now_ms = int(time.time() * 1000)

            if research_observation is not None:
                for symbol in symbols:
                    research_observation.capture(symbol, streams[symbol], now_ms, "WARMUP")
            for symbol in symbols:
                if symbol in warmed_symbols:
                    if attempt_telemetry is not None:
                        telemetry_call(attempt_telemetry, "evaluation_start", symbol)
                        telemetry_call(attempt_telemetry, "capture", cycle, symbol, streams[symbol]["raw_state"], now_ms,
                            (max_ticker_age_ms, max_depth_age_ms, max_flow_age_ms), None, None, len(buffers[symbol]["mid_samples"]))
                        telemetry_call(attempt_telemetry, "finish_attempt", cycle, symbol, buffers[symbol], "ALREADY_WARM_NOT_REEVALUATED")
                    continue

                raw_state = streams[symbol]["raw_state"]
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "evaluation_start", symbol)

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
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "capture", cycle, symbol, raw_state, now_ms,
                        (max_ticker_age_ms, max_depth_age_ms, max_flow_age_ms), ready, fresh, len(buffers[symbol]["mid_samples"]))
                    telemetry_call(attempt_telemetry, "finish_attempt", cycle, symbol, buffers[symbol],
                        "WARMUP_READY" if ready and fresh else "WARMUP_REJECTED")

                if ready and fresh:
                    warmed_symbols.add(symbol)
                elif research_observation is not None and research_observation.quotes_ready(raw_state, now_ms):
                    # Explicit Research capability mode only. Native ready/fresh
                    # tests and profile construction below remain unchanged.
                    warmed_symbols.add(symbol)
                    if diagnostics is not None:
                        diagnostics[symbol]["research_quotes_only_admission"] = True

                if diagnostics is not None:
                    diagnostics[symbol].update(
                        warmup_attempts=diagnostics[symbol]["warmup_attempts"] + 1,
                        warmup_status="READY" if ready and fresh else "WAITING",
                        warmup_last_ready=ready, warmup_last_fresh=fresh,
                    )

            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "end_cycle", cycle)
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

        if diagnostics is not None:
            warmup_duration = time.monotonic() - warmup_started
            for symbol in active_symbols:
                diagnostics[symbol]["status"] = "OBSERVING"
            for symbol in skipped_symbols:
                raw_state = streams[symbol]["raw_state"]
                reason = get_stream_failure(streams[symbol])
                diagnostics[symbol].update(
                    status="WARMUP_FAILED", warmup_status="FAILED",
                    warmup_failure_reason=reason or "not ready and fresh within warm-up attempts",
                    profile_construction_status="NOT_ATTEMPTED",
                    profile_construction_failure_reason="warm-up failed",
                    book_consumable=raw_book_consumable(raw_state),
                    missing_ready_fields=[field for field in REQUIRED_READY_FIELDS if raw_state.get(field) is None],
                    warmup_duration_seconds=warmup_duration,
                )
                for channel, clock in (("ticker", "ticker_received_ms"), ("depth", "depth_received_ms"), ("flow", "flow_updated_ms")):
                    received = raw_state.get(clock)
                    diagnostics[symbol][f"{channel}_age_ms"] = (
                        None if received is None or now_ms is None else now_ms - received
                    )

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

        if attempt_telemetry is not None:
            telemetry_call(attempt_telemetry, "phase", "OBSERVATION")
        for attempt_index in range(sample_attempts):
            if attempt_telemetry is not None:
                cycle = telemetry_call(attempt_telemetry, "begin_cycle", "OBSERVATION", attempt_index, sample_interval_seconds)
            await asyncio.sleep(
                sample_interval_seconds
            )
            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "woke", cycle)

            if diagnostics is not None:
                for symbol in active_symbols:
                    diagnostics[symbol]["sample_attempts"] += 1

            now_ms = int(time.time() * 1000)
            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "stream_start", cycle)

            (
                active_symbols,
                runtime_failures,
            ) = await remove_failed_streams(
                streams,
                active_symbols,
            )
            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "stream_end", cycle)
                if runtime_failures:
                    telemetry_call(attempt_telemetry, "fail", "STREAM_FAILURE", ",".join(runtime_failures))
                    for symbol in runtime_failures:
                        telemetry_call(attempt_telemetry, "failed_attempt", cycle, symbol, now_ms,
                            (max_ticker_age_ms, max_depth_age_ms, max_flow_age_ms), buffers[symbol])

            if runtime_failures:
                print(
                    "\nRuntime stream failures:"
                )

                for symbol, reason in (
                    runtime_failures.items()
                ):
                    if diagnostics is not None:
                        diagnostics[symbol].update(
                            status="STREAM_FAILED", runtime_stream_failure_reason=reason,
                            profile_construction_failure_reason="runtime stream failed",
                        )
                    print(
                        f"  DROP - {symbol}: {reason}"
                    )

            if not active_symbols:
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "end_cycle", cycle)
                break

            for symbol in active_symbols:
                raw_state = streams[
                    symbol
                ]["raw_state"]
                if research_observation is not None:
                    research_observation.capture(symbol, streams[symbol], now_ms, "OBSERVATION")
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "evaluation_start", symbol)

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
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "capture", cycle, symbol, raw_state, now_ms,
                        (max_ticker_age_ms, max_depth_age_ms, max_flow_age_ms), ready, fresh, len(buffers[symbol]["mid_samples"]))

                if diagnostics is not None:
                    diagnostics[symbol]["skipped_not_ready"] += int(not ready)
                    diagnostics[symbol]["skipped_not_fresh"] += int(not fresh)

                if not (ready and fresh):
                    if attempt_telemetry is not None:
                        telemetry_call(attempt_telemetry, "finish_attempt", cycle, symbol, buffers[symbol], "REJECTED_NATIVE")
                    continue

                state = build_market_state(
                    symbol=symbol,
                    raw_state=raw_state,
                    local_timestamp_ms=now_ms,
                )

                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "record_boundary", symbol, "callback_start")
                notify_market_state(state, on_market_state)
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "record_boundary", symbol, "callback_end")
                    telemetry_call(attempt_telemetry, "record_boundary", symbol, "record_start")

                record_market_state(
                    buffers[symbol],
                    state,
                )
                if attempt_telemetry is not None:
                    telemetry_call(attempt_telemetry, "record_boundary", symbol, "record_end")
                    telemetry_call(attempt_telemetry, "finish_attempt", cycle, symbol, buffers[symbol], "EVALUATED")

                if diagnostics is not None:
                    row = diagnostics[symbol]
                    recorded = len(buffers[symbol]["mid_samples"])
                    row["skipped_record_rejected"] += int(recorded == row["recorded_samples"])
                    row["recorded_samples"] = recorded

            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "stream_start", cycle)
            (
                active_symbols,
                final_runtime_failures,
            ) = await remove_failed_streams(
                streams,
                active_symbols,
            )
            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "stream_end", cycle)
                if final_runtime_failures:
                    telemetry_call(attempt_telemetry, "fail", "STREAM_FAILURE", ",".join(final_runtime_failures))
                telemetry_call(attempt_telemetry, "end_cycle", cycle)

            if final_runtime_failures:
                print(
                    "\nFinal runtime stream failures:"
                )

                for symbol, reason in (
                    final_runtime_failures.items()
                ):
                    if diagnostics is not None:
                        diagnostics[symbol].update(
                            status="STREAM_FAILED", runtime_stream_failure_reason=reason,
                            profile_construction_failure_reason="runtime stream failed",
                        )
                    print(
                        f"  DROP - {symbol}: {reason}"
                    )

        # =========================
        # BUILD PROFILES
        # =========================

        if attempt_telemetry is not None:
            telemetry_call(attempt_telemetry, "phase", "PROFILE_BUILD")
        profiles = []
        skipped_profiles = {}

        for symbol in active_symbols:
            buffer = buffers[symbol]
            if diagnostics is not None:
                diagnostics[symbol]["profile_construction_status"] = "BUILDING"

            sample_count = len(
                buffer["mid_samples"]
            )

            if sample_count == 0:
                skipped_profiles[
                    symbol
                ] = "no usable market samples"

                if diagnostics is not None:
                    diagnostics[symbol].update(
                        status="NO_USABLE_SAMPLES", profile_construction_status="SKIPPED",
                        profile_construction_failure_reason=skipped_profiles[symbol],
                    )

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

                if diagnostics is not None:
                    diagnostics[symbol].update(
                        status="PROFILE_BUILD_FAILED", profile_construction_status="SKIPPED",
                        profile_construction_failure_reason=skipped_profiles[symbol],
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

                if diagnostics is not None:
                    diagnostics[symbol].update(
                        status="PROFILE_BUILD_FAILED", profile_construction_status="SKIPPED",
                        profile_construction_failure_reason=skipped_profiles[symbol],
                    )

                continue

            # =====================
            # MARKOUT SAMPLES
            # =====================

            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "mark_start", "markout:"+symbol)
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
            if attempt_telemetry is not None:
                telemetry_call(attempt_telemetry, "mark_end", "markout:"+symbol)

            if sample_evidence is not None:
                has_samples = any(values for side in post_fill_move_samples.values() for values in side.values())
                sample_evidence[symbol].update(markout_samples=markout_samples,
                    post_fill_move_samples=post_fill_move_samples,
                    post_fill_status="AVAILABLE" if has_samples else "EMPTY",
                    post_fill_reason=None if has_samples else "no fill proxy with a matching future mid")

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
            if diagnostics is not None:
                diagnostics[symbol].update(
                    status="PROFILE_BUILT", profile_construction_status="BUILT",
                    coverage_ratio=getattr(profile, "coverage_ratio", None),
                )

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

    except Exception as error:
        if attempt_telemetry is not None:
            from market_data.market_files.attempt_telemetry import safe as telemetry_call
            telemetry_call(attempt_telemetry, "fail", "OBSERVER_ABORTED", type(error).__name__)
        if diagnostics is not None:
            for symbol in symbols:
                row = diagnostics[symbol]
                if row["profile_construction_status"] == "BUILDING":
                    row.update(status="PROFILE_BUILD_FAILED", profile_construction_status="FAILED",
                               profile_construction_failure_reason=f"{type(error).__name__}: {error}")
                elif row["status"] in ("NOT_STARTED", "OBSERVING"):
                    row.update(status="OBSERVATION_FAILED",
                               profile_construction_failure_reason=f"observation aborted: {type(error).__name__}: {error}")
        raise
    finally:
        if attempt_telemetry is not None:
            from market_data.market_files.attempt_telemetry import safe as telemetry_call
            telemetry_call(attempt_telemetry, "phase", None)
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
