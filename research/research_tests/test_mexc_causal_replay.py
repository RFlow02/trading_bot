"""Replay/probe resource boundaries using synthetic metadata and original wire."""
import asyncio
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from research.mexc_causal_replay import read_evidence, replay_directory
from research.run_mexc_causal_probe import bounded_append, output_directory
from market_data.market_tests.test_mexc_causal_driver import active, driver, drain, seed
from market_data.market_tests.test_mexc_d1_decoder import deal, wrapper


class MexcCausalReplayTests(unittest.TestCase):
    def fixture(self, directory):
        async def build():
            e, c = driver()
            try:
                await active(e, c)
                e.handle_message(c, wrapper(deal()))
                events = drain(e)
                rows = []
                for event in events:
                    path = f"{event.receipt.sequence}.bin"
                    (directory / path).write_bytes(event.receipt.frame)
                    rows.append(dict(sequence=event.receipt.sequence, source_id="offline", provenance="CCXT_SHARED_CLIENT",
                        transport_generation=1, clock=asdict(event.receipt.clock), file=path,
                        bytes=len(event.receipt.frame), sha256=hashlib.sha256(event.receipt.frame).hexdigest()))
                # Deterministic seed point after both cached depth inputs.
                result = dict(mode="DRIVER", stop_reason="ACTIVE_WINDOW", driver_failure=None, source_id="offline",
                    driver_digest=e.prefix_sha256, snapshots=[dict(outcome="RECEIVED", snapshot=seed())],
                    events=[dict(state="VALIDATING", monotonic_ns=events[1].receipt.clock.monotonic_after_ns + 1)])
                (directory / "result.json").write_text(json.dumps(result), encoding="utf-8")
                (directory / "receipts.json").write_text(json.dumps(rows), encoding="utf-8")
                return result
            finally: await e.close()
        return asyncio.run(build())

    def test_original_wire_replay_has_stable_semantic_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); original = self.fixture(path)
            first, second = asyncio.run(replay_directory(path)), asyncio.run(replay_directory(path))
            self.assertEqual(first["prefix_sha256"], original["driver_digest"])
            self.assertEqual(first, second)
            self.assertTrue(first["active"])
            self.assertFalse(first["paper_replay"])

    def test_tampered_frame_hash_rejected_before_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); self.fixture(path); (path / "1.bin").write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "size differs"): read_evidence(path)

    def test_missing_receipt_is_not_silently_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); self.fixture(path)
            rows = json.loads((path / "receipts.json").read_text()); rows.pop(1)
            (path / "receipts.json").write_text(json.dumps(rows))
            with self.assertRaisesRegex(ValueError, "provenance/order"): read_evidence(path)

    def test_digest_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); result = self.fixture(path); result["driver_digest"] = "0" * 64
            (path / "result.json").write_text(json.dumps(result))
            with self.assertRaisesRegex(ValueError, "prefix differs"): asyncio.run(replay_directory(path))

    def test_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); self.fixture(path)
            rows = json.loads((path / "receipts.json").read_text()); rows[0]["file"] = "../outside.bin"
            (path / "receipts.json").write_text(json.dumps(rows))
            with self.assertRaisesRegex(ValueError, "escapes"): read_evidence(path)

    def test_metadata_size_and_count_are_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp); self.fixture(path)
            (path / "receipts.json").write_text(" " * (1024 * 1024 + 1))
            with self.assertRaisesRegex(ValueError, "metadata size"): read_evidence(path)

    def test_output_cannot_be_inside_repository(self):
        repo = Path(__file__).resolve().parents[2]
        with self.assertRaisesRegex(ValueError, "outside"): output_directory(repo / "runtime_d12")
        self.assertFalse((repo / "runtime_d12").exists())

    def test_telemetry_exhaustion_has_no_eviction(self):
        rows = [1]
        with self.assertRaisesRegex(ValueError, "capacity"): bounded_append(rows, 2, 1)
        self.assertEqual(rows, [1])
