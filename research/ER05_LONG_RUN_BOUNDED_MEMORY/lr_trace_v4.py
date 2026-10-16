"""tracemalloc growth attribution for the v4 workload (lr_bench), between cycle marks.

Separate process; timings are not comparable with the soak. Snapshots are taken right
after a checkpoint COMMIT (gc.collect() first) and diffed by allocation line.
"""
import argparse
import gc
import json
from pathlib import Path
import tracemalloc

from recovery.recovery_files import fresh_session
from recovery.recovery_files.execution_evidence import DIAGNOSTICS_SCHEMA_V3
from research.ER05_LONG_RUN_BOUNDED_MEMORY import lr_bench


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--cycles", type=int, required=True)
    parser.add_argument("--marks", type=int, nargs="+", required=True)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    original, calls, snapshots, growth = fresh_session.record_state_checkpoint, [0], {}, {}

    def traced(*a, **k):
        result = original(*a, **k)
        calls[0] += 1
        if calls[0] in args.marks:
            gc.collect()
            snapshots[calls[0]] = tracemalloc.take_snapshot().filter_traces(
                (tracemalloc.Filter(False, tracemalloc.__file__),))
            ordered = sorted(snapshots)
            if len(ordered) > 1:
                stats = snapshots[ordered[-1]].compare_to(snapshots[ordered[-2]], "lineno")[:30]
                growth[f"{ordered[-2]}->{ordered[-1]}"] = [dict(where=str(s.traceback), size_diff_kib=s.size_diff / 1024,
                    count_diff=s.count_diff, size_kib=s.size / 1024) for s in stats]
                del snapshots[ordered[-2]]
        return result
    fresh_session.record_state_checkpoint = traced
    tracemalloc.start(1)
    try:
        with lr_bench.offline_only():
            lr_bench.run(out / "bench", "combined", args.cycles, 4, DIAGNOSTICS_SCHEMA_V3, 1000, 0, [])
    finally:
        tracemalloc.stop()
        fresh_session.record_state_checkpoint = original
    (out / "LR_TRACE_V4.json").write_text(json.dumps(dict(schema="STARK_LONG_RUN_TRACE_V4_V1", cycles=args.cycles,
        marks=sorted(args.marks), growth=growth), indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
