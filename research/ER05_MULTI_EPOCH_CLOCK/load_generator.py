"""Declared, measured background load for a physical-cadence run (qualification protocol section 6).

CPU: N worker processes in a tight arithmetic loop. I/O: one thread rewriting a fixed-size file in place at
a target rate with fsync after every block, so disk usage stays bounded. Every second it appends the work
actually done (CPU loop iterations, bytes written and synced) to an NDJSON log; it stops when the stop file
appears. The load is local and synthetic: no network, no repository files.

Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.load_generator --output LOG --stop-file PATH
       --cpu-workers N --io-mb-per-s X --scratch DIR
"""
import argparse
import json
import multiprocessing
import os
from pathlib import Path
import threading
import time

BLOCK = 1 << 20
FILE_BLOCKS = 64  # 64 MiB rewritten in place


def burn(counter, stop):
    local = 0
    while not stop.is_set():
        for _ in range(100_000):
            local = (local * 1103515245 + 12345) & 0x7FFFFFFF
        with counter.get_lock():
            counter.value += 1


def write(path, rate, totals, stop):
    block, interval, position = os.urandom(BLOCK), BLOCK / (rate * (1 << 20)), 0
    with Path(path).open("wb") as output:
        while not stop.is_set():
            started = time.perf_counter()
            output.seek(position * BLOCK)
            output.write(block)
            output.flush()
            os.fsync(output.fileno())
            totals["bytes"] += BLOCK
            position = (position + 1) % FILE_BLOCKS
            time.sleep(max(0.0, interval - (time.perf_counter() - started)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--stop-file", required=True)
    parser.add_argument("--cpu-workers", type=int, required=True)
    parser.add_argument("--io-mb-per-s", type=float, required=True)
    parser.add_argument("--scratch", required=True)
    args = parser.parse_args()
    stop, counter = multiprocessing.Event(), multiprocessing.Value("q", 0)
    workers = [multiprocessing.Process(target=burn, args=(counter, stop), daemon=True) for _ in range(args.cpu_workers)]
    for worker in workers:
        worker.start()
    totals, io_stop = dict(bytes=0), threading.Event()
    scratch = Path(args.scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    writer = threading.Thread(target=write, args=(scratch / "load_io.bin", args.io_mb_per_s, totals, io_stop), daemon=True)
    if args.io_mb_per_s > 0:
        writer.start()
    with Path(args.output).open("a", encoding="utf-8") as log:
        log.write(json.dumps(dict(event="START", wall_s=time.time(), cpu_workers=args.cpu_workers,
                                  io_mb_per_s=args.io_mb_per_s, logical_cpus=os.cpu_count())) + "\n")
        previous = (0, 0)
        while not Path(args.stop_file).exists():
            time.sleep(1.0)
            current = (counter.value, totals["bytes"])
            log.write(json.dumps(dict(wall_s=time.time(), cpu_loops=current[0] - previous[0],
                                      io_mib=(current[1] - previous[1]) / (1 << 20))) + "\n")
            log.flush()
            previous = current
        stop.set()
        io_stop.set()
        for worker in workers:
            worker.join(timeout=10)
        log.write(json.dumps(dict(event="STOP", wall_s=time.time())) + "\n")
    try:
        (scratch / "load_io.bin").unlink()
    except OSError:
        pass


if __name__ == "__main__":
    main()
