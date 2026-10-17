"""One isolated test process: run the given modules (the run_tests collection) and stream one JSON line per test.

python -B -s -m tools.suite_worker --modules M1 M2 ... --output RESULTS.ndjson
Each line is written and flushed as soon as its test ends, so a crash keeps every finished result.
The last line is a WORKER_END record with the process CPU time and peak working set.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback
import unittest

REPO = Path(__file__).resolve().parents[1]


def test_id(test):
    """Module-qualified identity; FunctionTestCase.id() alone is only the bare function name."""
    if isinstance(test, unittest.FunctionTestCase):
        return f"{test._testFunc.__module__}.{test._testFunc.__name__}"
    return test.id()


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


class StreamingResult(unittest.TestResult):
    def __init__(self, sink, module):
        super().__init__()
        self.sink, self.module, self._started, self._status = sink, module, {}, {}

    def _emit(self, test, status, detail=None):
        key = test_id(test) if isinstance(test, unittest.TestCase) else f"{self.module}:{test}"
        # A test may report subtest failures and then success: the worst status wins.
        rank = dict(ok=0, skip=0, expected_failure=0, unexpected_success=1, FAIL=2, ERROR=3)
        previous = self._status.get(key)
        if previous is not None and rank[previous[0]] >= rank[status]:
            return
        self._status[key] = (status, detail)

    def startTest(self, test):
        super().startTest(test)
        self._started[test_id(test)] = time.perf_counter()

    def stopTest(self, test):
        super().stopTest(test)
        key = test_id(test)
        status, detail = self._status.pop(key, ("ok", None))
        seconds = time.perf_counter() - self._started.pop(key, time.perf_counter())
        self.sink.write(json.dumps(dict(kind="TEST", id=key, module=self.module, status=status,
                                        seconds=round(seconds, 4), detail=detail)) + "\n")
        self.sink.flush()

    def addError(self, test, err):
        super().addError(test, err)
        if isinstance(test, unittest.TestCase):
            self._emit(test, "ERROR", self._exc_info_to_string(err, test))
        else:  # setUpModule / setUpClass failures are not tests: reported explicitly, never lost
            self.sink.write(json.dumps(dict(kind="FIXTURE_ERROR", id=str(test), module=self.module,
                                            detail="".join(traceback.format_exception(*err)))) + "\n")
            self.sink.flush()

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._emit(test, "FAIL", self._exc_info_to_string(err, test))

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            failure = issubclass(err[0], test.failureException)
            self._emit(test, "FAIL" if failure else "ERROR", f"{subtest}\n" + self._exc_info_to_string(err, test))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self._emit(test, "skip", reason)

    def addExpectedFailure(self, test, err):
        super().addExpectedFailure(test, err)
        self._emit(test, "expected_failure")

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self._emit(test, "unexpected_success")

    def addSuccess(self, test):
        super().addSuccess(test)
        self._emit(test, "ok")


def peak_working_set():
    from tools.test_profile import peak_working_set_bytes
    return peak_working_set_bytes()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--modules", nargs="+", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    sys.argv = ["run_tests.py"]  # tests that parse sys.argv see what `python -B run_tests.py` gives them
    os.chdir(REPO)
    sys.path.insert(0, str(REPO))
    import run_tests
    loader = unittest.TestLoader()
    cpu0 = time.process_time()
    with open(args.output, "a", encoding="utf-8") as sink:
        for module in args.modules:
            started = time.perf_counter()
            try:
                suite = run_tests.module_suite(loader, module)
            except BaseException:
                sink.write(json.dumps(dict(kind="IMPORT_ERROR", id=module, module=module,
                                           detail=traceback.format_exc())) + "\n")
                sink.flush()
                continue
            collected = [test_id(t) for t in flatten(suite)]
            sink.write(json.dumps(dict(kind="MODULE_START", id=module, module=module, collected=collected)) + "\n")
            sink.flush()
            result = StreamingResult(sink, module)
            suite.run(result)
            sink.write(json.dumps(dict(kind="MODULE_END", id=module, module=module,
                                       seconds=round(time.perf_counter() - started, 4))) + "\n")
            sink.flush()
        sink.write(json.dumps(dict(kind="WORKER_END", id=None, module=None, cpu_seconds=round(time.process_time() - cpu0, 3),
                                   peak_working_set=peak_working_set())) + "\n")
        sink.flush()


if __name__ == "__main__":
    main()
