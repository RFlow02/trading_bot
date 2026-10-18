"""Offline process-isolated overhead benchmark. Synthetic feed/clock; never MEXC.

python -B -s -m research.qualify_temporal_observability --output NEW_DIR
"""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time
import types
from unittest.mock import patch

from market_data.market_files.attempt_telemetry import process_memory
from research import temporal_observability_fixture as fixture
from research.markout_tolerance_diagnostic import canonical

BASE = "ce13cd5fac57f03e99d85dbdde33863203dab874"


def baseline_observer():
    root = Path(__file__).resolve().parents[1]
    source = subprocess.check_output(["git", "show", BASE+":market_data/market_files/market_observer.py"], cwd=root)
    module = types.ModuleType("_stark_reference_observer")
    exec(compile(source, "reference_market_observer.py", "exec"), module.__dict__)
    return module, hashlib.sha256(source).hexdigest()


def worker(output, mode, interval, idle):
    output.mkdir(parents=True, exist_ok=False)
    before = process_memory()
    reference, source_digest = baseline_observer() if mode == "SOURCE_OFF" else (fixture.observer, None)
    clock = fixture.MeasuredCPUClock()
    cpu, wall = time.process_time_ns(), time.perf_counter_ns()
    with patch.object(fixture, "observer", reference):
        report = asyncio.run(fixture.run_fixture(output/"attempts" if mode == "ON" else None,
            interval=interval, attempts=round(600/interval), clock=clock, real_yield_seconds=idle))
    wall_ns, cpu_ns = time.perf_counter_ns()-wall, time.process_time_ns()-cpu
    after = process_memory()
    native = {k:v for k,v in report.items() if k != "attempt_telemetry"}
    telemetry = report.get("attempt_telemetry")
    result = dict(mode=mode, interval_seconds=interval, nominal_duration_seconds=600,
        nominal_attempts_per_symbol=round(600/interval), synthetic_idle_seconds=idle,
        actual_wall_seconds=wall_ns/1e9, actual_process_cpu_seconds=cpu_ns/1e9,
        process_cpu_core_equivalents=cpu_ns/wall_ns,
        memory_before=before, memory_after=after,
        native_results_sha256=hashlib.sha256(canonical(native)).hexdigest(), reference_source_sha256=source_digest,
        recorded_per_symbol={s:r["recorded_samples"] for s,r in report["observation_diagnostics"].items()},
        telemetry_status=telemetry["status"] if telemetry else "OFF",
        telemetry_measurements=telemetry.get("measurements") if telemetry else None,
        phase_costs=telemetry.get("phases") if telemetry else None,
        markout_costs=telemetry.get("stage_costs") if telemetry else None,
        lost_rows=telemetry.get("lost_rows") if telemetry else None)
    raw = json.dumps(report, sort_keys=True, indent=2, allow_nan=False).encode()+b"\n"
    (output/"acquisition.json").write_bytes(raw)
    result["native_json_bytes"] = len(raw)
    result["sidecar_bytes"] = sum(p.stat().st_size for p in (output/"attempts").glob("*")) if telemetry else 0
    result["acquisition_sha256"] = hashlib.sha256(raw).hexdigest()
    (output/"metrics.json").write_bytes(json.dumps(result, sort_keys=True, indent=2).encode()+b"\n")
    return result


def qualify(output, repetitions, idle):
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    # Serial fresh processes: peak working sets are not inherited from a previous case.
    for repetition in range(repetitions):
        modes = ("SOURCE_OFF", "OFF", "ON") if repetition % 2 == 0 else ("ON", "OFF", "SOURCE_OFF")
        for interval in (.5, .2):
            for mode in modes:
                case = output/f"{int(interval*1000)}ms_{mode}_{repetition}"
                command = [sys.executable, "-B", "-s", "-m", "research.qualify_temporal_observability",
                    "--output", str(case), "--worker", mode, "--interval", str(interval), "--idle-seconds", str(idle)]
                completed = subprocess.run(command, capture_output=True, text=True)
                (output/f"{case.name}.log").write_text(completed.stdout+completed.stderr, encoding="utf-8")
                if completed.returncode or completed.stderr.strip():
                    raise RuntimeError(f"offline benchmark child failed: {case.name}")
                row = json.loads((case/"metrics.json").read_bytes())
                row["repetition"] = repetition
                rows.append(row)
                print(case.name, f"CPU={row['actual_process_cpu_seconds']:.4f}s", row["telemetry_status"], flush=True)
    checks, summaries = [], []
    for interval in (.5, .2):
        current = [r for r in rows if r["interval_seconds"] == interval]
        identical = len({r["native_results_sha256"] for r in current}) == 1
        no_loss = all(r["telemetry_status"] == "COMPLETE" and r["lost_rows"] == 0 for r in current if r["mode"] == "ON")
        checks.append(dict(interval_seconds=interval, source_off_current_off_on_identical=identical, complete_telemetry=no_loss))
        for mode in ("SOURCE_OFF", "OFF", "ON"):
            cases = [r for r in current if r["mode"] == mode]
            summaries.append(dict(interval_seconds=interval, mode=mode,
                median_cpu_seconds=statistics.median(r["actual_process_cpu_seconds"] for r in cases),
                min_cpu_seconds=min(r["actual_process_cpu_seconds"] for r in cases),
                max_cpu_seconds=max(r["actual_process_cpu_seconds"] for r in cases),
                median_wall_seconds=statistics.median(r["actual_wall_seconds"] for r in cases),
                max_peak_rss_bytes=max(r["memory_after"]["peak_rss_bytes"] for r in cases) if all(r["memory_after"] for r in cases) else None,
                max_sidecar_bytes=max(r["sidecar_bytes"] for r in cases)))
    result = dict(schema="STARK_TEMPORAL_OVERHEAD_QUALIFICATION_V1", baseline_commit=BASE,
        scope="SYNTHETIC OFFLINE PROCESS-ISOLATED BENCHMARK; NOT A LIVE 200/500ms EXPERIMENT",
        clock="simulated wall/monotonic; CPU, memory, elapsed harness time and serialization/dispatch costs measured locally",
        harness_idle_seconds=idle, harness_idle_every_attempts=16, repetitions=repetitions, rows=rows, summaries=summaries, checks=checks,
        limits="artificial idle, fixture price process and local disk; no claim about venue freshness, scheduler jitter or economic information in a future live window",
        verdict="PASS" if all(c["source_off_current_off_on_identical"] and c["complete_telemetry"] for c in checks) else "FAIL")
    (output/"overhead.json").write_bytes(json.dumps(result, sort_keys=True, indent=2).encode()+b"\n")
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--repetitions",type=int,default=3)
    parser.add_argument("--idle-seconds",type=float,default=.001)
    parser.add_argument("--worker",choices=("SOURCE_OFF","OFF","ON"))
    parser.add_argument("--interval",type=float,choices=(.5,.2),default=.5)
    args=parser.parse_args(argv)
    if not 1 <= args.repetitions <= 5 or not .001 <= args.idle_seconds <= .01:
        parser.error("repetitions in [1,5] and synthetic idle in [0.001,0.01] required")
    if args.worker:
        result=worker(args.output,args.worker,args.interval,args.idle_seconds)
        print(result["telemetry_status"])
        return 0
    result=qualify(args.output,args.repetitions,args.idle_seconds)
    print(result["verdict"],args.output.resolve())
    return 0 if result["verdict"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
