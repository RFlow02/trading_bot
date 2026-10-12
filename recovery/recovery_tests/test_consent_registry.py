"""D1.4B-10 Gate C: a Paper consent is technically single-use (durable exclusive receipt per digest)."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from recovery.recovery_files import consent_registry as registry_module
from recovery.recovery_files.consent_registry import (ConsentRegistryError, consent_status, initialize_registry,
                                                      open_registry, reserve_consent)
from recovery.recovery_files.supervised_trial import CONSENT_STATEMENT, TrialContractError, canonical_sha256, verify_consent
from research import run_mexc_supervised_paper as runner

REPO = Path(__file__).resolve().parents[2]
PLAN, RUNTIME = "a" * 64, "b" * 64


def consent(**changes):
    return dict(statement=CONSENT_STATEMENT, execution="PAPER_SIMULATED_ONLY", plan_sha256=PLAN,
                runtime_manifest_sha256=RUNTIME, not_after_wall_ms=2_000_000_000_000, operator="tester") | changes


class ConsentRegistryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-consents-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.registry = self.root / "registry"
        initialize_registry(self.registry)

    def authorize(self, value, *, output="trial", registry=None, now=1_000):
        return runner.authorize_execution(value, plan_sha256=PLAN, runtime_manifest_sha256=RUNTIME,
            registry=self.registry if registry is None else registry, output=self.root / output, now_wall_ms=now)

    def receipts(self, registry=None):
        return sorted(p.name for p in (registry or self.registry).glob("*.receipt.json"))

    def test_first_use_spends_and_second_use_is_refused(self):
        execution = self.authorize(consent())
        digest = canonical_sha256(consent())
        self.assertEqual(execution["consent_sha256"], digest)
        receipt = json.loads(Path(execution["consent_receipt"]["receipt"]).read_text(encoding="utf-8"))
        self.assertEqual((receipt["consent_sha256"], receipt["plan_sha256"], receipt["status"]),
                         (digest, PLAN, "RESERVED_BEFORE_ACQUISITION"))
        self.assertEqual(consent_status(self.registry, digest), "CONSUMED")
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED: CONSUMED"):
            self.authorize(consent(), output="another")
        self.assertEqual(self.receipts(), [digest + ".receipt.json"])

    def test_a_copied_consent_file_is_the_same_consent(self):
        original, copy = self.root / "consent.json", self.root / "elsewhere" / "renamed.json"
        original.write_text(json.dumps(consent(), indent=4), encoding="utf-8")
        copy.parent.mkdir()
        copy.write_text(json.dumps(json.loads(original.read_text()), separators=(",", ":")), encoding="utf-8")
        self.authorize(json.loads(original.read_text()))
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED"):
            self.authorize(json.loads(copy.read_text()), output="other")

    def test_a_new_valid_consent_on_the_same_plan_is_distinct(self):
        self.authorize(consent())
        second = self.authorize(consent(not_after_wall_ms=2_000_000_000_001), output="second")
        self.assertNotEqual(second["consent_sha256"], canonical_sha256(consent()))
        self.assertEqual(len(self.receipts()), 2)

    def test_refused_consents_never_spend_anything(self):
        for name, value, reason in (("expired", consent(not_after_wall_ms=999), "CONSENT_EXPIRED"),
                                    ("plan", consent(plan_sha256="c" * 64), "CONSENT_PLAN_DIFFERS"),
                                    ("runtime", consent(runtime_manifest_sha256="c" * 64), "CONSENT_RUNTIME_DIFFERS")):
            with self.subTest(name):
                with self.assertRaisesRegex(TrialContractError, reason):
                    self.authorize(value)
        self.assertEqual(self.receipts(), [])
        # A refused consent stays spendable once its defect is corrected by a new, distinct consent.
        self.assertTrue(self.authorize(consent()))

    def test_execution_disabled_needs_no_consent_and_never_touches_a_registry(self):
        missing = self.root / "no-registry"
        self.assertIs(self.authorize(None, registry=missing), False)
        self.assertFalse(missing.exists())

    def test_registry_must_exist_be_valid_and_writable(self):
        for name, path in (("missing", self.root / "absent"), ("not-a-directory", self.root / "file")):
            with self.subTest(name):
                (self.root / "file").write_text("x")
                with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_REGISTRY_UNAVAILABLE"):
                    self.authorize(consent(), registry=path)
        corrupt = self.root / "corrupt"
        corrupt.mkdir()
        (corrupt / registry_module.MARKER).write_text("{")
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_REGISTRY_UNAVAILABLE"):
            self.authorize(consent(), registry=corrupt)
        with mock.patch.object(registry_module.os, "open", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_REGISTRY_UNAVAILABLE: PermissionError"):
                self.authorize(consent())
        self.assertEqual(self.receipts(), [])
        with self.assertRaisesRegex(ConsentRegistryError, "ALREADY_INITIALIZED"):
            initialize_registry(self.registry)
        for inside in (REPO / "stark_consent_registry", self.root / "trial" / "registry"):
            with self.subTest(inside=str(inside)):
                with self.assertRaisesRegex(ConsentRegistryError, "OUTSIDE_REPOSITORY_AND_TRIAL"):
                    self.authorize(consent(), registry=inside)

    def test_partial_or_corrupt_receipt_still_means_consumed(self):
        digest = canonical_sha256(consent())
        for content in (b"", b"{", json.dumps(dict(schema="OTHER")).encode()):
            with self.subTest(content=content):
                (self.registry / f"{digest}.receipt.json").write_bytes(content)
                self.assertEqual(consent_status(self.registry, digest), "CONSUMED_RECEIPT_CORRUPT")
                with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED: CONSUMED_RECEIPT_CORRUPT"):
                    self.authorize(consent())
                os.chmod(self.registry / f"{digest}.receipt.json", 0o666)
                (self.registry / f"{digest}.receipt.json").unlink()  # test cleanup only; the registry never deletes

    def test_write_failure_after_creation_leaves_the_consent_consumed(self):
        with mock.patch.object(registry_module.os, "write", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_RESERVED_RECEIPT_INCOMPLETE"):
                self.authorize(consent())
        self.assertEqual(consent_status(self.registry, canonical_sha256(consent())), "CONSUMED_RECEIPT_CORRUPT")
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED"):
            self.authorize(consent())  # no automatic retry, no reset

    def child(self, body):
        """A separate interpreter (same runtime flags) importing the repository code."""
        code = "import sys, json, time\nsys.path.insert(0, %r)\n" % str(REPO) + body
        return subprocess.Popen([sys.executable, "-E", "-s", "-B", "-c", code], cwd=REPO,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_concurrent_processes_cannot_both_acquire_the_same_consent(self):
        verified = verify_consent(consent(), plan_sha256=PLAN, runtime_manifest_sha256=RUNTIME, now_wall_ms=1_000)
        start = time.time() + 1.5
        body = f"""
from recovery.recovery_files.consent_registry import reserve_consent, ConsentRegistryError
while time.time() < {start!r}: pass
try:
    reserve_consent({str(self.registry)!r}, {verified!r}, plan_sha256={PLAN!r}, runtime_manifest_sha256={RUNTIME!r}, output="x")
    print("ACQUIRED")
except ConsentRegistryError as error:
    print("REFUSED " + str(error))
"""
        children = [self.child(body) for _ in range(6)]
        outputs = [child.communicate(timeout=60) for child in children]
        results = [out.strip() for out, _ in outputs]
        self.assertEqual(results.count("ACQUIRED"), 1, outputs)
        self.assertTrue(all(r.startswith("REFUSED CONSENT_ALREADY_CONSUMED") for r in results if r != "ACQUIRED"), outputs)
        self.assertEqual(len(self.receipts()), 1)

    def test_a_crash_after_reservation_leaves_the_consent_consumed(self):
        verified = verify_consent(consent(), plan_sha256=PLAN, runtime_manifest_sha256=RUNTIME, now_wall_ms=1_000)
        child = self.child(f"""
import os
from recovery.recovery_files.consent_registry import reserve_consent
reserve_consent({str(self.registry)!r}, {verified!r}, plan_sha256={PLAN!r}, runtime_manifest_sha256={RUNTIME!r}, output="x")
os._exit(3)  # abrupt termination right after the reservation: no cleanup, no handlers
""")
        child.communicate(timeout=60)
        self.assertEqual(child.returncode, 3)
        self.assertEqual(consent_status(self.registry, verified["consent_sha256"]), "CONSUMED")
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED"):
            self.authorize(consent())

    def test_runner_spends_before_any_directory_or_network_and_refuses_reuse(self):
        plan = json.loads((REPO / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())
        attestation = dict(manifest_sha256=RUNTIME, runtime="SYNTHETIC")
        value = consent(plan_sha256=canonical_sha256(plan))
        verified = verify_consent(value, plan_sha256=canonical_sha256(plan), runtime_manifest_sha256=RUNTIME,
                                  now_wall_ms=time.time_ns() // 1_000_000)
        reserve_consent(self.registry, verified, plan_sha256=canonical_sha256(plan), runtime_manifest_sha256=RUNTIME,
                        output="earlier")
        driver = mock.Mock(side_effect=AssertionError("network must not be reached"))
        with mock.patch.object(runner, "attest_runtime", return_value=attestation), \
                mock.patch.object(runner, "MexcCausalDriver", driver):
            with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED"):
                asyncio.run(runner.run_supervised_paper(self.root / "out", plan, consent=value, consent_registry=self.registry))
        self.assertFalse((self.root / "out").exists())
        driver.assert_not_called()

    def test_runner_execution_disabled_never_touches_the_registry(self):
        plan = json.loads((REPO / "docs" / "D1_4B_7_TRIAL_PLAN_CANDIDATE.json").read_text())
        missing = self.root / "never-created"
        with mock.patch.object(runner, "attest_runtime", return_value=dict(manifest_sha256=RUNTIME, runtime="SYNTHETIC")), \
                mock.patch.object(runner, "MexcCausalDriver", side_effect=RuntimeError("offline test stop")):
            result = asyncio.run(runner.run_supervised_paper(self.root / "disabled", plan, consent_registry=missing))
        self.assertEqual((result["execution"], result["stop_reason"]), ("DISABLED", "FAULT"))
        self.assertFalse(missing.exists())

    def test_marker_and_receipts_are_read_compatible(self):
        marker = open_registry(self.registry)
        self.assertEqual(marker["schema"], registry_module.REGISTRY_SCHEMA)
        # Historical consents keep their exact format: the same keys still verify (and are refused only if expired).
        historical = consent(not_after_wall_ms=1_791_801_380_860, operator="Flavio")
        self.assertEqual(set(historical), runner_keys())
        with self.assertRaisesRegex(TrialContractError, "CONSENT_EXPIRED"):
            verify_consent(historical, plan_sha256=PLAN, runtime_manifest_sha256=RUNTIME, now_wall_ms=1_791_801_380_861)
        self.assertTrue(verify_consent(historical, plan_sha256=PLAN, runtime_manifest_sha256=RUNTIME,
                                       now_wall_ms=1_791_801_380_860))

    def evidence_for(self, value):
        from recovery.recovery_files.trial_evidence import TrialEvidence
        path = self.root / f"evidence-{len(list(self.root.glob('evidence-*')))}.ndjson"
        evidence = TrialEvidence(path, max_bytes=1 << 16)
        evidence.append("TRIAL_HEADER", dict(plan_sha256=PLAN, execution=dict(consent_sha256=canonical_sha256(value))))
        evidence.append("TRIAL_END", {})
        evidence.close()
        return path

    def test_a_consent_spent_before_the_registry_is_registered_only_with_evidence(self):
        from recovery.recovery_files.consent_registry import register_prior_consumption
        spent, other = consent(operator="earlier"), consent(operator="unrelated")
        with self.assertRaisesRegex(ConsentRegistryError, "NOT_PROVEN_BY_EVIDENCE"):
            register_prior_consumption(self.registry, spent, trial_evidence=self.evidence_for(other))
        self.assertEqual(self.receipts(), [])
        evidence = self.evidence_for(spent)
        before = evidence.read_bytes()
        register_prior_consumption(self.registry, spent, trial_evidence=evidence)
        self.assertEqual(evidence.read_bytes(), before)  # historical evidence is only read
        receipt = json.loads((self.registry / f"{canonical_sha256(spent)}.receipt.json").read_text())
        self.assertEqual(receipt["status"], "CONSUMED_BEFORE_REGISTRY")
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED"):
            self.authorize(spent)  # still within its validity, yet refused
        with self.assertRaisesRegex(ConsentRegistryError, "CONSENT_ALREADY_CONSUMED"):
            register_prior_consumption(self.registry, spent, trial_evidence=evidence)  # never replaced


def runner_keys():
    from recovery.recovery_files.supervised_trial import CONSENT_KEYS
    return CONSENT_KEYS
