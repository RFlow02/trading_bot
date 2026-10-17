"""Persistent domain: one control lease, hash-chained lifecycle, at-most-once start intents."""
from pathlib import Path
import tempfile
import unittest

from orchestration.domain import Domain, DomainError, create_domain


class DomainTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="stark-domain-")
        self.addCleanup(self.tmp.cleanup)
        self.root = create_domain(Path(self.tmp.name) / "d", "test-domain", created_at_utc="2026-10-17T00:00:00Z")

    def walk(self, domain, *states):
        for state in states:
            domain.transition("T", state, campaign_id="c", utc="2026-10-17T00:00:00Z")

    def test_create_once_and_single_control_holder(self):
        with self.assertRaises(DomainError):
            create_domain(self.root, "again")
        first = Domain.open(self.root)
        try:
            with self.assertRaisesRegex(DomainError, "held by another"):
                Domain.open(self.root)
        finally:
            first.close()
        Domain.open(self.root).close()

    def test_only_legal_arcs_and_the_chain_survives_reopen(self):
        domain = Domain.open(self.root)
        self.walk(domain, "BOOT_SAFE", "IDLE", "EVALUATING", "NO_SESSION", "COOLDOWN")
        for illegal in ("LAUNCHED", "VERIFYING", "BOOT_SAFE"):
            with self.subTest(illegal), self.assertRaisesRegex(DomainError, "illegal"):
                domain.transition("T", illegal, campaign_id="c")
        domain.close()
        again = Domain.open(self.root)
        self.assertEqual((again.state, again.counters["events"]), ("COOLDOWN", 5))
        again.close()

    def test_tampered_truncated_or_reordered_logs_refuse_to_load(self):
        domain = Domain.open(self.root)
        self.walk(domain, "BOOT_SAFE", "IDLE", "EVALUATING", "NO_SESSION")
        domain.close()
        log = self.root / "control" / "events.ndjson"
        original = log.read_bytes()
        lines = original.splitlines(keepends=True)
        edited_time = lines[0] + lines[1].replace(b'"utc":"', b'"utc":"1', 1) + b"".join(lines[2:])
        cases = dict(truncated=original[:-3], edited=original.replace(b'"EVALUATING"', b'"PLANNING"', 1),
                     edited_time=edited_time,
                     reordered=lines[1] + lines[0] + b"".join(lines[2:]), dropped=lines[0] + b"".join(lines[2:]),
                     appended_forged=original + lines[-1])
        for name, data in cases.items():
            with self.subTest(name):
                log.write_bytes(data)
                with self.assertRaises(DomainError):
                    Domain.open(self.root)
        log.write_bytes(original)
        Domain.open(self.root).close()

    def test_start_intents_are_at_most_once_and_unresolved_ones_are_reported(self):
        domain = Domain.open(self.root)
        try:
            domain.write_intent("k1", dict(a=1))
            with self.assertRaisesRegex(DomainError, "LAUNCH_KEY_ALREADY_USED"):
                domain.write_intent("k1", dict(a=1))
            self.assertEqual(domain.unresolved_intents(), ["k1"])
            domain.write_result("k1", dict(status="CHILD_EXITED"))
            self.assertEqual(domain.unresolved_intents(), [])
            with self.assertRaises(FileExistsError):
                domain.write_result("k1", dict(status="OTHER"))
        finally:
            domain.close()

    def test_layout_changes_refuse(self):
        (self.root / "evidence").rmdir()
        with self.assertRaisesRegex(DomainError, "layout"):
            Domain.open(self.root)


if __name__ == "__main__":
    unittest.main()
