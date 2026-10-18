"""Offline dry run of the IOTX/ZK 600 s Targeted Research path (no network: audit hook refuses connections).

python -E -s -B targeted_iotx_zk_dry_run.py REPO SNAPSHOT_REPORT OUTPUT_JSON
Admission uses the real recorded MEXC metadata/tickers of SNAPSHOT_REPORT; the observer is replaced by a
synthetic one that fills the native buffers with 1200 samples per symbol (600 s / 0.5 s) through the real
build_pair_profile, so the report size, serialization and outcomes path are exercised end to end.
"""
import asyncio
import json
from pathlib import Path
import sys
import time
import tracemalloc


LOOPBACK = ("127.0.0.1", "::1", "localhost", None)


def guard(event, args):  # loopback only (asyncio's internal socket pair); any external address is refused
    if event == "socket.connect" and (not isinstance(args[1], tuple) or args[1][0] not in LOOPBACK):
        raise AssertionError("external connection forbidden in the dry run")
    if event == "socket.getaddrinfo" and args[0] not in LOOPBACK:
        raise AssertionError("external DNS forbidden in the dry run")


sys.addaudithook(guard)
root, snapshot_path, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(root))
from unittest.mock import patch

from market_data.market_files.market_observer import create_observation_buffer
from pair_selection.selector_files.pair_selector import build_pair_profile
from research import run_pair_selection as runner
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc

snapshot = json.loads(snapshot_path.read_bytes())["payload"]["discovery"]
TARGETS = ["IOTX/USDT", "ZK/USDT"]


class RecordedMexc(OfflineValidatedMexc):
    def __init__(self):
        super().__init__()
        self.fixture_markets = snapshot["raw_market_metadata"]
        self.fixture_tickers = snapshot["raw_tickers"]
        self.api = snapshot["api_symbols"]

    async def spotPublicGetDefaultSymbols(self):
        self.calls.append("public_default_symbols")
        return {"data": list(self.api)}


seen = {}


async def observe(exchange, symbols, diagnostics=None, sample_evidence=None, **kwargs):
    seen.update(symbols=list(symbols), **{k: kwargs[k] for k in ("sample_attempts", "sample_interval_seconds",
        "max_ticker_age_ms", "max_depth_age_ms", "max_flow_age_ms", "max_warmup_attempts", "markout_horizons")})
    profiles = []
    for symbol in symbols:
        n = kwargs["sample_attempts"]
        buffer = create_observation_buffer(symbol)
        mid = 0.01 if symbol.startswith("IOTX") else 0.1
        for i in range(n):
            t = i * kwargs["sample_interval_seconds"]
            buffer["spread_samples"].append((t, 8.0 + (i % 3)))
            buffer["bid_depth_samples"].append((t, 2000.0))
            buffer["ask_depth_samples"].append((t, 2100.0))
            buffer["mid_samples"].append((t, mid * (1 + 0.0001 * ((i % 7) - 3))))
        if sample_evidence is not None:
            sample_evidence[symbol] = dict(observation_buffer=buffer, markout_samples=None, post_fill_move_samples=None,
                                           post_fill_status="EMPTY", post_fill_reason="dry run: no fill proxies")
        diagnostics[symbol] = dict(status="PROFILE_BUILT", warmup_status="READY", sample_attempts=n, recorded_samples=n,
                                   skipped_not_ready=0, skipped_not_fresh=0)
        returns = [0.0001 * ((i % 5) - 2) for i in range(n - 1)]
        profiles.append(build_pair_profile(symbol, 0.0, (n - 1) * kwargs["sample_interval_seconds"],
            buffer["spread_samples"], buffer["bid_depth_samples"], buffer["ask_depth_samples"], returns,
            [abs(r) * 1e4 for r in returns], spread_threshold_bps=kwargs["spread_threshold_bps"],
            order_notional=kwargs["order_notional"], max_depth_participation_ratio=kwargs["max_depth_participation_ratio"],
            volatility_thresholds_bps=kwargs["volatility_thresholds_bps"],
            volatility_horizon_seconds=kwargs["volatility_horizon_seconds"],
            volatility_window_size=kwargs["volatility_window_size"]))
    return profiles


async def main():
    argv = ["--selector-config", str(root / "research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json"),
            "--target-symbols", *TARGETS, "--duration-seconds", "600"]
    args = runner.parser().parse_args(argv)
    config, evidence = runner.load_selector_config(args.selector_config)
    exchange = RecordedMexc()
    tracemalloc.start()
    started = time.perf_counter()
    with patch.object(runner, "observe_pair_profiles", side_effect=observe):
        report = await runner.run_selection(args, config, evidence, argv, exchange=exchange)
    strict = runner.strict_report(report)
    text = json.dumps(strict, indent=2, allow_nan=False)
    peak = tracemalloc.get_traced_memory()[1]
    targeted = strict["targeted_research"]
    result = dict(
        status=strict["metadata"]["status"], errors=strict["metadata"]["errors"], exchange_calls=exchange.calls,
        observer_parameters=seen, admission={r["symbol"]: (r["status"], r["reason"]) for r in targeted["admission"]},
        outcomes={r["symbol"]: dict(status=r["status"], reason=r["reason"], recorded=r["recorded_samples"],
                                    attempts=r["sample_attempts"]) for r in targeted["outcomes"]},
        windows=targeted["observation_windows"], retained_buffer_samples={
            s: len(v["observation_buffer"]["mid_samples"]) for s, v in targeted["sample_evidence"].items()},
        report_json_bytes=len(text.encode()), python_peak_traced_bytes=peak,
        processing_seconds=time.perf_counter() - started,
        snapshot=dict(path=str(snapshot_path), snapshot_at_ms=snapshot["snapshot_at_ms"]))
    output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "admission", "outcomes", "report_json_bytes",
                                             "python_peak_traced_bytes")}, indent=1))


asyncio.run(main())
