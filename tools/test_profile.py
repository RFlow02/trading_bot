"""Sequential reference run with per-test timing (the same collection as run_tests.load_tests).

python -B -s -m tools.test_profile --output PROFILE.json
Records, for every test id: status, wall seconds (including its setUp/tearDown), and the module; module
wall includes class/module fixtures (first start to last stop). Process CPU and peak working set at the end.
The suite itself is unchanged: this only observes it.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import time
import unittest

REPO = Path(__file__).resolve().parents[1]


def peak_working_set_bytes():
    if os.name != "nt":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong), ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t)]
    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    # Private DLL instances: tested code may set argtypes on the shared ctypes.windll function objects.
    kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    if not psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None
    return counters.PeakWorkingSetSize


def test_id(test):
    return test.id() if not isinstance(test, unittest.FunctionTestCase) else f"function:{test._testFunc.__module__}.{test._testFunc.__name__}"


def module_of(test):
    if isinstance(test, unittest.FunctionTestCase):
        return test._testFunc.__module__
    return type(test).__module__


class TimingResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.rows, self._started = {}, {}

    def startTest(self, test):
        self._started[test_id(test)] = time.perf_counter()
        super().startTest(test)

    def _finish(self, test, status):
        key = test_id(test)
        row = self.rows.setdefault(key, dict(module=module_of(test), status=status, seconds=0.0))
        # Subtests may report several outcomes for one test: the worst one wins (a later skip never hides a FAIL).
        rank = dict(ok=0, skip=0, expected_failure=0, unexpected_success=1, FAIL=2, ERROR=3)
        if rank[status] >= rank[row["status"]]:
            row["status"] = status
        row["end"] = time.perf_counter()

    def addSuccess(self, test):
        super().addSuccess(test)
        self._finish(test, "ok")

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._finish(test, "FAIL")

    def addError(self, test, err):
        super().addError(test, err)
        if isinstance(test, unittest.TestCase) or isinstance(test, unittest.FunctionTestCase):
            self._finish(test, "ERROR")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self._finish(test, "FAIL" if issubclass(err[0], test.failureException) else "ERROR")

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._finish(test, "skip")

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._finish(test, "expected_failure")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._finish(test, "unexpected_success")

    def stopTest(self, test):
        super().stopTest(test)
        key = test_id(test)
        if key in self._started and key in self.rows:
            self.rows[key]["seconds"] = time.perf_counter() - self._started.pop(key)
            self.rows[key]["start"] = self.rows[key]["end"] - self.rows[key]["seconds"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    sys.argv = ["run_tests.py"]  # tests that parse sys.argv see what `python -B run_tests.py` gives them
    sys.path.insert(0, str(REPO))
    os.chdir(REPO)
    import run_tests
    started, cpu0 = time.perf_counter(), time.process_time()
    suite = run_tests.load_tests(unittest.defaultTestLoader, None, None)
    collected = time.perf_counter() - started
    runner = unittest.TextTestRunner(verbosity=1, resultclass=TimingResult, stream=sys.stderr)
    result = runner.run(suite)
    wall, cpu = time.perf_counter() - started, time.process_time() - cpu0
    modules = {}
    for key, row in result.rows.items():
        m = modules.setdefault(row["module"], dict(tests=0, test_seconds=0.0, first=row.get("start", 0), last=row.get("end", 0)))
        m["tests"] += 1
        m["test_seconds"] += row["seconds"]
        m["first"] = min(m["first"], row.get("start", m["first"]))
        m["last"] = max(m["last"], row.get("end", m["last"]))
    for m in modules.values():
        m["wall_seconds"] = m.pop("last") - m.pop("first")
    Path(args.output).write_text(json.dumps(dict(
        wall_seconds=wall, collection_seconds=collected, process_cpu_seconds=cpu, peak_working_set=peak_working_set_bytes(),
        tests_run=result.testsRun, failures=[test_id(t) for t, _ in result.failures],
        errors=[test_id(t) if isinstance(t, unittest.TestCase) else str(t) for t, _ in result.errors],
        skipped=[test_id(t) for t, _ in result.skipped],
        modules=dict(sorted(modules.items(), key=lambda kv: -kv[1]["wall_seconds"])),
        tests={k: dict(module=v["module"], status=v["status"], seconds=round(v["seconds"], 4)) for k, v in result.rows.items()},
    ), indent=1), encoding="utf-8")
    print(json.dumps(dict(wall_seconds=round(wall, 1), tests_run=result.testsRun, failures=len(result.failures),
                          errors=len(result.errors), skipped=len(result.skipped))))


if __name__ == "__main__":
    main()
