"""Profiling observes the real offline full-grid path; evidence bytes stay frozen."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research import analyze_quote_distance_fill_proxy_v2_r2 as cli
from research.research_files import r2_profiling as profiling
from research.research_tests import test_quote_distance_fill_proxy as fixtures


class R2ProfilingTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.raw, self.summary, self.records = fixtures.capture_files(self.root,
            [fixtures.book(1), fixtures.trade(2, 10, price=95), fixtures.book(3, 20)])
        self.outputs = [self.root / name for name in ("r2.json", "r2.md", "r2.ledger.jsonl")]
        self.profile = self.root / "r2.profile.json"
        self.argv = ["--input", str(self.raw), "--summary", str(self.summary), "--symbols", fixtures.SYMBOL,
            "--capital-budget-usdt", "30", "--output-json", str(self.outputs[0]), "--output-md", str(self.outputs[1]),
            "--output-ledger-jsonl", str(self.outputs[2])]

    def run_cli(self, *extra):
        with redirect_stdout(StringIO()):
            return cli.main([*self.argv, *extra])

    def test_profile_is_opt_in_and_no_memory_query_without_it(self):
        with patch.object(profiling, "peak_process_memory", side_effect=AssertionError("profiling disabled")):
            self.assertEqual(self.run_cli("--journal-mode", "fills"), 0)
        self.assertFalse(self.profile.exists())

    def test_economic_output_bytes_identical_with_and_without_profile(self):
        for mode in ("full", "fills", "none"):
            with self.subTest(mode=mode):
                self.profile = self.root / f"{mode}.profile.json"
                self.run_cli("--journal-mode", mode)
                expected = [p.read_bytes() for p in self.outputs if p.exists()]
                raw, summary = self.raw.read_bytes(), self.summary.read_bytes()
                self.run_cli("--journal-mode", mode, "--profile-json", str(self.profile))
                self.assertEqual(expected, [p.read_bytes() for p in self.outputs if p.exists()])
                self.assertEqual(self.raw.read_bytes(), raw)
                self.assertEqual(self.summary.read_bytes(), summary)
                self.assertTrue(self.profile.is_file())

    def test_measured_timings_counts_grid_and_sizes_match_real_outputs(self):
        self.run_cli("--journal-mode", "fills", "--profile-json", str(self.profile))
        profile, report = [json.loads(p.read_text(encoding="utf-8")) for p in (self.profile, self.outputs[0])]
        for key in ("total_wall_seconds", "process_cpu_seconds", "capture_load_validation_wall_seconds", "analysis_output_wall_seconds"):
            self.assertGreaterEqual(profile[key], 0)
        self.assertGreaterEqual(profile["total_wall_seconds"], profile["capture_load_validation_wall_seconds"] + profile["analysis_output_wall_seconds"])
        self.assertEqual(profile["input_raw_bytes"], self.raw.stat().st_size)
        self.assertEqual(profile["input_event_count"], len(self.records))
        self.assertEqual(profile["loaded_analysis_event_count"], 3)
        self.assertEqual(profile["symbol_count"], 1)
        self.assertEqual(profile["grid_sizes"], {"distances": 4, "rearm_delays": 5, "decision_holdoffs": 5, "symbol_tick_modes": 1})
        self.assertEqual(profile["scenario_count"], 100)
        self.assertEqual(profile["observed_scenario_count"], 100)
        self.assertIn("BID/ASK share", profile["scenario_count_formula"])
        self.assertEqual(profile["fill_event_count"], report["journal"]["fill_event_count"])
        self.assertEqual(profile["persisted_journal_rows"], len(self.outputs[2].read_text().splitlines()))
        self.assertEqual(profile["output_bytes"], dict(zip(("json", "markdown", "ledger"), (p.stat().st_size for p in self.outputs))))
        self.assertEqual(profile["journal_mode"], "fills")
        self.assertTrue(profile["python_version"])
        self.assertTrue(profile["platform"])
        self.assertFalse(profile["instrumentation"]["tracemalloc_enabled"])
        self.assertIsNone(profile["instrumentation"]["per_symbol_timing"])

    def test_supplied_tick_is_an_additional_measured_mode_not_side_doubling(self):
        self.run_cli("--journal-mode", "none", "--tick-size", f"{fixtures.SYMBOL}=0.01", "--profile-json", str(self.profile))
        profile = json.loads(self.profile.read_text())
        self.assertEqual(profile["scenario_count"], 200)
        self.assertEqual(profile["observed_scenario_count"], 200)
        self.assertIsNone(profile["output_bytes"]["ledger"])
        self.assertEqual(profile["persisted_journal_rows"], 0)
        self.assertFalse(self.outputs[2].exists())

    def test_memory_is_labelled_as_process_peak_or_null_with_reason(self):
        memory = profiling.peak_process_memory()
        self.assertIn(memory["measurement_type"], ("process_peak_working_set", "process_peak_rss"))
        if memory["value_bytes"] is None:
            self.assertTrue(memory["unavailable_reason"])
        else:
            self.assertGreater(memory["value_bytes"], 0)
            self.assertIsNone(memory["unavailable_reason"])
        self.assertIn("whole-process", memory["scope"])

    def test_unavailable_windows_measurement_is_null_not_zero(self):
        with patch.object(profiling.os, "name", "nt"), patch.object(profiling.ctypes, "WinDLL", create=True, side_effect=OSError("unavailable")):
            memory = profiling.peak_process_memory()
        self.assertEqual(memory["measurement_type"], "process_peak_working_set")
        self.assertIsNone(memory["value_bytes"])
        self.assertIn("unavailable", memory["unavailable_reason"])

    def test_profile_cannot_overwrite_any_evidence_or_output(self):
        for path in (self.raw, self.summary, *self.outputs):
            with self.subTest(path=path), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                self.run_cli("--profile-json", str(path))
        self.assertFalse(self.outputs[0].exists())

    def test_existing_profile_rejected_before_economic_output_writes(self):
        self.profile.write_bytes(b"preserved")
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.run_cli("--profile-json", str(self.profile))
        self.assertEqual(self.profile.read_bytes(), b"preserved")
        self.assertFalse(self.outputs[0].exists())

    def test_narrowed_full_grid_still_rejected_with_profiling(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            self.run_cli("--distances-bps", "3", "--profile-json", str(self.profile))
        self.assertFalse(self.profile.exists())
        self.assertFalse(self.outputs[0].exists())

    def test_separate_profile_publication_is_exclusive(self):
        profiling.write_profile(self.profile, {"profile_schema_version": 1})
        previous = self.profile.read_bytes()
        with self.assertRaises(FileExistsError):
            profiling.write_profile(self.profile, {"changed": True})
        self.assertEqual(self.profile.read_bytes(), previous)
        self.assertFalse(list(self.root.glob(".r2-profile-*")))
