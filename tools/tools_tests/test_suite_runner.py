"""The parallel runner must detect every identity problem it claims to detect (offline, synthetic streams)."""
import io
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import compare_runs, run_suite
from tools.suite_worker import StreamingResult, flatten, test_id


def write(directory, name, rows):
    (directory / name).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def module_rows(module, ids, statuses=None):
    statuses = statuses or {}
    return ([dict(kind="MODULE_START", id=module, module=module, collected=list(ids))]
            + [dict(kind="TEST", id=i, module=module, status=statuses.get(i, "ok"), seconds=0.0, detail=None)
               for i in ids]
            + [dict(kind="MODULE_END", id=module, module=module, seconds=0.1)])


def worker_end(modules, exit_code=0):
    return [dict(kind="WORKER_END", id=None, module=None, cpu_seconds=0.1, peak_working_set=1),
            dict(kind="WORKER_EXIT", id=None, module=None, modules=modules, exit_code=exit_code, seconds=0.2)]


class MergeTests(unittest.TestCase):
    def merge(self, files, expected):
        with TemporaryDirectory() as tmp:
            for name, rows in files.items():
                write(Path(tmp), name, rows)
            return run_suite.merge(Path(tmp), expected)

    def test_clean_streams_have_no_problems(self):
        tests, collected, problems, *_ = self.merge(
            {"a.ndjson": module_rows("m1", ["m1.T.a", "m1.T.b"]) + worker_end(["m1"]),
             "b.ndjson": module_rows("m2", ["m2.f"]) + worker_end(["m2"])}, ["m1", "m2"])
        self.assertEqual(problems, [])
        self.assertEqual(sorted(tests), ["m1.T.a", "m1.T.b", "m2.f"])

    def test_every_identity_problem_is_reported(self):
        cases = {
            "MODULE_NOT_RUN:m2": ({"a.ndjson": module_rows("m1", ["m1.a"]) + worker_end(["m1"])}, ["m1", "m2"]),
            "MODULE_RUN_TWICE:m1": ({"a.ndjson": module_rows("m1", ["m1.a"]) + worker_end(["m1"]),
                                     "b.ndjson": module_rows("m1", []) + worker_end(["m1"])}, ["m1"]),
            "TEST_REPORTED_TWICE:m1.a": ({"a.ndjson": module_rows("m1", ["m1.a"]) + module_rows("m2", ["m1.a"])},
                                         ["m1", "m2"]),
            "IDENTITY_MISMATCH:m1": ({"a.ndjson": module_rows("m1", ["m1.a"])[:1] + module_rows("m1", ["m1.b"])[1:]},
                                     ["m1"]),
            "DUPLICATE_TEST_IDS_IN_COLLECTION:m1": ({"a.ndjson": [dict(kind="MODULE_START", id="m1", module="m1",
                                                                       collected=["m1.a", "m1.a"])]
                                                     + module_rows("m1", ["m1.a"])[1:]}, ["m1"]),
            "UNEXPECTED_MODULES:m9": ({"a.ndjson": module_rows("m1", ["m1.a"]) + module_rows("m9", ["m9.a"])},
                                      ["m1"]),
            "WORKER_EXIT_3": ({"a.ndjson": module_rows("m1", ["m1.a"]) + worker_end(["m1"], exit_code=3)}, ["m1"]),
        }
        for expected, (files, modules) in cases.items():
            with self.subTest(expected):
                problems = self.merge(files, modules)[2]
                self.assertTrue(any(p.startswith(expected) for p in problems), problems)

    def test_crash_mid_module_is_an_identity_problem_not_a_pass(self):
        rows = module_rows("m1", ["m1.a", "m1.b"])[:2]  # started, one test, then the process died
        problems = self.merge({"a.ndjson": rows + worker_end(["m1"], exit_code=1)[1:]}, ["m1"])[2]
        self.assertTrue(any(p.startswith("IDENTITY_MISMATCH:m1") for p in problems))
        self.assertTrue(any(p.startswith("WORKER_EXIT_1") for p in problems))


class SchedulingTests(unittest.TestCase):
    def test_batches_cover_every_module_exactly_once_and_keep_serial_apart(self):
        modules = [f"m{i}" for i in range(30)]
        timings = {m: float(i % 9) for i, m in enumerate(modules)}
        groups, serial = run_suite.batches(modules, timings, {"m3", "m7"})
        flat = [m for g in groups for m in g]
        self.assertEqual(sorted(flat + serial), sorted(modules))
        self.assertEqual(len(flat + serial), len(set(flat + serial)))
        self.assertEqual(serial, ["m3", "m7"])
        sizes = [sum(timings[m] for m in g) for g in groups]
        self.assertEqual(sizes, sorted(sizes, reverse=True))  # longest batches start first

    def test_change_impact_is_the_reverse_transitive_closure(self):
        graph = {"pkg.core": set(), "pkg.mid": {"pkg.core"}, "pkg.tests.test_mid": {"pkg.mid"},
                 "pkg.tests.test_other": set(), "pkg.top": {"pkg.mid"}, "pkg.tests.test_top": {"pkg.top"}}
        tests = ["pkg.tests.test_mid", "pkg.tests.test_other", "pkg.tests.test_top"]
        self.assertEqual(run_suite.affected(tests, {"pkg.core"}, graph), ["pkg.tests.test_mid", "pkg.tests.test_top"])
        self.assertEqual(run_suite.affected(tests, {"pkg.tests.test_other"}, graph), ["pkg.tests.test_other"])
        self.assertEqual(run_suite.affected(tests, set(), graph), [])

    def test_real_import_graph_reaches_the_tests_of_a_core_module(self):
        graph = run_suite.import_graph()
        tests = list(run_suite.collection())
        hit = run_suite.affected(tests, {"pair_selection.selector_files.discovery_policy"}, graph)
        self.assertIn("research.research_tests.test_balanced_discovery_v1", hit)
        self.assertIn("quote_engine.quote_tests.test_inventory", tests)
        self.assertNotIn("quote_engine.quote_tests.test_inventory", hit)


def synthetic_repo(root):
    """pkg.core <- pkg.mid <- tests.test_mid; pkg.loader imports by a non-literal name; tests.test_cli names pkg.cli."""
    files = {
        "pkg/__init__.py": "",
        "pkg/core.py": "VALUE = 1\n",
        "pkg/mid.py": "from pkg.core import VALUE\n",
        "pkg/loader.py": "import importlib\ndef load(name):\n    return importlib.import_module(name)\n",
        "pkg/cli.py": "print('cli')\n",
        "pkg/orphan.py": "X = 1\n",
        "tests/__init__.py": "",
        "tests/test_mid.py": "import pkg.mid\n",
        "tests/test_loader.py": "from pkg import loader\n",
        "tests/test_cli.py": "import subprocess\nARGS = ['-m', 'pkg.cli']\n",
        "tests/test_other.py": "X = 2\n",
        "config/settings.json": "{}\n",
    }
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    tests = ["tests.test_cli", "tests.test_loader", "tests.test_mid", "tests.test_other"]
    return tests


def git(root, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=root, check=True,
                   capture_output=True)


class FastSelectionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.tests = synthetic_repo(self.root)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")

    def tearDown(self):
        self.temporary.cleanup()

    def plan(self):
        changes = run_suite.changed_files("HEAD", self.root)
        return run_suite.plan(changes, self.tests, run_suite.import_graph(self.root), self.root)

    def test_clean_tree_selects_nothing_and_says_so(self):
        selected, evidence = self.plan()
        self.assertEqual((selected, evidence["status"]), ([], "NO_TESTS_SELECTED"))

    def test_static_named_and_dynamic_dependents_are_selected(self):
        (self.root / "pkg/core.py").write_text("VALUE = 2\n", encoding="utf-8")
        selected, evidence = self.plan()
        self.assertEqual(evidence["status"], "NARROWED")
        # test_mid imports it statically; test_loader reaches a non-literal importer; test_other is unrelated
        self.assertEqual(selected, ["tests.test_loader", "tests.test_mid"])
        (self.root / "pkg/core.py").write_text("VALUE = 1\n", encoding="utf-8")
        (self.root / "pkg/cli.py").write_text("print('changed')\n", encoding="utf-8")
        self.assertIn("tests.test_cli", self.plan()[0])  # named in a string literal ('-m', 'pkg.cli')

    def test_every_unsafe_change_escalates_to_the_whole_collection(self):
        cases = {
            "NON_PYTHON_CHANGE:config/settings.json": lambda: (self.root / "config/settings.json").write_text(
                '{"a": 1}\n', encoding="utf-8"),
            "MODULE_REMOVED:pkg/mid.py": lambda: (self.root / "pkg/mid.py").unlink(),
            "MODULE_REMOVED:pkg/core.py": lambda: git(self.root, "mv", "pkg/core.py", "pkg/core2.py"),
            "NO_STATIC_TEST_DEPENDENT:pkg.orphan": lambda: (self.root / "pkg/orphan.py").write_text(
                "X = 3\n", encoding="utf-8"),
            "NON_PYTHON_CHANGE:notes.txt": lambda: (self.root / "notes.txt").write_text("new", encoding="utf-8"),
            "RUNNER_OR_COLLECTION_CHANGED:run_tests.py": lambda: (self.root / "run_tests.py").write_text(
                "", encoding="utf-8"),
        }
        for reason, change in cases.items():
            with self.subTest(reason):
                git(self.root, "reset", "-q", "--hard", "HEAD")
                git(self.root, "clean", "-qfd")
                change()
                selected, evidence = self.plan()
                self.assertEqual(evidence["status"], "ESCALATED_TO_FULL")
                self.assertIn(reason, evidence["escalation_reasons"])
                self.assertEqual(selected, self.tests)

    def test_main_never_reports_an_empty_selection_as_green(self):
        with TemporaryDirectory() as out, patch.object(run_suite, "changed_files", return_value=[]), \
                patch.object(run_suite, "run_workers", side_effect=AssertionError("nothing may run")):
            code = run_suite.main(["FAST", "--output", str(Path(out) / "run")])
            report = json.loads((Path(out) / "run" / "SUITE_REPORT.json").read_text(encoding="utf-8"))
        self.assertEqual(code, run_suite.EXIT_NO_TESTS)
        self.assertNotEqual(code, 0)
        self.assertEqual((report["verdict"], report["selection"]["status"]), ("NO_TESTS_SELECTED",) * 2)

    def test_a_run_that_executes_nothing_is_not_green(self):
        with TemporaryDirectory() as out, patch.object(run_suite, "collection", return_value=["m1"]), \
                patch.object(run_suite, "run_workers", return_value=0.0):
            code = run_suite.main(["FULL", "--output", str(Path(out) / "run")])
            report = json.loads((Path(out) / "run" / "SUITE_REPORT.json").read_text(encoding="utf-8"))
        self.assertEqual(code, run_suite.EXIT_NO_TESTS)
        self.assertEqual(report["verdict"], "NO_TESTS_EXECUTED")
        self.assertIn("MODULE_NOT_RUN:m1", report["identity_problems"])


class WorkerResultTests(unittest.TestCase):
    def run_cases(self, *tests):
        sink = io.StringIO()
        result = StreamingResult(sink, "synthetic")
        unittest.TestSuite(tests).run(result)
        return [json.loads(line) for line in sink.getvalue().splitlines()]

    def test_subtest_failure_wins_over_later_success_and_ids_are_qualified(self):
        class Case(unittest.TestCase):
            def test_sub(self):
                with self.subTest(i=1):
                    self.fail("boom")

            def test_ok(self):
                pass
        rows = self.run_cases(Case("test_sub"), Case("test_ok"))
        status = {r["id"].rsplit(".", 1)[-1]: r["status"] for r in rows if r["kind"] == "TEST"}
        self.assertEqual(status, {"test_sub": "FAIL", "test_ok": "ok"})

        def test_function():
            pass
        case = unittest.FunctionTestCase(test_function)
        self.assertEqual(test_id(case), f"{__name__}.test_function")

    def test_a_later_skip_or_milder_failure_never_hides_a_worse_outcome(self):
        class Case(unittest.TestCase):
            def test_fail_then_skip(self):
                with self.subTest(i=1):
                    self.fail("boom")
                self.skipTest("skipped after a failure")

            def test_error_then_fail(self):
                with self.subTest(i=1):
                    raise RuntimeError("error")
                with self.subTest(i=2):
                    self.fail("fail")
        rows = self.run_cases(Case("test_fail_then_skip"), Case("test_error_then_fail"))
        status = {r["id"].rsplit(".", 1)[-1]: r["status"] for r in rows if r["kind"] == "TEST"}
        self.assertEqual(status, {"test_fail_then_skip": "FAIL", "test_error_then_fail": "ERROR"})

    def test_class_fixture_error_is_recorded_not_lost(self):
        class Broken(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError("fixture")

            def test_never(self):
                pass
        rows = self.run_cases(Broken("test_never"))
        self.assertTrue(any(r["kind"] == "FIXTURE_ERROR" for r in rows))
        self.assertFalse(any(r["kind"] == "TEST" and r["status"] == "ok" for r in rows))

    def test_flatten_preserves_order(self):
        a, b, c = (unittest.FunctionTestCase(lambda: None) for _ in range(3))
        self.assertEqual(list(flatten(unittest.TestSuite([a, unittest.TestSuite([b, c])]))), [a, b, c])


class CompareTests(unittest.TestCase):
    def test_identity_and_status_are_compared_not_totals(self):
        with TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            profile = dict(tests_run=2, wall_seconds=1.0, tests={"function:m.f": dict(status="ok"),
                                                                 "m.T.a": dict(status="ok")})
            (tmp / "seq.json").write_text(json.dumps(profile), encoding="utf-8")
            run = tmp / "run"
            run.mkdir()
            write(run, "w.ndjson", module_rows("m", ["m.f", "m.T.b"]))
            (run / "SUITE_REPORT.json").write_text(json.dumps(dict(
                schema="STARK_SUITE_RUN_V1", wall_seconds=0.5, identity_problems=[], fixture_errors=[],
                test_ids=["m.T.b", "m.f"])), encoding="utf-8")
            result = compare_runs.compare(tmp / "seq.json", run)
            self.assertFalse(result["identical"])  # same total (2), different identity
            self.assertEqual((result["only_in_reference"], result["only_in_candidate"]), (["m.T.a"], ["m.T.b"]))


if __name__ == "__main__":
    unittest.main()
