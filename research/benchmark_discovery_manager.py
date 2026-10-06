"""Synthetic offline benchmark; temporary 1500-market universe, 501 events."""

from datetime import timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import tracemalloc

from research.discovery_manager import build_plan
from research.research_files.discovery_gate import campaign_configuration
from research.research_files.discovery_state import Registry, encoded, replay, stamp, utc


def benchmark():
    now = utc("2026-10-06T12:00:00Z")
    config = campaign_configuration(30)
    with TemporaryDirectory() as directory:
        registry = Registry(directory)
        creation = registry.append("CAMPAIGN_CREATED", "synthetic", now,
                                   details={"configuration": config})
        # Build synthetic persisted input outside the measured region; no real state.
        rows = [{"symbol": f"S{index:04d}/USDT", "prescreen_rank": index + 1,
                 "spread_bps": 20, "quote_volume": 500000} for index in range(1500)]
        prototype = registry.append("SYMBOL_PROFILED", "synthetic", now,
            symbol=rows[0]["symbol"], details={"batch_id": "synthetic"})
        records = [creation]
        for index in range(500):
            records.append({**prototype, "event_id": f"synthetic-{index}", "symbol": rows[index]["symbol"]})
        registry.path.write_bytes(b"".join(json.dumps(r, sort_keys=True).encode() + b"\n" for r in records))
        cache = {"cache_schema_version": 1, "history": {}, "universe": {
            "evidence_at_utc": stamp(now), "markets": {r["symbol"]: {"eligible": True} for r in rows}}}
        identity = {"path": "synthetic-prescreen.json", "sha256": "0" * 64,
                    "generated_at_utc": stamp(now), "source_id": "synthetic"}
        tracemalloc.start()
        started = perf_counter()
        events = registry.load()
        loaded = perf_counter()
        state = replay(events, now, config, "synthetic")
        replayed = perf_counter()
        plan = build_plan(events, "synthetic", rows, identity, 1500, cache, now, 5)
        planned = perf_counter()
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return {"universe_markets": len(rows), "registry_events": len(events), "state_symbols": len(state),
            "registry_load_ms": (loaded - started) * 1000, "replay_ms": (replayed - loaded) * 1000,
            "batch_plan_ms": (planned - replayed) * 1000, "peak_measured_mib": peak / 1024**2,
            "selected_symbols": plan["selected_symbols"], "skipped_counts": plan["skipped_counts"],
            "scope": "synthetic offline; memory includes registry load/replay/plan allocations, excludes fixture/cache construction; no exchange latency"}


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, indent=2, allow_nan=False))
