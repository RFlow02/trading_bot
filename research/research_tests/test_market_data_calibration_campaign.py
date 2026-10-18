"""Campaign orchestration offline: no venue, a fake launcher writes the runner's files."""
import json
from pathlib import Path
import tempfile
import unittest

from research import market_data_calibration_campaign as campaign

PLAN = json.loads((Path(campaign.REPO) / "docs/MARKET_DATA_CALIBRATION_V1/PLAN.json").read_text(encoding="utf-8"))


def report(status="COMPLETE", telemetry="COMPLETE", admission="PASS", warmup="READY"):
    return dict(metadata=dict(status=status), attempt_telemetry=dict(status=telemetry),
                targeted_research=dict(admission=[dict(symbol="ZK/USDT", status=admission)]),
                observation_diagnostics={"ZK/USDT": dict(warmup_status=warmup, warmup_failure_reason=None,
                                                         book_consumable=warmup != "FAILED")})


class FakeLauncher:
    def __init__(self, session=None, exit_code=0, readout_code=0, peak=100 << 20, cpu=1.0, wall=180.0):
        self.session, self.exit_code, self.readout_code = session, exit_code, readout_code
        self.peak, self.cpu, self.wall, self.commands = peak, cpu, wall, []

    def __call__(self, command, cwd, stdout, stderr, env):
        self.commands.append(command)
        Path(stdout).write_text("out", encoding="utf-8")
        Path(stderr).write_text("", encoding="utf-8")
        if "research.run_pair_selection" in command:
            if self.session is not None:
                Path(command[command.index("--output") + 1]).write_text(json.dumps(self.session), encoding="utf-8")
            return dict(exit_code=self.exit_code, wall_seconds=self.wall, cpu_seconds=self.cpu,
                        peak_working_set=self.peak)
        assert "research.temporal_sampling_diagnostic" in command
        assert command[command.index("--expected-input-sha256") + 1] == campaign.sha256_file(
            Path(command[command.index("--input") + 1]))
        return dict(exit_code=self.readout_code, wall_seconds=1.0, cpu_seconds=0.5, peak_working_set=1)


class CampaignTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def window(self, label="A1", config="A", **fake):
        launcher = FakeLauncher(**({"session": report()} | fake))
        return campaign.run_window(PLAN, "plan-sha", self.root, label, config, launcher=launcher, head="h"), launcher

    def test_plan_freezes_the_two_treatments_and_the_shared_parameters(self):
        self.assertEqual({k: v["sample_interval_seconds"] for k, v in PLAN["treatments"].items()}, {"A": .5, "C": .2})
        self.assertEqual((PLAN["duration_seconds"], PLAN["warmup_seconds"], PLAN["markout_tolerance_ms"]), (120, 60, 250))
        self.assertEqual(PLAN["max_windows"], 12)
        self.assertEqual(sum(len(b) for b in PLAN["blocks"].values()), 12)
        self.assertEqual([c for _, c in PLAN["blocks"]["block1"]], ["A", "C", "C", "A"])
        labels = [l for b in PLAN["blocks"].values() for l, _ in b]
        self.assertEqual(len(labels), len(set(labels)))

    def test_command_is_public_research_with_telemetry_and_the_frozen_values(self):
        command = campaign.window_command(PLAN, "C", Path("x.json"))
        joined = " ".join(command)
        for part in ("research.run_pair_selection", "--target-symbols ZK/USDT", "--duration-seconds 120.0",
                     "--sample-interval-seconds 0.2", "--attempt-telemetry", "--experimental-warmup-seconds 60.0",
                     PLAN["selector_config"]["path"]):
            self.assertIn(part, joined)
        for forbidden in ("api", "key", "secret", "paper", "order"):
            self.assertNotIn(forbidden, joined.lower().replace("research.run_pair_selection", ""))

    def test_qualified_window_keeps_hashes_manifest_and_ledger(self):
        row, launcher = self.window()
        self.assertEqual((row["window_class"], row["qualified"]), ("QUALIFIED", True))
        directory = self.root / "windows" / "01_A1"
        self.assertEqual((directory / "session.json.sha256").read_text(), row["acquisition_sha256"])
        manifest = json.loads((directory / "WINDOW_MANIFEST.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["files"]["session.json"]["sha256"], row["acquisition_sha256"])
        self.assertEqual(campaign.ledger_rows(self.root), [row])
        self.assertEqual(len(launcher.commands), 2)  # runner, then readout with the acquisition's own digest

    def test_windows_are_never_repeated_or_overwritten_and_the_budget_is_hard(self):
        self.window("A1")
        with self.assertRaises(RuntimeError):
            self.window("A1")
        plan = dict(PLAN, max_windows=2)
        campaign.run_window(plan, "p", self.root, "C1", "C", launcher=FakeLauncher(session=report()), head="h")
        with self.assertRaises(RuntimeError):
            campaign.run_window(plan, "p", self.root, "C2", "C", launcher=FakeLauncher(session=report()), head="h")
        self.assertEqual(len(campaign.ledger_rows(self.root)), 2)

    def test_every_failure_is_kept_and_classified_never_qualified(self):
        cases = {
            "RUNNER_NO_REPORT": dict(session=None, exit_code=1),
            "ADMISSION_FAILED": dict(session=report(status="NO_CANDIDATES", admission="FAIL"), exit_code=1),
            "BOOTSTRAP_OR_WARMUP_FAILED": dict(session=report(status="OBSERVATION_FAILED", telemetry="UNAVAILABLE",
                                                              warmup="FAILED"), exit_code=2),
            "NATIVE_INCOMPLETE": dict(session=report(status="PARTIAL", telemetry="UNAVAILABLE"), exit_code=2),
            "TELEMETRY_UNAVAILABLE": dict(session=report(telemetry="UNAVAILABLE"), exit_code=2),
            "READOUT_UNAVAILABLE": dict(readout_code=2),
            "RESOURCE_BUDGET_EXCEEDED": dict(peak=2 << 30),
        }
        for index, (expected, fake) in enumerate(cases.items()):
            with self.subTest(expected):
                row, _ = self.window(f"W{index}", **fake)
                self.assertEqual(row["window_class"], expected)
                self.assertFalse(row["qualified"])
                self.assertTrue((self.root / "windows" / f"{index + 1:02d}_W{index}" / "WINDOW_MANIFEST.json").exists())

    def test_cpu_budget_is_enforced(self):
        row, _ = self.window(cpu=200.0, wall=180.0)
        self.assertEqual(row["window_class"], "RESOURCE_BUDGET_EXCEEDED")

    def test_stop_rules(self):
        rows = lambda *classes: [dict(window_class=c) for c in classes]
        self.assertIsNone(campaign.stop_reason(rows("QUALIFIED", "BOOTSTRAP_OR_WARMUP_FAILED"), PLAN))
        self.assertEqual(campaign.stop_reason(rows("BOOTSTRAP_OR_WARMUP_FAILED", "BOOTSTRAP_OR_WARMUP_FAILED"), PLAN),
                         "STOP_SYSTEMATIC_BOOTSTRAP_FAILURE")
        for infra in campaign.INFRA_STOP:
            self.assertEqual(campaign.stop_reason(rows("QUALIFIED", infra), PLAN), "STOP_" + infra)
        self.assertIsNone(campaign.stop_reason(rows("QUALIFIED", "NATIVE_INCOMPLETE"), PLAN))


if __name__ == "__main__":
    unittest.main()
