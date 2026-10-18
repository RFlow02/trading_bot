"""Isolated parallel test runner with identity verification: FULL, INTEGRATION and FAST profiles.

  python -B -s -m tools.run_suite FULL                 every collected test (the run_tests.py collection)
  python -B -s -m tools.run_suite INTEGRATION          FAST + every integration/recovery/orchestration test
  python -B -s -m tools.run_suite FAST [--base REF]    test modules that import (transitively) a changed module;
                                                       unsafe narrowing escalates to FULL; nothing selected = exit 2
  options: --jobs N (default 16 or the CPU count), --output DIR (default %TEMP%/stark_suite/<stamp>),
           --sequential (one worker, no serial split), --temp-root DIR (TMP/TEMP of the workers, e.g. a Dev Drive)

Isolation: every worker is a separate interpreter (-B -s, PYTHONHASHSEED=0) running whole modules, so module and
class fixtures keep their semantics; no two workers share a module. Modules listed as `serial` in
tools/suite_schedule.json run afterwards, alone (physical-time measurements, heavy disk contention).
Verification: every test module of the collection runs exactly once; for each module the executed test ids equal
the ids it collected, each exactly once; anything missing, duplicated or crashed is reported, never hidden.
The reference remains the sequential `python -B run_tests.py` (unchanged collection).
"""
import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

REPO = Path(__file__).resolve().parents[1]
SCHEDULE = REPO / "tools" / "suite_schedule.json"
INTEGRATION_FOLDERS = ("integration/integration_tests", "recovery/recovery_tests", "orchestration/orchestration_tests")
BATCH_SECONDS = 6.0          # pack small modules up to this measured time per worker launch
DEFAULT_MODULE_SECONDS = 2.0  # modules not yet profiled
WORKER_TIMEOUT_SECONDS = 3600


def collection():
    sys.path.insert(0, str(REPO))
    import run_tests
    return list(run_tests.test_module_names(REPO))


def load_schedule():
    if SCHEDULE.is_file():
        return json.loads(SCHEDULE.read_text(encoding="utf-8"))
    return dict(timings={}, serial=[])


# ------------------------------------------------------------------ change impact (FAST / INTEGRATION)
# FAST narrows the run only when every change is a Python module whose test dependents are statically traceable.
# Anything else escalates to the whole collection with its reason: non-Python files (data, configuration, docs),
# removed modules, the runner or the collection itself, files outside the import graph, a changed module with no
# traceable test dependent. Module names written in string literals (importlib, "-m name", runpy) are dependencies;
# a module importing by a non-literal name depends on every module. An empty selection is never a qualification.
EXIT_NO_TESTS = 2
DYNAMIC = "*"
DYNAMIC_IMPORTERS = ("import_module", "__import__", "run_module", "run_path")


def _module_name(path, root=REPO):
    parts = list(path.relative_to(root).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def import_graph(root=REPO):
    """module -> repository modules it imports or names (static, conservative); DYNAMIC marks a non-literal import."""
    files = [p for p in root.rglob("*.py") if not any(part in ("docs", ".git", "__pycache__", ".claude")
                                                      for part in p.relative_to(root).parts)]
    known = {_module_name(p, root): p for p in files}
    by_path = {p.relative_to(root).as_posix(): name for name, p in known.items()}
    graph = {}
    for name, path in known.items():
        try:
            tree = ast.parse(path.read_bytes())
        except SyntaxError:
            graph[name] = {DYNAMIC}  # unparseable: assume it can reach anything
            continue
        package = name if path.name == "__init__.py" else name.rpartition(".")[0]
        targets, dynamic = set(), False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    anchor = package.split(".")
                    anchor = anchor[:len(anchor) - node.level + 1] if node.level > 1 else anchor
                    base = ".".join([p for p in anchor if p] + ([base] if base else []))
                targets.add(base)
                targets.update(f"{base}.{alias.name}" for alias in node.names)
            elif isinstance(node, ast.Constant) and type(node.value) is str and len(node.value) < 300:
                text = node.value.strip().replace("\\", "/")
                if text in known:
                    targets.add(text)
                elif text in by_path:
                    targets.add(by_path[text])
            elif isinstance(node, ast.Call):
                function = node.func
                called = function.attr if isinstance(function, ast.Attribute) else getattr(function, "id", None)
                if called in DYNAMIC_IMPORTERS and node.args and not (
                        isinstance(node.args[0], ast.Constant) and type(node.args[0].value) is str):
                    dynamic = True
        resolved = set()
        for target in targets:
            while target and target not in known:
                target = target.rpartition(".")[0]
            if target and target != name:
                resolved.add(target)
        graph[name] = resolved | ({DYNAMIC} if dynamic else set())
    return graph


def changed_files(base, root=REPO):
    """(status, path) of every change against base, working tree included; renames are a removal plus an addition."""
    diff = subprocess.run(["git", "diff", "--name-status", "--no-renames", base, "--"], cwd=root,
                          capture_output=True, text=True, check=True).stdout.splitlines()
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=root,
                               capture_output=True, text=True, check=True).stdout.splitlines()
    changes = [(line.split("\t", 1)[0][0], line.split("\t", 1)[1]) for line in diff if line.strip()]
    return changes + [("A", path) for path in untracked if path.strip()]


def affected(test_modules, changed, graph):
    reverse = defaultdict(set)
    for module, targets in graph.items():
        for target in targets:
            reverse[target].add(module)
    seen, frontier = set(changed), list(changed)
    if changed:  # a non-literal importer may load any changed module
        frontier.extend(m for m in reverse[DYNAMIC] if m not in seen)
        seen.update(reverse[DYNAMIC])
    while frontier:
        for dependent in reverse[frontier.pop()]:
            if dependent not in seen:
                seen.add(dependent)
                frontier.append(dependent)
    return [m for m in test_modules if m in seen]


def plan(changes, test_modules, graph, root=REPO):
    """(selected test modules, selection evidence); escalates to the whole collection whenever narrowing is unsafe."""
    reasons, changed = [], set()
    for status, path in changes:
        if path == "run_tests.py" or path.startswith("tools/"):
            reasons.append("RUNNER_OR_COLLECTION_CHANGED:" + path)
        elif not path.endswith(".py"):
            reasons.append("NON_PYTHON_CHANGE:" + path)
        elif status == "D":
            reasons.append("MODULE_REMOVED:" + path)
        elif _module_name(root / path, root) not in graph:
            reasons.append("FILE_OUTSIDE_IMPORT_GRAPH:" + path)
        else:
            changed.add(_module_name(root / path, root))
    if not reasons:
        static = {m: {t for t in ts if t != DYNAMIC} for m, ts in graph.items()}
        reasons += ["NO_STATIC_TEST_DEPENDENT:" + name for name in sorted(changed)
                    if not affected(test_modules, {name}, static)]
    evidence = dict(changed_files=[f"{s} {p}" for s, p in changes], changed_modules=sorted(changed),
                    escalation_reasons=reasons)
    if reasons:
        return list(test_modules), dict(evidence, status="ESCALATED_TO_FULL")
    selected = affected(test_modules, changed, graph)
    return selected, dict(evidence, status="NARROWED" if selected else "NO_TESTS_SELECTED")


# ------------------------------------------------------------------ scheduling and execution
def batches(modules, timings, serial):
    parallel = sorted((m for m in modules if m not in serial), key=lambda m: -timings.get(m, DEFAULT_MODULE_SECONDS))
    result, small = [], []
    for module in parallel:
        seconds = timings.get(module, DEFAULT_MODULE_SECONDS)
        if seconds >= BATCH_SECONDS:
            result.append(([module], seconds))
        else:
            small.append((module, seconds))
    current, total = [], 0.0
    for module, seconds in small:  # still longest-first: packed batches stay balanced at the tail
        current.append(module)
        total += seconds
        if total >= BATCH_SECONDS:
            result.append((current, total))
            current, total = [], 0.0
    if current:
        result.append((current, total))
    result.sort(key=lambda item: -item[1])
    return [item[0] for item in result], [m for m in modules if m in serial]


def run_workers(groups, jobs, out, python, env, label):
    pending, running, index = list(groups), [], 0
    started = time.perf_counter()
    while pending or running:
        while pending and len(running) < jobs:
            modules = pending.pop(0)
            index += 1
            path = out / f"{label}-{index:03d}.ndjson"
            process = subprocess.Popen([python, "-B", "-s", "-m", "tools.suite_worker", "--modules", *modules,
                                        "--output", str(path)], cwd=REPO, env=env,
                                       stdout=open(out / f"{label}-{index:03d}.stdout", "wb"), stderr=subprocess.STDOUT)
            running.append((process, modules, path, time.perf_counter()))
        time.sleep(0.05)
        for item in list(running):
            process, modules, path, t0 = item
            if process.poll() is None and time.perf_counter() - t0 > WORKER_TIMEOUT_SECONDS:
                process.kill()
            if process.poll() is not None:
                running.remove(item)
                with open(path, "a", encoding="utf-8") as sink:
                    sink.write(json.dumps(dict(kind="WORKER_EXIT", id=None, module=None, modules=modules,
                                               exit_code=process.returncode, seconds=round(time.perf_counter() - t0, 3))) + "\n")
    return time.perf_counter() - started


def merge(out, expected_modules):
    tests, collected, problems, workers = {}, {}, [], []
    module_seconds, fixture_errors = {}, []
    for path in sorted(out.glob("*.ndjson")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            kind = row["kind"]
            if kind == "MODULE_START":
                if row["module"] in collected:
                    problems.append("MODULE_RUN_TWICE:" + row["module"])
                collected[row["module"]] = row["collected"]
            elif kind == "TEST":
                if row["id"] in tests:
                    problems.append("TEST_REPORTED_TWICE:" + row["id"])
                tests[row["id"]] = row
            elif kind == "MODULE_END":
                module_seconds[row["module"]] = row["seconds"]
            elif kind in ("IMPORT_ERROR", "FIXTURE_ERROR"):
                fixture_errors.append(row)
            elif kind in ("WORKER_END", "WORKER_EXIT"):
                workers.append(row)
    for module in expected_modules:
        if module not in collected:
            problems.append("MODULE_NOT_RUN:" + module)
            continue
        ids = collected[module]
        duplicates = [k for k, v in Counter(ids).items() if v > 1]
        if duplicates:
            problems.append(f"DUPLICATE_TEST_IDS_IN_COLLECTION:{module}:{duplicates[:3]}")
        executed = {k for k, v in tests.items() if v["module"] == module}
        if executed != set(ids):
            missing, extra = sorted(set(ids) - executed), sorted(executed - set(ids))
            problems.append(f"IDENTITY_MISMATCH:{module}:missing={missing[:3]} extra={extra[:3]}")
    if set(collected) - set(expected_modules):
        problems.append("UNEXPECTED_MODULES:" + ",".join(sorted(set(collected) - set(expected_modules))))
    for row in workers:
        if row["kind"] == "WORKER_EXIT" and row["exit_code"] != 0:
            problems.append(f"WORKER_EXIT_{row['exit_code']}:{row['modules'][:3]}")
    return tests, collected, problems, workers, module_seconds, fixture_errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("FULL", "INTEGRATION", "FAST"))
    parser.add_argument("--jobs", type=int, default=min(16, os.cpu_count() or 1))
    parser.add_argument("--base", default="HEAD", help="FAST/INTEGRATION: git ref the changes are measured against")
    parser.add_argument("--output")
    parser.add_argument("--sequential", action="store_true", help="one worker, no serial phase split (reference)")
    parser.add_argument("--temp-root", help="existing directory used as TMP/TEMP by the workers (test files only)")
    args = parser.parse_args(argv)
    started = time.perf_counter()
    out = Path(args.output) if args.output else Path(tempfile.gettempdir()) / "stark_suite" / datetime.now().strftime("%Y%m%d_%H%M%S")
    out.mkdir(parents=True, exist_ok=False)
    modules = collection()
    schedule = load_schedule()
    selection = dict(mode=args.mode, status="FULL_COLLECTION")
    if args.mode != "FULL":
        try:
            changes = changed_files(args.base)
        except subprocess.CalledProcessError as error:
            parser.error(f"cannot list changes against {args.base}: {error.stderr.strip()}")
        chosen, evidence = plan(changes, modules, import_graph())
        chosen = set(chosen)
        if args.mode == "INTEGRATION":
            chosen |= {m for m in modules if m.replace(".", "/").rpartition("/")[0] in INTEGRATION_FOLDERS}
        selection.update(evidence, base=args.base)
        modules = [m for m in modules if m in chosen]
    if not modules:  # never a green qualification: nothing was verified
        selection["status"] = "NO_TESTS_SELECTED"
        (out / "SUITE_REPORT.json").write_text(json.dumps(dict(
            schema="STARK_SUITE_RUN_V1", mode=args.mode, selection=selection, tests=0, modules=0,
            verdict="NO_TESTS_SELECTED"), indent=1), encoding="utf-8")
        print(json.dumps(dict(mode=args.mode, verdict="NO_TESTS_SELECTED", selection=selection)))
        print("NO_TESTS_SELECTED: nothing was run; this is not a qualification (exit 2)")
        return EXIT_NO_TESTS
    env = dict(os.environ, PYTHONHASHSEED="0")
    if args.temp_root:
        temp_root = Path(args.temp_root).resolve()
        if not temp_root.is_dir():
            parser.error("--temp-root must be an existing directory")
        env.update(TMP=str(temp_root), TEMP=str(temp_root), TMPDIR=str(temp_root))
        selection["temp_root"] = str(temp_root)
    serial = set() if args.sequential else set(schedule.get("serial", []))
    if args.sequential:  # one interpreter, the run_tests.py collection order
        groups, serial_modules = [modules], []
    else:
        groups, serial_modules = batches(modules, schedule.get("timings", {}), serial)
    jobs = 1 if args.sequential else max(1, args.jobs)
    parallel_wall = run_workers(groups, jobs, out, sys.executable, env, "parallel")
    serial_wall = run_workers([serial_modules], 1, out, sys.executable, env, "serial") if serial_modules else 0.0
    tests, collected, problems, workers, module_seconds, fixture_errors = merge(out, modules)
    counts = Counter(row["status"] for row in tests.values())
    failing = sorted(k for k, v in tests.items() if v["status"] in ("FAIL", "ERROR", "unexpected_success"))
    report = dict(schema="STARK_SUITE_RUN_V1", mode=args.mode, jobs=jobs, selection=selection,
                  wall_seconds=round(time.perf_counter() - started, 2), parallel_phase_seconds=round(parallel_wall, 2),
                  serial_phase_seconds=round(serial_wall, 2), modules=len(modules), tests=len(tests),
                  status_counts=dict(counts), failing=failing,
                  skipped=sorted(k for k, v in tests.items() if v["status"] == "skip"),
                  fixture_errors=fixture_errors, identity_problems=problems,
                  worker_cpu_seconds=round(sum(w.get("cpu_seconds") or 0 for w in workers if w["kind"] == "WORKER_END"), 1),
                  max_worker_peak_working_set=max((w.get("peak_working_set") or 0 for w in workers if w["kind"] == "WORKER_END"), default=None),
                  module_seconds=module_seconds, test_ids=sorted(tests))
    report["verdict"] = ("NO_TESTS_EXECUTED" if not tests else
                         "PASS" if not failing and not fixture_errors and not problems else "FAIL")
    (out / "SUITE_REPORT.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    for key in failing:
        print(f"{tests[key]['status']}: {key}\n{(tests[key]['detail'] or '')[-1500:]}\n")
    for row in fixture_errors:
        print(f"{row['kind']}: {row['id']}\n{row['detail'][-1500:]}\n")
    for problem in problems:
        print("IDENTITY:", problem)
    print(json.dumps({k: report[k] for k in ("mode", "jobs", "wall_seconds", "parallel_phase_seconds", "serial_phase_seconds",
                                             "modules", "tests", "status_counts", "verdict")}))
    print("report:", out / "SUITE_REPORT.json")
    if not tests:  # a run that executed nothing is never green
        print("NO_TESTS_EXECUTED: this is not a qualification (exit 2)")
        return EXIT_NO_TESTS
    return 0 if not failing and not fixture_errors and not problems else 1


if __name__ == "__main__":
    sys.exit(main())
