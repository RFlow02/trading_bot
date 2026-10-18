"""Offline recorder throughput benchmark on real recorded schema-2 market events (no network).

python -B -s docs/MARKET_RESEARCH_PAIR_SELECTION_V2/evidence/recorder_benchmark.py CAPTURE.raw.jsonl OUTPUT.json [--records N]

The same records are replayed into three writers, each in a fresh directory, one at a time:
  PER_RECORD  one thread hop per record (the writer before batching; WRITE_BATCH=1)
  BATCHED     one thread hop per available batch (WRITE_BATCH=512), plain JSONL
  BATCHED_GZ  batched, deterministic gzip level 1 (the Research recorder file format)
Records are offered in bursts at the observed arrival order, as fast as the event loop allows: this measures writer
capacity (sustained records/s and backlog), not a live market rate. CPU is process CPU of the benchmark process.
"""
import argparse
import asyncio
import gzip
import json
from pathlib import Path
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from replay.replay_files.raw_market_recorder import RawMarketRecorder  # noqa: E402
from research.research_files.research_recording import GzipOutput  # noqa: E402


class GzipRecorder(RawMarketRecorder):
    def _open_output(self):
        return GzipOutput(self.path)

    def _write_record(self, output, record):
        from replay.replay_files.raw_market_models import raw_market_record_to_dict
        raw = (json.dumps(raw_market_record_to_dict(record), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")
        if output.write(raw) != len(raw):
            raise OSError("short write")


def load(path, limit):
    events = []
    with open(path, "rb") as source:
        for line in source:
            row = json.loads(line)
            kind, payload, timing = row["record_type"], row.get("payload"), row.get("timing") or {}
            if kind == "MARKET_TICKER":
                upstream = dict(bid=payload["best_bid"], ask=payload["best_ask"], bidVolume=payload["bid_quantity"],
                                askVolume=payload["ask_quantity"], id=payload.get("public_event_id"),
                                timestamp=timing.get("exchange_timestamp_ms"))
            elif kind == "MARKET_BOOK":
                upstream = dict(bids=payload["bids"], asks=payload["asks"], nonce=payload.get("nonce"),
                                timestamp=timing.get("exchange_timestamp_ms"))
            elif kind == "MARKET_TRADE":
                upstream = dict(side=payload["side"], price=payload["price"], amount=payload["quantity"],
                                id=payload.get("public_trade_id"), timestamp=timing.get("exchange_timestamp_ms"))
            else:
                continue
            events.append((kind, row["symbol"], upstream))
            if len(events) >= limit:
                break
    return events


async def run(cls, batch, path, events, burst=64):
    symbols = tuple(sorted({s for _, s, _ in events}))
    recorder = cls(path, symbols, len(events) + 100, session_id="benchmark")
    recorder.WRITE_BATCH = batch
    await recorder.start()
    generations = {s: recorder.start_stream(s) for s in symbols}
    method = dict(MARKET_TICKER=recorder.record_ticker, MARKET_BOOK=recorder.record_book,
                  MARKET_TRADE=recorder.record_trade)
    peak = 0
    cpu0, wall0 = time.process_time(), time.perf_counter()
    for i, (kind, symbol, upstream) in enumerate(events):
        assert method[kind](symbol, generations[symbol], upstream, 1, time.monotonic_ns())
        if i % burst == burst - 1:
            peak = max(peak, recorder._queue.qsize())
            await asyncio.sleep(0)
    for symbol, generation in generations.items():
        recorder.stop_stream(symbol, generation)
    health = await recorder.close()
    cpu, wall = time.process_time() - cpu0, time.perf_counter() - wall0
    return dict(records=len(events), wall_seconds=wall, cpu_seconds=cpu, records_per_second=len(events) / wall,
                peak_backlog=peak, complete=health.complete, dropped=recorder._dropped,
                file_bytes=Path(path).stat().st_size)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--records", type=int, default=40000)
    args = parser.parse_args()
    events = load(args.capture, args.records)
    results = {}
    with tempfile.TemporaryDirectory() as folder:
        for name, cls, batch, suffix in (("PER_RECORD", RawMarketRecorder, 1, ".jsonl"),
                                         ("BATCHED", RawMarketRecorder, 512, ".jsonl"),
                                         ("BATCHED_GZ", GzipRecorder, 512, ".jsonl.gz")):
            path = Path(folder) / (name + suffix)
            results[name] = asyncio.run(run(cls, batch, path, events))
            if suffix.endswith(".gz"):
                results[name]["uncompressed_bytes"] = len(gzip.decompress(path.read_bytes()))
            print(name, json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in results[name].items()}),
                  flush=True)
    args.output.write_text(json.dumps(dict(capture=str(args.capture), results=results), indent=1) + "\n",
                           encoding="utf-8")


if __name__ == "__main__":
    main()
