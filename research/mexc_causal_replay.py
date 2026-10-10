"""Replay one bounded public probe through the same native book/driver offline.

The semantic digest includes source/order/raw/disposition, not CPU timings.
This is not Paper replay or a durable journal/seal verification authority.
"""
import asyncio
from dataclasses import replace
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from market_data.market_files.mexc_feed_evidence import MexcFrameBuffer, ReceiveClock


class ReplayClock:
    """Only the actual recorded callback receipt is reused; work clocks differ."""
    def __init__(self): self.current = ReceiveClock(0, 0, 0); self.next_receipt = None
    def __call__(self):
        if self.next_receipt is not None:
            self.current, self.next_receipt = self.next_receipt, None
        else:
            self.current = replace(self.current, wall_ns=self.current.wall_ns + 10,
                monotonic_before_ns=self.current.monotonic_after_ns + 9,
                monotonic_after_ns=self.current.monotonic_after_ns + 10)
        return self.current


def read_evidence(directory):
    directory = Path(directory).resolve()
    def load(name, max_bytes):
        path = directory / name
        if path.stat().st_size > max_bytes: raise ValueError("replay metadata size exceeded")
        return json.loads(path.read_text(encoding="utf-8"))
    result = load("result.json", 4 * 1024 * 1024)
    rows = load("receipts.json", 1024 * 1024)
    if not 0 < len(rows) <= 1024: raise ValueError("replay receipt count exceeded")
    if result.get("mode") != "DRIVER" or result.get("stop_reason") != "ACTIVE_WINDOW" or result.get("driver_failure"):
        raise ValueError("only a successful driver probe can certify semantic replay")
    snapshots = result["snapshots"]
    if len(snapshots) != 1 or snapshots[0]["outcome"] != "RECEIVED":
        raise ValueError("one successful authoritative seed required")
    snapshot = snapshots[0]["snapshot"]
    if any(len(snapshot[side]) > 8192 for side in ("bids", "asks")):
        raise ValueError("snapshot level bound exceeded")
    validating = [x for x in result["events"] if x["state"] == "VALIDATING"]
    if len(validating) != 1: raise ValueError("one native seed transition required")
    seed_after = sum(row["clock"]["monotonic_after_ns"] <= validating[0]["monotonic_ns"] for row in rows)
    if not 0 < seed_after <= len(rows): raise ValueError("missing bootstrap scheduling evidence")
    total, frames = 0, []
    for index, row in enumerate(rows, 1):
        if (row["sequence"] != index or row["provenance"] != "CCXT_SHARED_CLIENT"
                or row["transport_generation"] != 1 or row["source_id"] != result["source_id"]):
            raise ValueError("replay receipt provenance/order differs")
        path = (directory / row["file"]).resolve()
        if directory not in path.parents: raise ValueError("frame path escapes evidence directory")
        if path.stat().st_size != row["bytes"] or not 0 < row["bytes"] <= 1024 * 1024:
            raise ValueError("replay original frame size differs")
        total += row["bytes"]
        if total > 16 * 1024 * 1024: raise ValueError("replay capture size exceeded")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != row["sha256"]: raise ValueError("replay raw hash differs")
        frames.append((ReceiveClock(**row["clock"]), raw))
    return result, snapshot, seed_after, frames


async def replay_directory(directory):
    result, snapshot, seed_after, frames = read_evidence(directory)
    clock = ReplayClock()
    e = MexcCausalDriver(frame_buffer=MexcFrameBuffer(result["source_id"], provenance="CCXT_SHARED_CLIENT"),
                         clock_sampler=clock)
    market = dict(id="ETHUSDT", symbol="ETH/USDT", base="ETH", quote="USDT", spot=True,
                  type="spot", contract=False, precision=dict(amount=0.001, price=0.01))
    e.set_markets([market])
    c = SimpleNamespace(connection=object(), gunzip=False, inflate=False, decompressBinary=False,
                        subscriptions={"orderbook:ETH/USDT": {}}, futures={}, rejections={})
    c.resolve = lambda value, key: None
    c.reject = lambda error, key: None
    e.book_supervisor.attach_transport(c)
    async def fetch(*args, **kwargs): return snapshot
    e.fetch_order_book = fetch
    # The evidence supplies the precise seed point; prevent an offline timer
    # from adding a second bootstrap at CCXT's normal 25 cached depth messages.
    e.options["watchOrderBook"]["snapshotDelay"] = 1025
    sequences, last_digest = [], None
    def drain():
        nonlocal last_digest
        while e._output:
            event = e.pop_event(); sequences.append(event.receipt.sequence); last_digest = event.prefix_sha256
    try:
        for index, (receive, raw) in enumerate(frames, 1):
            clock.next_receipt = receive
            e.handle_message(c, raw)
            if index == seed_after: await e.load_order_book(c, "orderbook:ETH/USDT", "ETH/USDT")
            drain()
        if e.failure or sequences != list(range(1, len(frames) + 1)) or last_digest != result["driver_digest"]:
            raise ValueError("semantic replay prefix differs: " + str(e.failure))
        return dict(frames=len(frames), seed_after_receipt=seed_after, prefix_sha256=last_digest,
                    book_nonce=e.orderbooks["ETH/USDT"]["nonce"], active=e.book_supervisor.consumable("ETH/USDT"),
                    metrics=dict(e.metrics), paper_replay=False)
    finally: await e.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("directory")
    print(json.dumps(asyncio.run(replay_directory(parser.parse_args().directory)), indent=2))
