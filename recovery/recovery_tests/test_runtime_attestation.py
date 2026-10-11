"""Dedicated runtime: pinned SQLite library actually loaded, verified bootstrap inputs, fail-closed."""
from dataclasses import replace
import base64
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
import zipfile

from recovery.recovery_files import runtime_attestation as attestation
from recovery.recovery_files.runtime_attestation import (CORE_FILES, MANIFEST_SCHEMA, QUALIFIED_PYTHON, QUALIFIED_SQLITE,
    RuntimeAttestationError, RuntimeFacts, attest_runtime, evaluate_attestation, observe_runtime)
from recovery.recovery_tools import stark_runtime as tool
from recovery.recovery_tools.stark_runtime import RuntimeBuildError

REPO = str(Path(__file__).resolve().parents[2])
BASE = r"C:\stark\runtime"
DLL = QUALIFIED_SQLITE["dll_sha256"]


def facts(**changes):
    digests = {name: f"{index:064x}" for index, name in enumerate(CORE_FILES)} | {"DLLs/sqlite3.dll": DLL, "loaded_sqlite": DLL}
    values = dict(platform="win32", prefix=BASE, base_prefix=BASE, python_version=QUALIFIED_PYTHON["version"],
        sqlite_version=QUALIFIED_SQLITE["version"], loaded_sqlite_paths=(BASE + r"\DLLs\sqlite3.dll",),
        sqlite_extension_path=BASE + r"\DLLs\_sqlite3.pyd", sys_path=("", REPO, BASE + r"\python314.zip", BASE + r"\Lib"),
        user_site=None, file_sha256=digests)
    return RuntimeFacts(**(values | changes))


def manifest(observed=None):
    observed = observed or facts()
    return dict(schema=MANIFEST_SCHEMA, python=dict(QUALIFIED_PYTHON),
                files={name: observed.file_sha256[name] for name in CORE_FILES})


class RuntimeAttestationTests(unittest.TestCase):
    def test_qualified_facts_pass(self):
        self.assertEqual(evaluate_attestation(facts(), manifest(), repository=REPO), ())

    def test_each_runtime_defect_is_refused_with_its_reason(self):
        cases = {
            "RUNTIME_IS_VIRTUAL_ENVIRONMENT": dict(prefix=r"C:\stark\venv"),
            "RUNTIME_PYTHON_NOT_QUALIFIED": dict(python_version="3.14.6"),
            "RUNTIME_SQLITE_VERSION_NOT_QUALIFIED": dict(sqlite_version="3.50.4"),
            "RUNTIME_SQLITE_LIBRARY_NOT_UNIQUE": dict(loaded_sqlite_paths=(BASE + r"\DLLs\sqlite3.dll", r"C:\other\sqlite3.dll")),
            "RUNTIME_SQLITE_LIBRARY_OUTSIDE_RUNTIME": dict(loaded_sqlite_paths=(r"C:\Windows\System32\sqlite3.dll",)),
            "RUNTIME_SQLITE_EXTENSION_OUTSIDE_RUNTIME": dict(sqlite_extension_path=r"C:\Python\DLLs\_sqlite3.pyd"),
            "RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME": dict(sys_path=("", REPO, r"C:\Python\Lib\site-packages")),
            "RUNTIME_USER_SITE_ENABLED": dict(user_site=r"C:\stark\runtime\user", sys_path=(REPO, r"C:\stark\runtime\user")),
            "RUNTIME_PLATFORM_NOT_QUALIFIED": dict(platform="linux"),
        }
        for reason, change in cases.items():
            with self.subTest(reason):
                self.assertIn(reason, evaluate_attestation(facts(**change), manifest(), repository=REPO))

    def test_checksums_must_match_pin_and_manifest(self):
        changed = facts(file_sha256=facts().file_sha256 | {"loaded_sqlite": "0" * 64})
        self.assertIn("RUNTIME_SQLITE_LIBRARY_CHECKSUM_DIFFERS", evaluate_attestation(changed, manifest(), repository=REPO))
        other = manifest() | dict(files=manifest()["files"] | {"python.exe": "f" * 64})
        self.assertIn("RUNTIME_CORE_FILES_DIFFER_FROM_MANIFEST", evaluate_attestation(facts(), other, repository=REPO))
        self.assertIn("RUNTIME_MANIFEST_INVALID", evaluate_attestation(facts(), None, repository=REPO))
        wrong = manifest() | dict(python=QUALIFIED_PYTHON | dict(archive_sha256="0" * 64))
        self.assertIn("RUNTIME_PYTHON_NOT_QUALIFIED", evaluate_attestation(facts(), wrong, repository=REPO))

    @unittest.skipUnless(sys.platform == "win32", "Windows loader evidence")
    def test_observation_reports_the_library_actually_loaded(self):
        observed = observe_runtime()
        self.assertEqual(observed.sqlite_version, sqlite3.sqlite_version)
        self.assertEqual(len(observed.loaded_sqlite_paths), 1)
        self.assertEqual(Path(observed.loaded_sqlite_paths[0]).name.lower(), "sqlite3.dll")
        self.assertEqual(observed.file_sha256["loaded_sqlite"], attestation.sha256_file(observed.loaded_sqlite_paths[0]))
        qualified = (Path(sys.base_prefix) / attestation.MANIFEST_NAME).is_file()
        if qualified and not sys.flags.no_user_site:
            self.skipTest("dedicated runtime launched without -s")
        if qualified:
            self.assertEqual(attest_runtime(repository=REPO)["sqlite"], QUALIFIED_SQLITE["version"])
        else:  # any other interpreter, e.g. the installed 3.50.4, must be refused
            with self.assertRaises(RuntimeAttestationError):
                attest_runtime(repository=REPO)


class RuntimeBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="stark-runtime-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_archive_members_cannot_escape_output(self):
        for name in ("../evil.dll", "/abs.dll", "C:/x.dll", "a/../../b"):
            archive = self.root / "bad.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("ok.txt", "ok")
                output.writestr(name, "x")
            with self.subTest(name), self.assertRaisesRegex(RuntimeBuildError, "unsafe"):
                tool.extract_verified(archive, self.root / "out")
            self.assertFalse((self.root / "out" / "ok.txt").exists())  # refused before any write

    def test_sqlite_archive_and_library_digests_are_pinned(self):
        archive = self.root / "fake.zip"
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("sqlite3.dll", b"not the official library")
        with self.assertRaisesRegex(RuntimeBuildError, "archive digest"):
            tool.sqlite_library(archive)

    def test_build_refuses_unverified_python_archive_without_creating_output(self):
        archive = self.root / "python.zip"
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("python.exe", b"x")
        target = self.root / "runtime"
        with self.assertRaisesRegex(RuntimeBuildError, "Python archive digest"):
            tool.build(python_archive=archive, sqlite_archive=archive, site_packages=self.root, output=target)
        self.assertFalse(target.exists())
        with self.assertRaisesRegex(RuntimeBuildError, "outside the repository"):
            tool.build(python_archive=archive, sqlite_archive=archive, site_packages=self.root, output=Path(REPO) / "rt")

    def _distribution(self, content=b"print(1)\n"):
        site = self.root / "site"
        info = site / "demo-1.0.dist-info"
        info.mkdir(parents=True)
        (site / "demo.py").write_bytes(content)
        (info / "METADATA").write_text("Metadata-Version: 2.1\nName: demo\nVersion: 1.0\n")
        digest = lambda data: "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        rows = [f"demo.py,{digest(b'print(1)' + bytes([10]))},9", f"demo-1.0.dist-info/METADATA,{digest((info / 'METADATA').read_bytes())},1",
                "demo-1.0.dist-info/RECORD,,"]
        (info / "RECORD").write_text("\n".join(rows) + "\n")
        return site

    def test_distribution_copy_verifies_every_recorded_file(self):
        site = self._distribution()
        evidence = tool.copy_distribution(site, "demo", "1.0", self.root / "target")
        self.assertEqual(evidence["files"], 3)
        self.assertEqual((self.root / "target" / "demo.py").read_bytes(), b"print(1)\n")
        with self.assertRaisesRegex(RuntimeBuildError, "not uniquely installed"):
            tool.copy_distribution(site, "demo", "2.0", self.root / "other")

    def test_tampered_distribution_file_is_refused(self):
        site = self._distribution()
        (site / "demo.py").write_bytes(b"print(2)\n")
        with self.assertRaisesRegex(RuntimeBuildError, "differs from RECORD"):
            tool.copy_distribution(site, "demo", "1.0", self.root / "target")

    def test_verify_detects_changed_extra_and_missing_files(self):
        runtime = self.root / "rt"
        (runtime / "DLLs").mkdir(parents=True)
        (runtime / "DLLs" / "sqlite3.dll").write_bytes(b"a")
        (runtime / "python.exe").write_bytes(b"b")
        files = tool._tree(runtime)
        (runtime / attestation.MANIFEST_NAME).write_text(json.dumps(dict(files=files)))
        self.assertEqual(tool.verify(runtime)["status"], "VERIFIED")
        (runtime / "DLLs" / "sqlite3.dll").write_bytes(b"c")
        (runtime / "extra.py").write_bytes(b"")
        os.remove(runtime / "python.exe")
        result = tool.verify(runtime)
        self.assertEqual((result["status"], result["changed"], result["extra"], result["missing"]),
                         ("DIFFERS", ["DLLs/sqlite3.dll"], ["extra.py"], ["python.exe"]))


if __name__ == "__main__":
    unittest.main()
