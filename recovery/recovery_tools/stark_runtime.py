"""Build and verify the dedicated STARK runtime on Windows, outside the repository.

python -B -m recovery.recovery_tools.stark_runtime build --python-archive <python-3.14.7-amd64.zip>
    --sqlite-archive <sqlite-dll-win-x64-3540000.zip> --site-packages <existing site-packages> --output <new dir>
<new dir>\\python.exe -E -s -B -m recovery.recovery_tools.stark_runtime attest
<new dir>\\python.exe -E -s -B -m recovery.recovery_tools.stark_runtime verify

The official archives are local inputs verified against pinned digests; nothing is
downloaded here. Third-party distributions are copied only from an explicit
site-packages, file by file against their pip RECORD digests. The installed
Python, PATH, registry and shared libraries are never modified.
"""
import argparse
import base64
import hashlib
import importlib.metadata
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import zipfile

from recovery.recovery_files.runtime_attestation import (CORE_FILES, MANIFEST_NAME, MANIFEST_SCHEMA, QUALIFIED_PYTHON,
                                                          QUALIFIED_SQLITE, attest_runtime, sha256_file)

REPOSITORY = Path(__file__).resolve().parents[2]
# Exact closure of ccxt, websockets, protobuf and pytest as imported by the repository.
DISTRIBUTIONS = (("aiohappyeyeballs", "2.7.1"), ("aiohttp", "3.14.3"), ("aiohttp-fast-zlib", "0.3.0"),
    ("aiosignal", "1.4.0"), ("attrs", "26.1.0"), ("ccxt", "4.5.78"), ("certifi", "2026.6.17"), ("cffi", "2.0.0"),
    ("charset-normalizer", "3.4.7"), ("colorama", "0.4.6"), ("cryptography", "50.0.1"), ("frozenlist", "1.8.0"),
    ("idna", "3.18"), ("iniconfig", "2.3.0"), ("multidict", "6.7.1"), ("orjson", "3.11.9"), ("packaging", "26.3"),
    ("pluggy", "1.6.0"), ("propcache", "0.5.2"), ("protobuf", "7.36.1"), ("pycparser", "3.0"), ("Pygments", "2.21.0"),
    ("pytest", "9.1.1"), ("requests", "2.34.2"), ("typing_extensions", "4.16.0"), ("urllib3", "2.7.0"),
    ("websockets", "17.1"), ("winloop", "0.6.3"), ("yarl", "1.25.1"), ("zlib-ng", "1.0.0"))


class RuntimeBuildError(RuntimeError):
    pass


def _digest(path, algorithm):
    digest = hashlib.new(algorithm)
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _safe_member(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or ":" in name or name.startswith(("/", "\\")):
        raise RuntimeBuildError("unsafe archive member: " + name)
    return path


def extract_verified(archive, output):
    """Extract every member below output; absolute/parent/drive paths are refused before writing."""
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        for member in members:
            _safe_member(member.filename)
        for member in members:
            source.extract(member, output)
    return len(members)


def sqlite_library(archive):
    if _digest(archive, "sha3_256") != QUALIFIED_SQLITE["archive_sha3_256"]:
        raise RuntimeBuildError("SQLite archive digest differs from the qualified official release")
    with zipfile.ZipFile(archive) as source:
        data = source.read("sqlite3.dll")
    if hashlib.sha256(data).hexdigest() != QUALIFIED_SQLITE["dll_sha256"]:
        raise RuntimeBuildError("SQLite library digest differs from the qualified official release")
    return data


def _record_digest(value):
    algorithm, _, encoded = value.partition("=")
    if algorithm != "sha256" or not encoded:
        raise RuntimeBuildError("unsupported RECORD digest")
    return base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).hex()


def copy_distribution(site, name, version, target):
    """Copy one installed distribution, verifying each recorded file digest; return copied/skipped evidence."""
    matches = [d for d in importlib.metadata.distributions(path=[str(site)])
               if (d.metadata["Name"] or "").lower().replace("_", "-") == name.lower().replace("_", "-")]
    if len(matches) != 1 or matches[0].version != version:
        raise RuntimeBuildError(f"distribution {name}=={version} is not uniquely installed")
    copied, skipped = 0, []
    for entry in matches[0].files or ():
        relative = PurePosixPath(str(entry).replace("\\", "/"))
        if ".." in relative.parts:
            skipped.append(str(relative))  # console scripts outside site-packages are not needed
            continue
        if relative.parts and relative.parts[-2:-1] == ("__pycache__",):
            continue
        source = Path(site, *relative.parts)
        if entry.hash is None:
            if not (relative.name == "RECORD" and relative.parent.name.endswith(".dist-info")):
                raise RuntimeBuildError(f"{name}: unhashed file {relative}")
        elif not source.is_file() or _digest(source, "sha256") != _record_digest(f"{entry.hash.mode}={entry.hash.value}"):
            raise RuntimeBuildError(f"{name}: installed file differs from RECORD: {relative}")
        destination = Path(target, *relative.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        copied += 1
    return dict(name=name, version=version, files=copied, skipped_outside_site=skipped)


def _tree(root):
    files = {}
    for path in sorted(Path(root).rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_file() and "__pycache__" not in path.parts and relative != MANIFEST_NAME:
            files[relative] = sha256_file(path)
    return files


def build(*, python_archive, sqlite_archive, site_packages, output):
    output = Path(output).resolve()
    if output == REPOSITORY or REPOSITORY in output.parents:
        raise RuntimeBuildError("runtime must stay outside the repository")
    if output.exists():
        raise RuntimeBuildError("runtime output must not exist")
    if _digest(python_archive, "sha256") != QUALIFIED_PYTHON["archive_sha256"]:
        raise RuntimeBuildError("Python archive digest differs from the qualified official release")
    library = sqlite_library(sqlite_archive)
    staging = output.with_name(output.name + ".partial")
    if staging.exists():
        raise RuntimeBuildError("stale partial runtime must be inspected and removed explicitly")
    staging.mkdir(parents=True)
    members = extract_verified(python_archive, staging)
    original = sha256_file(staging / "DLLs" / "sqlite3.dll")
    (staging / "DLLs" / "sqlite3.dll").write_bytes(library)
    target = staging / "Lib" / "site-packages"
    distributions = [copy_distribution(Path(site_packages), name, version, target) for name, version in DISTRIBUTIONS]
    files = _tree(staging)
    manifest = dict(schema=MANIFEST_SCHEMA, python=QUALIFIED_PYTHON | dict(archive_members=members),
        sqlite=QUALIFIED_SQLITE | dict(replaced_bundled_dll_sha256=original),
        site_packages_source=str(Path(site_packages).resolve()), distributions=distributions, files=files,
        tree_sha256=hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
        launch="python.exe -E -s -B, from the repository directory",
        scope="dedicated STARK runtime; installed Python, PATH and registry unchanged")
    (staging / MANIFEST_NAME).write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
    staging.rename(output)
    check = subprocess.run([str(output / "python.exe"), "-E", "-s", "-B", "-m", "recovery.recovery_tools.stark_runtime",
                            "attest"], cwd=REPOSITORY, capture_output=True, text=True, timeout=120)
    if check.returncode:
        raise RuntimeBuildError("built runtime failed attestation: " + check.stdout + check.stderr)
    return json.loads(check.stdout)


def verify(runtime=None):
    """Recompute every runtime file against its manifest (bytecode caches excluded)."""
    root = Path(runtime or sys.base_prefix)
    manifest = json.loads((root / MANIFEST_NAME).read_text(encoding="utf-8"))
    observed = _tree(root)
    expected = manifest["files"]
    missing = sorted(set(expected) - set(observed))
    extra = sorted(set(observed) - set(expected))
    changed = sorted(name for name in set(expected) & set(observed) if expected[name] != observed[name])
    return dict(status="VERIFIED" if not (missing or extra or changed) else "DIFFERS", files=len(observed),
                missing=missing, extra=extra, changed=changed, core=list(CORE_FILES),
                tree_sha256=hashlib.sha256(json.dumps(observed, sort_keys=True).encode()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("build", "attest", "verify"))
    parser.add_argument("--python-archive")
    parser.add_argument("--sqlite-archive")
    parser.add_argument("--site-packages")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.action == "build":
        if not all((args.python_archive, args.sqlite_archive, args.site_packages, args.output)):
            parser.error("build requires both archives, --site-packages and --output")
        result = build(python_archive=args.python_archive, sqlite_archive=args.sqlite_archive,
                       site_packages=args.site_packages, output=args.output)
    elif args.action == "attest":
        result = attest_runtime(repository=REPOSITORY)
    else:
        result = verify()
    print(json.dumps(result, indent=1, sort_keys=True))
    return 0 if result.get("status") in ("QUALIFIED_RUNTIME", "VERIFIED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
