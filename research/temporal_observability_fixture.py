"""Explicitly synthetic offline events for differential qualification, never an exchange adapter."""
from collections import deque
import contextlib
from dataclasses import asdict
import io
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import ccxt

from market_data.market_files import market_observer as observer
from market_data.market_files.attempt_telemetry import AttemptTelemetry, process_memory
from market_data.market_files.mexc_client import create_raw_state
from pair_selection.selector_files.pair_selector import select_pairs
from research.run_pair_selection import parser, observation_parameters, load_selector_config

SYMBOLS = ("IOTX/USDT", "ZK/USDT")
CONFIG = Path(__file__).resolve().parents[1]/"research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json"


class VirtualClock:
    """All zeros below are deterministic simulation inputs, not measured CPU/RAM."""
    def __init__(self):
        self.ns = 0

    scope = "SIMULATED_FIXTURE_CLOCKS"

    def cost_ns(self):
        return 0

    def monotonic_ns(self):
        return self.ns

    def wall_ms(self):
        return int(self.wall_seconds()*1000)

    def wall_seconds(self):
        return 1792312776.0+self.ns/1e9

    def process_ns(self):
        return 0

    def thread_ns(self):
        return 0

    def memory(self):
        return None


class MeasuredCPUClock(VirtualClock):
    cost_ns = staticmethod(time.perf_counter_ns)
    process_ns = staticmethod(time.process_time_ns)
    thread_ns = staticmethod(time.thread_time_ns)
    memory = staticmethod(process_memory)


async def run_fixture(output=None, *, interval=.5, attempts=40, clock=None, real_yield_seconds=0.,
                      telemetry_options=None, adversarial=True, callback=None, native_error=False):
    """Use native recording, profiles, Selector, and deterministic clock/feed snapshots.

    Native stream lifecycle/sleeps are replaced; no live adapter is constructed.
    Optional real idle is benchmark harness pacing, not a 200/500 ms live session.
    """
    clock = clock or VirtualClock()
    exchange = SimpleNamespace(precisionMode=ccxt.TICK_SIZE, load_markets=AsyncMock(return_value={}),
                              market=lambda symbol: {"precision": {"price": .0001}})
    streams = {s: dict(raw_state=create_raw_state(), trade_window=deque(), trade_events=deque(), tasks=[]) for s in SYMBOLS}
    parameters = observation_parameters(parser().parse_args(["--selector-config", str(CONFIG)]), attempts)
    parameters.update(sample_interval_seconds=interval, max_warmup_attempts=round(30/interval))
    config, config_evidence = load_selector_config(CONFIG)
    original_sleep = observer.asyncio.sleep
    iteration = 0

    async def sleep(seconds):
        nonlocal iteration
        iteration += 1
        clock.ns += round(seconds*1e9)
        now = clock.wall_ms()
        for symbol, stream in streams.items():
            raw = stream["raw_state"]
            mid = 100.+(iteration//2)*.001
            raw.update(best_bid=mid-.025, best_ask=mid+.025, bid_quantity=1., ask_quantity=2.,
                bid_depth=2000., ask_depth=2100., buy_volume_5s=.5, sell_volume_5s=.4,
                ticker_timestamp_ms=now, ticker_received_ms=now, depth_timestamp_ms=now, depth_received_ms=now,
                trade_timestamp_ms=now, trade_received_ms=now, flow_updated_ms=now)
            counts = raw.get("_attempt_update_counts")
            if counts is not None:
                for name in counts:
                    counts[name] += 2 if name == "trade_events" else 1
            if adversarial and iteration in (5, 9, 13):
                raw["ticker_received_ms"] = now-2001
                if iteration == 9:
                    raw["depth_received_ms"] = now-2001
            if adversarial and iteration == 7:
                raw["best_ask"] = mid-.05  # native record veto, without weakening ready/fresh
            if native_error and iteration == 11:
                raw["bid_quantity"] = -1.  # native directional validation raises
            if iteration % 4 == 0:
                for side in ("buy", "sell"):
                    stream["trade_events"].append((now, now, side, 1., mid, mid))
        if real_yield_seconds and iteration % 16 == 0:
            await original_sleep(real_yield_seconds)

    telemetry = AttemptTelemetry(output, session_id="DETERMINISTIC_OFFLINE_FIXTURE", clock=clock,
                                 **(telemetry_options or {})) if output is not None else None
    evidence, diagnostics = {}, {}
    try:
        with patch.object(observer, "start_market_streams", AsyncMock(return_value=streams)), \
                patch.object(observer, "stop_market_streams", AsyncMock()), \
                patch.object(observer.asyncio, "sleep", side_effect=sleep), \
                patch.object(observer.time, "time", side_effect=clock.wall_seconds), \
                patch("socket.socket.connect", side_effect=AssertionError("fixture forbids network")), \
                patch("socket.socket.connect_ex", side_effect=AssertionError("fixture forbids network")), \
                patch("socket.create_connection", side_effect=AssertionError("fixture forbids network")), \
                patch("socket.getaddrinfo", side_effect=AssertionError("fixture forbids DNS")), \
                contextlib.redirect_stdout(io.StringIO()):
            profiles = await observer.observe_pair_profiles(exchange, SYMBOLS, diagnostics=diagnostics,
                sample_evidence=evidence, on_market_state=callback,
                **({} if telemetry is None else {"attempt_telemetry":telemetry}), **parameters)
    except BaseException:
        if telemetry is not None:
            telemetry.close(completed=False)
        raise
    report = dict(metadata=dict(execution_mode="TARGETED_RESEARCH", status="COMPLETE",
            dataset_kind="SYNTHETIC_DETERMINISTIC_NOT_MEXC", git_head=None),
        configuration=dict(observation=parameters, requested_duration_seconds=interval*attempts,
                           selector_config=config_evidence),
        live_observation_symbols=list(SYMBOLS), observation_diagnostics=diagnostics,
        profiles=[asdict(p) for p in profiles], selector_results=[asdict(r) for r in select_pairs(profiles, config)],
        targeted_research=dict(sample_evidence=evidence))
    if telemetry is not None:
        report["attempt_telemetry"] = dict(telemetry.close(), sidecar=str(Path(output).resolve()))
    return report
