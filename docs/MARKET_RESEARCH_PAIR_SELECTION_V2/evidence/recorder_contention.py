"""Root-cause experiment: recorder queue under a busy event loop (GIL contention), offline, real recorded events.

python -B -s docs/MARKET_RESEARCH_PAIR_SELECTION_V2/evidence/recorder_contention.py CAPTURE.raw.jsonl OUTPUT.json

Arrivals are paced in 20 ms ticks at a target rate; before each record the loop thread spins for the time that makes
it busy 25/50/80% of the wall clock (feed parsing and observer work, holding the GIL), then yields once per record
like a socket callback. The queue holds 256 records, the Research cap. Compared: one thread hop per record
(WRITE_BATCH=1, the writer before this review) and one hop per available batch (WRITE_BATCH=512).
A synthetic load model on one machine: it locates the failure mechanism, it is not a live capacity certificate.
"""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from replay.replay_files.raw_market_recorder import RawMarketRecorder  # noqa: E402
from recorder_benchmark import load  # noqa: E402


def spin(us):
    end = time.perf_counter_ns() + us * 1000
    while time.perf_counter_ns() < end:
        pass


async def run(events, batch, work_us, rate, path, capacity=256, tick=.02):
    symbols = tuple(sorted({s for _, s, _ in events}))
    recorder = RawMarketRecorder(path, symbols, capacity, session_id='contention')
    recorder.WRITE_BATCH = batch
    await recorder.start()
    generations = {s: recorder.start_stream(s) for s in symbols}
    method = dict(MARKET_TICKER=recorder.record_ticker, MARKET_BOOK=recorder.record_book,
                  MARKET_TRADE=recorder.record_trade)
    peak, start = 0, time.perf_counter()
    per_tick, i, deadline = max(1, round(rate * tick)), 0, time.perf_counter()
    while i < len(events):
        for kind, symbol, upstream in events[i:i + per_tick]:
            spin(work_us)
            method[kind](symbol, generations[symbol], upstream, 1, time.monotonic_ns())
            peak = max(peak, recorder._queue.qsize())
            await asyncio.sleep(0)
        i += per_tick
        deadline += tick
        await asyncio.sleep(max(0., deadline - time.perf_counter()))
    offered = len(events) / (time.perf_counter() - start)
    for symbol, generation in generations.items():
        recorder.stop_stream(symbol, generation)
    await recorder.close()
    return dict(write_batch=batch, target_records_per_s=rate, loop_busy_share=round(rate * work_us / 1e6, 2),
                loop_work_us_per_record=work_us, offered_records_per_s=round(offered), peak_backlog=peak,
                dropped=recorder._dropped, dropped_ratio=round(recorder._dropped / len(events), 4))


def main():
    capture, output = Path(sys.argv[1]), Path(sys.argv[2])
    events = load(capture, 3000)
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for rate in (200, 1000, 3000):
            for share in (.25, .5, .8):
                work = round(share / rate * 1e6)
                for batch in (1, 512):
                    row = asyncio.run(run(events, batch, work, rate, Path(folder) / f'{batch}_{rate}_{work}.jsonl'))
                    print(json.dumps(row), flush=True)
                    rows.append(row)
    output.write_text(json.dumps(dict(capture=str(capture), records=len(events), queue_capacity=256,
                                      switch_interval_s=sys.getswitchinterval(), rows=rows), indent=1) + '\n',
                      encoding='utf-8')


if __name__ == '__main__':
    main()
