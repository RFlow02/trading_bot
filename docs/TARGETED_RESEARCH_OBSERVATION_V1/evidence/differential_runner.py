"""Compare frozen synthetic Legacy and Balanced paths without acquisition."""
import asyncio
import json
from pathlib import Path
import socket
import sys
from unittest.mock import AsyncMock, patch


def guard(event, args):
    if event == "socket.connect":
        address = args[1]
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("external connection forbidden")
    if event == "socket.getaddrinfo" and args[0] not in ("127.0.0.1", "::1", "localhost", None):
        raise AssertionError("external DNS forbidden")


sys.addaudithook(guard)
root = Path(sys.argv[1]).resolve()
sys.path[0] = str(root)
from research import run_pair_selection as runner
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, profile, EXAMPLE


async def case(kind, balanced):
    argv = ["--selector-config", str(EXAMPLE), "--live-candidate-count", "2"]
    if balanced:
        argv += ["--discovery-policy", "BALANCED_DISCOVERY_V1"]
    args = runner.parser().parse_args(argv)
    exchange = OfflineValidatedMexc()
    for symbol, market in exchange.fixture_markets.items():
        market["base"] = symbol.split("/")[0]
    if kind == "prescreen_only":
        args.prescreen_only = True
    if kind == "empty":
        exchange.fixture_tickers = {}
    if kind == "bad_quote":
        exchange.fixture_tickers["A/USDT"]["ask"] = float("nan")
    if kind == "history":
        args.min_market_history_days = 10
    config, evidence = runner.load_selector_config(EXAMPLE)
    evidence["path"] = "research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json"
    windows = []
    async def observe(exchange, symbols, diagnostics, **kwargs):
        windows.append(list(symbols))
        for s in symbols:
            diagnostics[s] = dict(warmup_status="READY", sample_attempts=8, recorded_samples=8)
        if kind == "feed_error":
            diagnostics[symbols[0]]["runtime_stream_failure_reason"] = "frozen feed failure"
            raise OSError("frozen feed failure")
        if balanced and kind == "replacement" and len(windows) == 1:
            diagnostics[symbols[0]] = dict(warmup_status="FAILED",
                warmup_failure_reason="not ready and fresh within warm-up attempts")
            return [profile(s) for s in symbols[1:]]
        return [profile(s) for s in symbols]
    async def history(exchange, symbol, configuration):
        return dict(history_gate_status="PASS_HISTORY_PROVEN", failure_reason=None)
    with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=observe)), \
            patch.object(runner, "fetch_market_history_evidence", AsyncMock(side_effect=history)), \
            patch.object(runner, "utc_now", side_effect=["2026-10-17T00:00:00Z", "2026-10-17T00:00:02Z"]), \
            patch.object(runner, "utc_now_ms", return_value=1792195200000), \
            patch.object(runner, "monotonic", side_effect=[10., 12.]), \
            patch.object(runner, "git_head", return_value="FROZEN_DIFFERENTIAL"):
        result = await runner.run_selection(args, config, evidence, [], exchange=exchange)
    return dict(report=runner.strict_report(result), calls=exchange.calls, observation_calls=windows)


async def main():
    output = {}
    for balanced in (False, True):
        for kind in ("normal", "prescreen_only", "empty", "bad_quote", "history", "feed_error", "replacement"):
            if not balanced and kind == "replacement":
                continue
            output[("balanced" if balanced else "legacy") + "/" + kind] = await case(kind, balanced)
    return output


Path(sys.argv[2]).write_text(json.dumps(asyncio.run(main()), sort_keys=True, allow_nan=False, indent=1) + "\n", encoding="utf-8")
