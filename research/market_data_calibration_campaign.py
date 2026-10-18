"""Sequential public Market Data Research windows under a frozen plan (one observer at a time, never repeated).

python -B -s -m research.market_data_calibration_campaign --plan PLAN.json --evidence-root DIR --block NAME

Each window runs the existing Targeted Research runner with attempt telemetry, then the existing temporal readout
with the acquisition's own SHA-256. Nothing is overwritten (a new directory per window, an append-only ledger).
The plan's global window budget counts every started window, failed ones included. The checkout must be clean and
its HEAD must stay the same for the whole campaign. A window is QUALIFIED only when the runner, the native session,
the telemetry and the readout are all complete; anything else is kept as diagnostic evidence with its class.
The block stops at the first infrastructure/integrity failure, an admission failure, a declared resource excess or
the plan's limit of consecutive bootstrap failures. Only public market data is requested; no orders, no keys.
"""
import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

REPO = Path(__file__).resolve().parents[1]
SCHEMA = "STARK_MARKET_DATA_CALIBRATION_LEDGER_V1"
INFRA_STOP = ("RUNNER_NO_REPORT", "TELEMETRY_UNAVAILABLE", "READOUT_UNAVAILABLE", "ADMISSION_FAILED",
              "RESOURCE_BUDGET_EXCEEDED")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def git(*args):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()


def child_resources(process):
    """CPU seconds and peak working set of an exited child (Windows process handle), else None."""
    if os.name != "nt":
        return dict(cpu_seconds=None, peak_working_set=None)

    class FileTime(ctypes.Structure):
        _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]
    kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    handle = ctypes.c_void_p(int(process._handle))
    times = [FileTime() for _ in range(4)]
    kernel32.GetProcessTimes.argtypes = [ctypes.c_void_p] + [ctypes.POINTER(FileTime)] * 4
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    cpu = None
    if kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
        cpu = sum(((t.high << 32) | t.low) for t in times[2:]) / 1e7  # kernel + user, 100 ns units
    peak = counters.PeakWorkingSetSize if psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb) else None
    return dict(cpu_seconds=cpu, peak_working_set=peak)


def launch(command, cwd, stdout_path, stderr_path, env):
    """Run one child to completion; return exit code, wall seconds and its own resource counters."""
    started = time.monotonic()
    with open(stdout_path, "wb") as out, open(stderr_path, "wb") as err:
        process = subprocess.Popen(command, cwd=cwd, stdout=out, stderr=err, env=env)
        process.wait()
        resources = child_resources(process)
    return dict(exit_code=process.returncode, wall_seconds=time.monotonic() - started, **resources)


def window_command(plan, config, output):
    treatment = plan["treatments"][config]
    return [sys.executable, "-B", "-s", "-m", "research.run_pair_selection",
            "--target-symbols", *plan["symbols"],
            "--duration-seconds", repr(float(plan["duration_seconds"])),
            "--sample-interval-seconds", repr(float(treatment["sample_interval_seconds"])),
            "--attempt-telemetry", "--experimental-warmup-seconds", repr(float(plan["warmup_seconds"])),
            "--selector-config", plan["selector_config"]["path"], "--output", str(output)]


def classify(run, report, readout_code, plan):
    """(class, qualified, reasons) from what the files prove; a writer COMPLETE alone never qualifies."""
    if report is None:
        return "RUNNER_NO_REPORT", False, [f"runner exit {run['exit_code']} without a JSON report"]
    status = report["metadata"]["status"]
    telemetry = report.get("attempt_telemetry", {}).get("status")
    admission = [row["status"] for row in report.get("targeted_research", {}).get("admission", [])]
    reasons = [f"runner_exit={run['exit_code']}", f"native={status}", f"telemetry={telemetry}",
               f"readout_exit={readout_code}"]
    limits = plan["resource_budget_per_window"]
    if (run.get("peak_working_set") or 0) > limits["peak_working_set_bytes"]:
        return "RESOURCE_BUDGET_EXCEEDED", False, reasons + ["peak working set above the declared budget"]
    if run.get("cpu_seconds") is not None and run["cpu_seconds"] > limits["process_cpu_fraction_of_wall"] * run["wall_seconds"]:
        return "RESOURCE_BUDGET_EXCEEDED", False, reasons + ["process CPU above the declared fraction of wall time"]
    if any(a != "PASS" for a in admission) or status == "NO_CANDIDATES":
        return "ADMISSION_FAILED", False, reasons
    diagnostics = report.get("observation_diagnostics", {})
    if status != "COMPLETE":
        if any(row.get("warmup_status") == "FAILED" for row in diagnostics.values()):
            return "BOOTSTRAP_OR_WARMUP_FAILED", False, reasons + [
                f"{s}: {row.get('warmup_failure_reason')} consumable={row.get('book_consumable')}"
                for s, row in diagnostics.items() if row.get("warmup_status") == "FAILED"]
        return "NATIVE_INCOMPLETE", False, reasons
    if telemetry != "COMPLETE" or run["exit_code"] != 0:
        return "TELEMETRY_UNAVAILABLE", False, reasons
    if readout_code != 0:
        return "READOUT_UNAVAILABLE", False, reasons
    return "QUALIFIED", True, reasons


def ledger_rows(root):
    path = Path(root) / "ledger.ndjson"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def run_window(plan, plan_sha, root, label, config, *, launcher=launch, head=None):
    """Acquire, hash, read out and classify one window; returns its ledger row (also appended)."""
    root = Path(root)
    rows = ledger_rows(root)
    if len(rows) >= plan["max_windows"]:
        raise RuntimeError("campaign window budget exhausted")
    if any(r["label"] == label for r in rows):
        raise RuntimeError(f"window {label} already exists: windows are never repeated")
    directory = root / "windows" / f"{len(rows) + 1:02d}_{label}"
    directory.mkdir(parents=True, exist_ok=False)
    session = directory / "session.json"
    command = window_command(plan, config, session)
    env = dict(os.environ, PYTHONHASHSEED="0")
    started_utc = datetime.now(timezone.utc).isoformat()
    run = launcher(command, REPO, directory / "runner.stdout.log", directory / "runner.stderr.log", env)
    report, acquisition_sha, readout_code = None, None, None
    if session.exists():
        acquisition_sha = sha256_file(session)
        (directory / "session.json.sha256").write_text(acquisition_sha, encoding="ascii")
        try:
            from orchestration.contracts import strict_loads
            report = strict_loads(session.read_bytes())
        except ValueError:
            report = None
        if report is not None and "attempt_telemetry" in report:
            readout = launcher([sys.executable, "-B", "-s", "-m", "research.temporal_sampling_diagnostic",
                                "--input", str(session), "--expected-input-sha256", acquisition_sha,
                                "--output", str(directory / "readout")],
                               REPO, directory / "readout.stdout.log", directory / "readout.stderr.log", env)
            readout_code = readout["exit_code"]
    kind, qualified, reasons = classify(run, report, readout_code, plan)
    files = {p.relative_to(directory).as_posix(): dict(sha256=sha256_file(p), bytes=p.stat().st_size)
             for p in sorted(directory.rglob("*")) if p.is_file()}
    if sum(f["bytes"] for f in files.values()) > plan["resource_budget_per_window"]["evidence_bytes"]:
        kind, qualified = "RESOURCE_BUDGET_EXCEEDED", False
        reasons = reasons + ["window evidence above the declared byte budget"]
    row = dict(schema=SCHEMA, index=len(rows) + 1, label=label, config=config,
               treatment=plan["treatments"][config], plan_sha256=plan_sha, git_head=head,
               python=platform.python_version(), host=platform.platform(), started_utc=started_utc,
               ended_utc=datetime.now(timezone.utc).isoformat(), command=command, runner=run,
               acquisition_sha256=acquisition_sha, readout_exit=readout_code, window_class=kind,
               qualified=qualified, reasons=reasons, evidence_bytes=sum(f["bytes"] for f in files.values()),
               files=files)
    (directory / "WINDOW_MANIFEST.json").write_text(json.dumps(row, indent=1) + "\n", encoding="utf-8")
    with open(root / "ledger.ndjson", "a", encoding="utf-8") as ledger:
        ledger.write(json.dumps(row) + "\n")
    return row


def stop_reason(rows, plan):
    """Why the campaign must stop now (None to continue)."""
    if rows and rows[-1]["window_class"] in INFRA_STOP:
        return "STOP_" + rows[-1]["window_class"]
    streak = 0
    for row in reversed(rows):
        if row["window_class"] != "BOOTSTRAP_OR_WARMUP_FAILED":
            break
        streak += 1
    if streak >= plan["stop_after_consecutive_bootstrap_failures"]:
        return "STOP_SYSTEMATIC_BOOTSTRAP_FAILURE"
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--evidence-root", type=Path, required=True)
    parser.add_argument("--block", required=True)
    args = parser.parse_args(argv)
    raw = args.plan.read_bytes()
    plan, plan_sha = json.loads(raw), hashlib.sha256(raw).hexdigest()
    if git("status", "--porcelain", "--untracked-files=no"):
        parser.error("the checkout must be clean: the campaign configuration is frozen")
    head = git("rev-parse", "HEAD")
    rows = ledger_rows(args.evidence_root)
    if rows and (rows[0]["git_head"] != head or rows[0]["plan_sha256"] != plan_sha):
        parser.error("HEAD or plan differs from the frozen campaign")
    selector = REPO / plan["selector_config"]["path"]
    if sha256_file(selector) != plan["selector_config"]["sha256"]:
        parser.error("selector configuration differs from the frozen plan")
    reason = stop_reason(rows, plan)
    if reason:
        print(reason)
        return 3
    for label, config in plan["blocks"][args.block]:
        if len(ledger_rows(args.evidence_root)) >= plan["max_windows"]:
            print("BUDGET_EXHAUSTED")
            return 3
        row = run_window(plan, plan_sha, args.evidence_root, label, config, head=head)
        print(f"{row['index']:02d} {label} {row['window_class']} wall={row['runner']['wall_seconds']:.1f}s", flush=True)
        reason = stop_reason(ledger_rows(args.evidence_root), plan)
        if reason:
            print(reason)
            return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
