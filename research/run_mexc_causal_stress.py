"""Workspace experiment: bounded original-wire bursts through the actual driver."""
import asyncio
import json
import statistics
import time
import tracemalloc

from market_data.market_tests.test_mexc_causal_driver import active, driver, drain
from market_data.market_tests.test_mexc_d1_decoder import deal, wrapper
from market_data.market_files.mexc_feed_evidence import FeedEvidenceError
from research.run_mexc_causal_probe import output_directory

def describe(values):
    ordered = sorted(values)
    return dict(n=len(values), mean_ns=statistics.mean(values), p50_ns=statistics.median(values),
                p95_ns=ordered[int((len(ordered)-1)*.95)], max_ns=max(values))

async def benchmark(output):
    e, c = driver(max_frames=64)
    await active(e, c); drain(e)
    timings, count = [], 2048
    tracemalloc.start(); base_current, _ = tracemalloc.get_traced_memory(); start = time.perf_counter_ns()
    try:
        for batch in range(64):
            for item in range(32):
                raw = wrapper(deal(trade_id=f'burst-{batch}-{item}'))
                before = time.perf_counter_ns(); e.handle_message(c, raw)
                timings.append(time.perf_counter_ns()-before)
            assert e.backlog == 32
            events = drain(e)
            assert len(events) == 32
            await asyncio.sleep(0)  # Consumer runs only after each fixed burst.
        elapsed = time.perf_counter_ns()-start
        current, peak = tracemalloc.get_traced_memory()
        result = dict(successful_frames=count, burst_size=32, output_capacity=64,
            elapsed_seconds=elapsed/1e9, throughput_frames_s=count/(elapsed/1e9), callback=describe(timings),
            traced_current_bytes=current, traced_peak_bytes=peak, traced_baseline_bytes=base_current,
            metrics=dict(e.metrics), backlog_after_drain=e.backlog, held_bytes_after_drain=e.held_bytes,
            paper_qualified=e.paper_qualified)
    finally:
        tracemalloc.stop(); await e.close()
    e, c = driver(max_frames=64)
    try:
        for i in range(64): e.handle_message(c, wrapper(deal(trade_id=f'slow-{i}')))
        try: e.handle_message(c, wrapper(deal(trade_id='excess')))
        except FeedEvidenceError as error: result['slow_consumer_failure'] = str(error)
        else: raise AssertionError('missing overflow rejection')
        records = drain(e)
        result['slow_consumer_finalized_sequences'] = [x.receipt.sequence for x in records]
        result['slow_consumer_metrics'] = dict(e.metrics)
    finally: await e.close()
    path = output / 'stress_result.json'
    path.write_text(json.dumps(result, indent=2), encoding='utf-8'); print(json.dumps(result))

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    asyncio.run(benchmark(output_directory(args.output)))
