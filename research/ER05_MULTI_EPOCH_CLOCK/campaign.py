"""Campaign C: predeclared, sequential, offline measurements of a frozen multi-epoch candidate.

The candidate is the committed HEAD of this checkout; tracked sources must be clean.
Cases run one at a time, in a fresh process each, with the host sampler running; every
command, exit code and result is appended to C_RUNS.ndjson (failures are kept, never
replaced). A failed physical pilot blocks its acceptance run. The 100k soak runs in a
memory-bounded worker (8 GiB job object) with the on-disk evidence reader.

Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.campaign --output <new dir> --metadata <market_metadata.json>
       [--only NAME ...]
"""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = "research.ER05_MULTI_EPOCH_CLOCK."


def integration_cases():
    """Integrated branch: Clock multi-epoch x FWD_L_SAFETY_V2 parent x D-LR-9 progressive halt verification."""
    full = dict(progressive=True, trade_id_store=True)  # the integrated configuration
    items = [dict(name="int_physical_pilot_5", module="physical_fixture_v2", duration=5, **full)]
    items += [dict(name=f"int_{scenario}_1800_r{n}", module="offline_fixture", scenario=scenario, duration=1800, **full)
              for scenario in ("flat", "churn", "fills") for n in (1, 2, 3)]
    items += [dict(name="int_flat_1800_full_replay", module="offline_fixture", scenario="flat", duration=1800,
                   trade_id_store=True)]  # paired with flat r1-r3: same run without progressive verification
    # Paired Q0-only baseline (protocol 6: p99 increment <= 10%): same plan and configuration, no renewal.
    items += [dict(name=f"int_flat_1800_q0only_r{n}", module="offline_fixture", scenario="flat", duration=1800,
                   q0_only=True, **full) for n in (1, 2, 3)]
    items += [dict(name=f"int_q{q}_{scenario}", module="offline_fixture", scenario=scenario, duration=1800,
                   limit=600 if q else 20, fault_after_renewal=bool(q), **full)
              for q in (0, 1) for scenario in ("route_fault", "feedback_fault", "completion_fault", "late")]
    items += [dict(name="int_physical_180", module="physical_fixture_v2", duration=180, requires="int_physical_pilot_5", **full),
              # Same physical run under a declared, measured background load (protocol 6).
              dict(name="int_physical_180_load", module="physical_fixture_v2", duration=180, requires="int_physical_pilot_5",
                   load=dict(cpu_workers=max(1, (__import__("os").cpu_count() or 2) // 2), io_mb_per_s=20), **full),
              dict(name="int_halt_crash_probe", module="halt_crash_probe", raw=True),
              dict(name="int_crash_probe", module="crash_probe", raw=True),
              dict(name="int_legacy28", module="research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_differential", raw=True, absolute=True),
              dict(name="int_legacy42", module="research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_legacy42", raw=True, absolute=True),
              dict(name="int_heap_flat_20000", module="offline_fixture", scenario="flat", duration=20_000, bounded=True,
                   heap_marks=(2000, 11000, 20000), **full),
              dict(name="int_halt_flat_9000", module="offline_fixture", scenario="flat", duration=9000, bounded=True, **full)]
    # Two replicas at the 100k soak; one capture exceeds the verifier's default capacity (declared raise).
    items += [dict(name=f"int_soak_flat_100k_r{n}", module="offline_fixture", scenario="flat", duration=100_000,
                   bounded=True, capture_capacity=(1 << 30, 400_000), **full) for n in (1, 2)]
    return items


def cases():
    items = [dict(name="physical_pilot_5", module="physical_fixture_v2", duration=5)]
    items += [dict(name=f"{scenario}_1800_r{n}", module="offline_fixture", scenario=scenario, duration=1800)
              for scenario in ("flat", "churn", "fills") for n in (1, 2, 3)]
    items += [dict(name="q0_" + scenario, module="offline_fixture", scenario=scenario, duration=1800, limit=20)
              for scenario in ("route_fault", "feedback_fault", "completion_fault", "late", "expiry")]
    items += [dict(name="q1_" + scenario, module="offline_fixture", scenario=scenario, duration=1800, limit=600,
                   fault_after_renewal=True)
              for scenario in ("route_fault", "feedback_fault", "completion_fault", "late")]
    items += [dict(name="physical_180", module="physical_fixture_v2", duration=180, requires="physical_pilot_5"),
              dict(name="crash_probe", module="crash_probe", raw=True),
              dict(name="legacy28", module="research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_differential", raw=True, absolute=True),
              dict(name="legacy42", module="research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_legacy42", raw=True, absolute=True),
              dict(name="heap_flat_20000", module="offline_fixture", scenario="flat", duration=20_000, bounded=True,
                   heap_marks=(2000, 11000, 20000)),
              dict(name="halt_flat_9000", module="offline_fixture", scenario="flat", duration=9000, bounded=True),
              dict(name="halt_flat_25000", module="offline_fixture", scenario="flat", duration=25_000, bounded=True),
              dict(name="halt_flat_50000", module="offline_fixture", scenario="flat", duration=50_000, bounded=True)]
    # Soak and the maximum supported halt: three sequential replicas of 100k cycles (protocol section 6).
    items += [dict(name=f"soak_flat_100k_r{n}", module="offline_fixture", scenario="flat", duration=100_000, bounded=True)
              for n in (1, 2, 3)]
    return items


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def freeze(out, suite):
    dirty = [line for line in git("status", "--porcelain", "--untracked-files=no").splitlines() if line.strip()]
    if dirty:
        raise SystemExit("tracked sources differ from HEAD: " + "; ".join(dirty))
    runtime = Path(sys.executable)
    frozen = ROOT / "research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json"
    value = dict(schema="STARK_MEC_CAMPAIGN_FREEZE_V2", wall_s=time.time(), head=git("rev-parse", "HEAD"),
                 branch=git("branch", "--show-current") or "DETACHED", master=git("rev-parse", "master"),
                 tree=git("rev-parse", "HEAD^{tree}"), e3b4_sha256=hashlib.sha256(frozen.read_bytes()).hexdigest(),
                 python=sys.version, sqlite=sqlite3.sqlite_version, os=platform.platform(), runtime=str(runtime),
                 runtime_sha256=hashlib.sha256(runtime.read_bytes()).hexdigest(), suite=suite, cases=integration_cases() if suite == "integration" else cases(),
                 note="Offline only: synthetic feed and Clock domains, no public capture, no live or private calls.")
    (out / "C_FREEZE.json").write_text(json.dumps(value, indent=1), encoding="utf-8")
    return value


def command(case, out, metadata):
    target = out / case["name"]
    module = case["module"] if case.get("absolute") else PACKAGE + case["module"]
    if case.get("raw"):
        return [sys.executable, "-B", "-s", "-m", module, "--output", str(target)]
    arguments = ["--output", str(target), "--metadata", metadata, "--duration", str(case["duration"])]
    if case.get("scenario"):
        arguments += ["--scenario", case["scenario"]]
    if case.get("progressive"):
        arguments += ["--progressive"]
    if case.get("limit"):
        arguments += ["--limit", str(case["limit"])]
    if case.get("fault_after_renewal"):
        arguments += ["--fault-after-renewal"]
    if case.get("q0_only"):
        arguments += ["--q0-only"]
    if case.get("heap_marks"):
        arguments += ["--heap-marks", *map(str, case["heap_marks"])]
    if case.get("trade_id_store"):
        arguments += ["--trade-id-store"]
    if case.get("bounded"):
        capacity = ["--capture-capacity", *map(str, case["capture_capacity"])] if case.get("capture_capacity") else []
        return [sys.executable, "-B", "-s", "-m", PACKAGE + "bounded_worker", *capacity, module, *arguments]
    return [sys.executable, "-B", "-s", "-m", module, *arguments]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--suite", choices=("mec", "integration"), default="mec")
    args = parser.parse_args()
    out = Path(args.output).resolve()
    if out.is_relative_to(ROOT):
        raise SystemExit("evidence must live outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    frozen = freeze(out, args.suite)
    stop = out / "C_HOST_STOP"
    sampler = subprocess.Popen([sys.executable, "-B", "-s", "-m", "research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_host",
                                "--output", str(out / "C_HOST.ndjson"), "--stop-file", str(stop)], cwd=ROOT,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    failed = set()
    try:
        with (out / "C_RUNS.ndjson").open("a", encoding="utf-8") as ledger:
            for case in frozen["cases"]:
                if args.only and case["name"] not in args.only:
                    continue
                if case.get("requires") in failed:
                    ledger.write(json.dumps(dict(case=case, status="NOT_RUN_REQUIRED_PILOT_FAILED")) + "\n")
                    ledger.flush()
                    continue
                if git("rev-parse", "HEAD") != frozen["head"]:
                    raise SystemExit("candidate changed during the campaign")
                arguments = command(case, out, args.metadata)
                row = dict(case=case, command=arguments, head=frozen["head"], started=time.time())
                print("START " + case["name"], flush=True)
                load = None
                if case.get("load"):
                    load_stop = out / (case["name"] + "_LOAD_STOP")
                    load = subprocess.Popen([sys.executable, "-B", "-s", "-m", PACKAGE + "load_generator",
                        "--output", str(out / (case["name"] + "_LOAD.ndjson")), "--stop-file", str(load_stop),
                        "--cpu-workers", str(case["load"]["cpu_workers"]), "--io-mb-per-s", str(case["load"]["io_mb_per_s"]),
                        "--scratch", str(out / (case["name"] + "_load_scratch"))], cwd=ROOT,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    time.sleep(5)  # the load is established before the measured run starts
                try:
                    with (out / (case["name"] + ".log")).open("w", encoding="utf-8") as stream:
                        result = subprocess.run(arguments, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                                env=dict(__import__("os").environ, PYTHONHASHSEED="0"))
                finally:
                    if load is not None:
                        load_stop.write_text("stop", encoding="utf-8")
                        load.wait(timeout=120)
                row.update(exit=result.returncode, finished=time.time())
                path = out / (case["name"] + "_RESULT.json")
                if path.exists():
                    data = json.loads(path.read_text(encoding="utf-8"))
                    row.update(summary=data.get("summary"), renewals=len(data.get("renewals", [])),
                               loop_ms=data.get("loop_ms"), native_finish_ms=data.get("native_finish_ms"),
                               violation_counts={k: len(v) for k, v in data.get("violations", {}).items()})
                if result.returncode:
                    failed.add(case["name"])
                ledger.write(json.dumps(row) + "\n")
                ledger.flush()
                print(f"END {case['name']} {result.returncode}", flush=True)
    finally:
        stop.write_text("complete", encoding="utf-8")
        sampler.wait(timeout=120)


if __name__ == "__main__":
    main()
