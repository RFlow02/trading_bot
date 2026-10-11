"""Attest the dedicated STARK runtime: the SQLite library actually loaded, not a version string.

A plain venv reuses its base interpreter's DLLs, so it cannot replace the SQLite
used by _sqlite3. The qualified runtime is a private copy of an official CPython
archive whose DLLs/sqlite3.dll is the official SQLite build pinned below
(see recovery/recovery_tools/stark_runtime.py). Attestation is read-only and
fail-closed; it never repairs, preloads or substitutes a library. The WAL guard
in durable_journal remains independently in force on every runtime.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys

QUALIFIED_SQLITE = dict(version="3.54.0", archive="sqlite-dll-win-x64-3540000.zip",
    url="https://www.sqlite.org/2026/sqlite-dll-win-x64-3540000.zip",
    archive_sha3_256="f5fb500c73a3afd89976386bb8e4fdc8b5b65c052e187fb1ada1f5de034cd45b",
    dll_sha256="5ca6a16bdd2c5a5037b1e3a942d9ac1c66efe2def902b202d44774680a8a4656")
QUALIFIED_PYTHON = dict(version="3.14.7", archive="python-3.14.7-amd64.zip",
    url="https://www.python.org/ftp/python/3.14.7/python-3.14.7-amd64.zip",
    archive_sha256="ac1a727a71738e11de80b76e975f9b8a258aea6412bfc31696b929d59c6aafd0")
MANIFEST_NAME = "stark_runtime.json"
MANIFEST_SCHEMA = "STARK_RUNTIME_V1"
CORE_FILES = ("python.exe", "python314.dll", "DLLs/_sqlite3.pyd", "DLLs/sqlite3.dll")


class RuntimeAttestationError(RuntimeError):
    """The process is not the declared qualified runtime; nothing may be created."""


@dataclass(frozen=True)
class RuntimeFacts:
    platform: str
    prefix: str
    base_prefix: str
    python_version: str
    sqlite_version: str
    loaded_sqlite_paths: tuple
    sqlite_extension_path: str
    sys_path: tuple
    user_site: str | None
    file_sha256: dict  # relative core path -> observed digest, or None when absent


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def loaded_module_paths(basename):
    """Every module of this process whose file name is basename (Windows loader view)."""
    import ctypes
    from ctypes import wintypes
    psapi, kernel = ctypes.WinDLL("psapi", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p), wintypes.DWORD,
                                         ctypes.POINTER(wintypes.DWORD)]
    psapi.GetModuleFileNameExW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]
    process, needed = kernel.GetCurrentProcess(), wintypes.DWORD()
    modules = (ctypes.c_void_p * 4096)()
    if not psapi.EnumProcessModules(process, modules, ctypes.sizeof(modules), ctypes.byref(needed)):
        raise RuntimeAttestationError("RUNTIME_MODULE_ENUMERATION_FAILED")
    count = needed.value // ctypes.sizeof(ctypes.c_void_p)
    if count > len(modules):
        raise RuntimeAttestationError("RUNTIME_MODULE_ENUMERATION_INCOMPLETE")
    result, buffer = [], ctypes.create_unicode_buffer(32768)
    for handle in modules[:count]:
        if psapi.GetModuleFileNameExW(process, handle, buffer, len(buffer)) and Path(buffer.value).name.lower() == basename.lower():
            result.append(buffer.value)
    return tuple(result)


def observe_runtime():
    """Collect facts from this process. Imports sqlite3 so its library is loaded."""
    import site
    import sqlite3
    import _sqlite3
    base = Path(sys.base_prefix)
    loaded = loaded_module_paths("sqlite3.dll") if sys.platform == "win32" else ()
    digests = {name: (sha256_file(base / name) if (base / name).is_file() else None) for name in CORE_FILES}
    return RuntimeFacts(sys.platform, sys.prefix, sys.base_prefix, sys.version.split()[0], sqlite3.sqlite_version,
        loaded, _sqlite3.__file__, tuple(sys.path), site.getusersitepackages() if site.ENABLE_USER_SITE else None,
        digests | {"loaded_sqlite": sha256_file(loaded[0]) if len(loaded) == 1 else None})


def _same(left, right):
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


def _inside(path, root):
    path, root = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(root))
    return path == root or path.startswith(root.rstrip("\\/") + os.sep)


def evaluate_attestation(facts, manifest, *, repository):
    """Pure check of observed facts against the pinned qualification and the runtime manifest."""
    reasons = []
    if facts.platform != "win32":
        reasons.append("RUNTIME_PLATFORM_NOT_QUALIFIED")
    if type(manifest) is not dict or manifest.get("schema") != MANIFEST_SCHEMA:
        reasons.append("RUNTIME_MANIFEST_INVALID")
        manifest = {}
    if not _same(facts.prefix, facts.base_prefix):
        reasons.append("RUNTIME_IS_VIRTUAL_ENVIRONMENT")  # a venv cannot change the loaded SQLite
    if facts.python_version != QUALIFIED_PYTHON["version"] or manifest.get("python", {}).get("archive_sha256") != QUALIFIED_PYTHON["archive_sha256"]:
        reasons.append("RUNTIME_PYTHON_NOT_QUALIFIED")
    if facts.sqlite_version != QUALIFIED_SQLITE["version"]:
        reasons.append("RUNTIME_SQLITE_VERSION_NOT_QUALIFIED")
    expected_dll = os.path.join(facts.base_prefix, "DLLs", "sqlite3.dll")
    if len(facts.loaded_sqlite_paths) != 1:
        reasons.append("RUNTIME_SQLITE_LIBRARY_NOT_UNIQUE")
    elif not _same(facts.loaded_sqlite_paths[0], expected_dll):
        reasons.append("RUNTIME_SQLITE_LIBRARY_OUTSIDE_RUNTIME")
    if facts.file_sha256.get("loaded_sqlite") != QUALIFIED_SQLITE["dll_sha256"] or facts.file_sha256.get("DLLs/sqlite3.dll") != QUALIFIED_SQLITE["dll_sha256"]:
        reasons.append("RUNTIME_SQLITE_LIBRARY_CHECKSUM_DIFFERS")
    if not _same(facts.sqlite_extension_path, os.path.join(facts.base_prefix, "DLLs", "_sqlite3.pyd")):
        reasons.append("RUNTIME_SQLITE_EXTENSION_OUTSIDE_RUNTIME")
    recorded = manifest.get("files", {})
    if any(recorded.get(name) is None or facts.file_sha256.get(name) != recorded.get(name) for name in CORE_FILES):
        reasons.append("RUNTIME_CORE_FILES_DIFFER_FROM_MANIFEST")
    # Imports may come only from the runtime itself or the repository (cwd/script directory).
    if facts.user_site is not None and any(entry and _same(entry, facts.user_site) for entry in facts.sys_path):
        reasons.append("RUNTIME_USER_SITE_ENABLED")
    if any(entry and not (_inside(entry, facts.base_prefix) or _same(entry, repository)) for entry in facts.sys_path):
        reasons.append("RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME")
    return tuple(reasons)


def attest_runtime(*, repository=None):
    """Raise unless this process is the qualified dedicated runtime; return the evidence otherwise."""
    repository = Path(repository or Path(__file__).resolve().parents[2])
    path = Path(sys.base_prefix) / MANIFEST_NAME
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = None
    facts = observe_runtime()
    reasons = evaluate_attestation(facts, manifest, repository=repository)
    if reasons:
        error = RuntimeAttestationError(",".join(reasons))
        error.facts = facts
        raise error
    return dict(status="QUALIFIED_RUNTIME", runtime=facts.base_prefix, python=facts.python_version,
                sqlite=facts.sqlite_version, loaded_sqlite=facts.loaded_sqlite_paths[0],
                sqlite_dll_sha256=facts.file_sha256["loaded_sqlite"], manifest_sha256=sha256_file(path),
                core_sha256={name: facts.file_sha256[name] for name in CORE_FILES},
                qualification=dict(sqlite=QUALIFIED_SQLITE, python=QUALIFIED_PYTHON))
