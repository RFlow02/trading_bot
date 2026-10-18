"""The temporal readout names its input origin correctly; the origin never changes a metric."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from research import temporal_sampling_diagnostic as readout
from research.temporal_observability_fixture import run_fixture

FIXTURE_WORDS = ("Fixture sintetica", "simulati", "non un'acquisizione MEXC")


def without_origin(result):
    return {k: v for k, v in result.items() if k != "dataset_kind"}


class ReadoutOriginTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.sidecar = Path(self.temporary.name) / "telemetry"
        self.synthetic = await run_fixture(self.sidecar)
        self.saved = copy.deepcopy(self.synthetic)
        del self.saved["metadata"]["dataset_kind"]  # a saved Research acquisition carries no dataset_kind

    async def asyncTearDown(self):
        self.temporary.cleanup()

    def test_saved_acquisition_is_not_described_as_a_fixture(self):
        result = readout.analyze(self.saved, self.sidecar)
        self.assertEqual(result["status"], "COMPLETE_OFFLINE_READOUT", result.get("error"))
        self.assertEqual(result["dataset_kind"], "SAVED_ACQUISITION")
        text = readout.markdown(result)
        self.assertIn("Origine: **SAVED_ACQUISITION**. Acquisizione salvata", text)
        for word in FIXTURE_WORDS:
            self.assertNotIn(word, text)

    def test_synthetic_fixture_is_still_described_as_simulated(self):
        result = readout.analyze(self.synthetic, self.sidecar)
        self.assertEqual(result["dataset_kind"], "SYNTHETIC_DETERMINISTIC_NOT_MEXC")
        text = readout.markdown(result)
        for word in FIXTURE_WORDS:
            self.assertIn(word, text)
        self.assertNotIn("Acquisizione salvata", text)

    def test_unknown_origin_is_flagged_not_qualified(self):
        other = copy.deepcopy(self.synthetic)
        other["metadata"]["dataset_kind"] = "SOMETHING_ELSE"
        text = readout.markdown(readout.analyze(other, self.sidecar))
        self.assertIn("Tipo di input non riconosciuto", text)
        self.assertNotIn("Acquisizione salvata", text)

    def test_origin_changes_only_the_label_never_a_metric(self):
        synthetic = readout.analyze(self.synthetic, self.sidecar)
        saved = readout.analyze(self.saved, self.sidecar)
        self.assertEqual(json.dumps(without_origin(synthetic), sort_keys=True),
                         json.dumps(without_origin(saved), sort_keys=True))
        lines = lambda text: [l for l in text.splitlines() if not l.startswith("Origine:")]
        self.assertEqual(lines(readout.markdown(synthetic)), lines(readout.markdown(saved)))

    def test_end_to_end_markdown_file_of_a_saved_acquisition(self):
        raw = json.dumps(self.saved, allow_nan=False).encode()
        source = Path(self.temporary.name) / "saved.json"
        source.write_bytes(raw)
        out = Path(self.temporary.name) / "readout"
        code = readout.main(["--input", str(source), "--telemetry-dir", str(self.sidecar), "--output", str(out),
                             "--expected-input-sha256", hashlib.sha256(raw).hexdigest()])
        self.assertEqual(code, 0)
        text = (out / "temporal.md").read_text(encoding="utf-8")
        self.assertIn("SAVED_ACQUISITION", text)
        for word in FIXTURE_WORDS:
            self.assertNotIn(word, text)


if __name__ == "__main__":
    unittest.main()
