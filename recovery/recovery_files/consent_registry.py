"""One-shot consent registry: one durable, exclusively created receipt per verified consent digest.

Identity is the canonical SHA-256 of the verified consent, never its file name or
path: a copy is the same consent, any changed field is a new one. Reservation is
the exclusive creation (O_CREAT|O_EXCL, atomic on NTFS and POSIX) of
<digest>.receipt.json inside an explicitly initialized registry directory,
followed by write, flush and fsync of its content. The receipt's EXISTENCE is the
consumption: an empty, partial or corrupt receipt still refuses (fail-closed),
and a crash after creation leaves the consent consumed. Nothing here deletes,
resets, renames or retries. This is an authorization ledger, not an order
journal: it records which consent was spent, never what the trial did.

Limits (documented, not hidden): an administrator can delete receipts or the
registry; another registry path is another registry; Windows offers no directory
fsync, so the persistence of a just-created entry across power loss relies on
the NTFS metadata journal and is not proven here.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import time
from uuid import uuid4

from recovery.recovery_files.supervised_trial import TrialContractError, canonical_sha256
from recovery.recovery_files.trial_evidence import read_evidence

REGISTRY_SCHEMA = "STARK_CONSENT_REGISTRY_V1"
RECEIPT_SCHEMA = "STARK_CONSENT_RECEIPT_V1"
MARKER = "REGISTRY.json"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)


class ConsentRegistryError(TrialContractError):
    """The consent cannot be (or was already) spent; never retried automatically."""


def _write_exclusive(path, payload):
    """Create path exclusively, then write and fsync; existence is committed before the content."""
    data = (json.dumps(payload, allow_nan=False, sort_keys=True, indent=1) + "\n").encode("utf-8")
    descriptor = os.open(path, _FLAGS, 0o444)
    try:
        written = os.write(descriptor, data)
        if written != len(data):
            raise OSError("incomplete receipt write")
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    return data


def initialize_registry(path):
    """Explicit, one-time creation; an existing registry is never re-initialized."""
    directory = Path(path)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        _write_exclusive(directory / MARKER, dict(schema=REGISTRY_SCHEMA, registry_id=uuid4().hex,
                                                  created_wall_ms=time.time_ns() // 1_000_000))
    except FileExistsError:
        raise ConsentRegistryError("CONSENT_REGISTRY_ALREADY_INITIALIZED") from None
    return open_registry(directory)


def open_registry(path):
    """A missing or unreadable registry refuses: it is never created implicitly by a trial."""
    directory = Path(path)
    try:
        marker = json.loads((directory / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ConsentRegistryError(f"CONSENT_REGISTRY_UNAVAILABLE: {type(error).__name__}") from None
    if type(marker) is not dict or marker.get("schema") != REGISTRY_SCHEMA or type(marker.get("registry_id")) is not str:
        raise ConsentRegistryError("CONSENT_REGISTRY_UNAVAILABLE: invalid marker")
    return dict(marker, path=str(directory.resolve()))


def _receipt_path(directory, consent_sha256):
    if type(consent_sha256) is not str or not _DIGEST.fullmatch(consent_sha256):
        raise ConsentRegistryError("CONSENT_DIGEST_INVALID")
    return Path(directory) / f"{consent_sha256}.receipt.json"


def consent_status(path, consent_sha256):
    """UNUSED, CONSUMED, or CONSUMED_RECEIPT_CORRUPT (still consumed: existence decides)."""
    open_registry(path)
    receipt = _receipt_path(path, consent_sha256)
    if not receipt.exists():
        return "UNUSED"
    try:
        content = json.loads(receipt.read_text(encoding="utf-8"))
        valid = (type(content) is dict and content.get("schema") == RECEIPT_SCHEMA
                 and content.get("consent_sha256") == consent_sha256)
    except (OSError, ValueError):
        valid = False
    return "CONSUMED" if valid else "CONSUMED_RECEIPT_CORRUPT"


def reserve_consent(path, verified, *, plan_sha256, runtime_manifest_sha256, output, now_wall_ms=None):
    """Spend a verified consent exactly once, before any market acquisition or Paper effect.

    verified is verify_consent's result. Refuses CONSENT_ALREADY_CONSUMED if any
    receipt exists for its digest (whatever its content), and
    CONSENT_REGISTRY_UNAVAILABLE if the registry cannot be read or written.
    A write failure after creation leaves the consent consumed and refuses too.
    """
    registry = open_registry(path)
    if type(verified) is not dict or verified.get("execution") != "PAPER_SIMULATED_ONLY":
        raise ConsentRegistryError("VERIFIED_CONSENT_REQUIRED")
    receipt = _receipt_path(path, verified.get("consent_sha256"))
    payload = dict(schema=RECEIPT_SCHEMA, consent_sha256=verified["consent_sha256"], operator=verified["operator"],
                   not_after_wall_ms=verified["not_after_wall_ms"], plan_sha256=plan_sha256,
                   runtime_manifest_sha256=runtime_manifest_sha256, registry_id=registry["registry_id"],
                   reserved_wall_ms=time.time_ns() // 1_000_000 if now_wall_ms is None else now_wall_ms,
                   process_id=os.getpid(), output=str(output), status="RESERVED_BEFORE_ACQUISITION")
    try:
        data = _write_exclusive(receipt, payload)
    except FileExistsError:
        raise ConsentRegistryError("CONSENT_ALREADY_CONSUMED: " + consent_status(path, verified["consent_sha256"])) from None
    except OSError as error:
        if receipt.exists():
            raise ConsentRegistryError(f"CONSENT_RESERVED_RECEIPT_INCOMPLETE: {type(error).__name__}") from None
        raise ConsentRegistryError(f"CONSENT_REGISTRY_UNAVAILABLE: {type(error).__name__}") from None
    return dict(registry_id=registry["registry_id"], receipt=str(receipt.resolve()),
                receipt_sha256=hashlib.sha256(data).hexdigest(), reserved_wall_ms=payload["reserved_wall_ms"])


def register_prior_consumption(path, consent, *, trial_evidence):
    """Record a consent spent before this registry existed; proof is the trial's own evidence header.

    The consent file is only read. Refused unless the evidence's TRIAL_HEADER names
    exactly this consent's canonical digest; an existing receipt is never replaced.
    """
    registry = open_registry(path)
    digest = canonical_sha256(consent)
    rows = read_evidence(trial_evidence)
    header = rows[0]["payload"] if rows and rows[0]["kind"] == "TRIAL_HEADER" else {}
    execution = header.get("execution")
    if type(execution) is not dict or execution.get("consent_sha256") != digest:
        raise ConsentRegistryError("PRIOR_CONSUMPTION_NOT_PROVEN_BY_EVIDENCE")
    payload = dict(schema=RECEIPT_SCHEMA, consent_sha256=digest, operator=consent.get("operator"),
                   not_after_wall_ms=consent.get("not_after_wall_ms"), plan_sha256=header.get("plan_sha256"),
                   runtime_manifest_sha256=consent.get("runtime_manifest_sha256"), registry_id=registry["registry_id"],
                   reserved_wall_ms=time.time_ns() // 1_000_000, process_id=os.getpid(),
                   output=str(Path(trial_evidence).resolve().parent), status="CONSUMED_BEFORE_REGISTRY",
                   evidence_header_sha256=rows[1]["previous_sha256"] if len(rows) > 1 else None)
    try:
        data = _write_exclusive(_receipt_path(path, digest), payload)
    except FileExistsError:
        raise ConsentRegistryError("CONSENT_ALREADY_CONSUMED: " + consent_status(path, digest)) from None
    return dict(consent_sha256=digest, receipt_sha256=hashlib.sha256(data).hexdigest())


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Initialize or inspect the one-shot consent registry.")
    parser.add_argument("command", choices=("init", "status", "register-prior"))
    parser.add_argument("--registry", required=True)
    parser.add_argument("--consent-sha256")
    parser.add_argument("--consent", help="register-prior: the consent file already spent by a trial")
    parser.add_argument("--evidence", help="register-prior: that trial's trial_evidence.ndjson")
    args = parser.parse_args()
    if args.command == "init":
        print(json.dumps(initialize_registry(args.registry), indent=1))
    elif args.command == "register-prior":
        consent = json.loads(Path(args.consent).read_text(encoding="utf-8"))
        print(json.dumps(register_prior_consumption(args.registry, consent, trial_evidence=args.evidence), indent=1))
    else:
        print(consent_status(args.registry, args.consent_sha256))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
