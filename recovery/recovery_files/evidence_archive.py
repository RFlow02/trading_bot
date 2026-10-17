"""D-LR-10 phase 1: lossless archive and retention of segmented evidence (outside the trading process).

Archive (archiviazione lossless anticipata di segmenti sigillati). A segment sealed in the
journal may be archived while its session still runs: each file is compressed (lzma preset 6),
the archive is re-read and decompressed and its SHA-256 must equal the seal's; only then the
operational copy is removed. This is not an early deletion of evidence: the archive holds the
same bytes, bound to the journal seal, and the session's verification reads them back. The
last (open) segment and the session's small files are archived when the session is closed.

Retention. Three levels: detail (the archived segment files: 14 rolling days from the
session's close), permanent (manifests, certificate or quarantine marker, summaries, the
verification report and PERMANENT_SUMMARY.json: never deleted) and selected datasets
(HOLD_DATASET: kept until the hold is removed explicitly). A detail file is deleted only if
ALL hold: older than the window; its session closed, finally verified (SESSION_VERIFIED_FINAL)
and summarized permanently; its archive re-reads to the recorded digest; no HOLD_DATASET or
HOLD_INVESTIGATION. A quarantined or not qualified session receives HOLD_INVESTIGATION
automatically. plan_retention is the dry run; apply_retention executes exactly that plan,
re-checking every condition, and appends every deletion to RETENTION_LOG.ndjson.

The session journal stays in the Paper session domain: successors verify predecessors from
those bytes (D-LR-8). Pruning it needs a lineage contract extension; it is out of phase 1.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import sqlite3
from contextlib import closing

from recovery.recovery_files.durable_journal import fetch_record, read_only_journal_uri
from recovery.recovery_files.evidence_segments import SEGMENT_SEALED, manifest_bytes, segment_names

PRESET = 6
CHUNK = 1 << 20
INDEX = "ARCHIVE_INDEX.json"
LOG = "RETENTION_LOG.ndjson"
SUMMARY = "PERMANENT_SUMMARY.json"
HOLD_DATASET, HOLD_INVESTIGATION = "HOLD_DATASET.json", "HOLD_INVESTIGATION.json"
DETAIL_DAYS = 14
FINAL = "SESSION_VERIFIED_FINAL"
PERMANENT_FILES = ("clean_halt.json", "quarantine.json", "summary.json", "plan.json", "market_metadata.json")


class ArchiveError(RuntimeError):
    """Fail-closed refusal: nothing is removed, the operational copy stays."""


def _require(condition, message):
    if not condition:
        raise ArchiveError(message)


def _now():
    return datetime.now(timezone.utc)


def _stamp(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _sha256(path, *, compressed=False):
    digest, size = hashlib.sha256(), 0
    with (lzma.open(path, "rb") if compressed else Path(path).open("rb")) as stream:
        while chunk := stream.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _atomic_write(path, data):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _json(value):
    return (json.dumps(value, sort_keys=True, indent=1) + "\n").encode("utf-8")


def archive_file(source, target, *, expected_sha256=None):
    """Compress source to target (.xz) and prove the archive re-reads to the same bytes.

    Returns the original and archive digests and sizes. Any mismatch removes the partial
    archive and raises; the source is never touched.
    """
    source, target = Path(source), Path(target)
    _require(not target.exists(), f"archive {target.name} already exists")
    temporary = target.with_name(target.name + ".tmp")
    digest, size, renamed = hashlib.sha256(), 0, False
    try:
        with source.open("rb") as reader, lzma.open(temporary, "wb", preset=PRESET) as writer:
            while chunk := reader.read(CHUNK):
                digest.update(chunk)
                size += len(chunk)
                writer.write(chunk)
        with temporary.open("rb+") as stream:
            os.fsync(stream.fileno())
        original = digest.hexdigest()
        _require(expected_sha256 is None or original == expected_sha256, f"{source.name} differs from its seal")
        readback = _sha256(temporary, compressed=True)
        _require(readback == (original, size), f"{target.name} does not re-read to the original bytes")
        os.replace(temporary, target)
        renamed = True
        _require(_sha256(target, compressed=True) == (original, size), f"{target.name} changed after its rename")
    except BaseException:
        temporary.unlink(missing_ok=True)
        if renamed:
            target.unlink(missing_ok=True)
        raise
    archive_sha, archive_bytes = _sha256(target)
    return dict(name=source.name, sha256=original, bytes=size, archive=target.name, archive_sha256=archive_sha,
                archive_bytes=archive_bytes)


class SessionArchive:
    """The archive directory of one session: index, detail files, permanent files and holds."""

    def __init__(self, archive_root, session_id):
        self.root = Path(archive_root)
        self.directory = self.root / f"session-{session_id}"
        self.session_id = session_id
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self.directory / INDEX
        self.index = json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(
            session_id=session_id, detail={}, permanent={}, closed_at=None, outcome=None)
        _require(self.index["session_id"] == session_id, "archive index belongs to another session")

    def save(self):
        _atomic_write(self.directory / INDEX, _json(self.index))

    def log(self, **entry):
        line = (json.dumps(dict(entry, at=_stamp(_now())), sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        with (self.root / LOG).open("ab") as stream:
            stream.write(line)
            stream.flush()
            os.fsync(stream.fileno())

    def add_detail(self, source, *, expected_sha256=None, sealed=None):
        source = Path(source)
        record = archive_file(source, self.directory / (source.name + ".xz"), expected_sha256=expected_sha256)
        record.update(sealed=sealed, archived_at=_stamp(_now()))
        self.index["detail"][source.name] = record
        self.save()
        self.log(action="ARCHIVE", session_id=self.session_id, file=source.name, sha256=record["sha256"],
                 archive_sha256=record["archive_sha256"], sealed=sealed)
        source.unlink()  # only after the archive re-read to the original bytes and the index is durable
        return record

    def add_permanent(self, source):
        source = Path(source)
        target = self.directory / source.name
        if target.exists():
            _require(_sha256(target) == _sha256(source), f"permanent {source.name} differs from the archived copy")
        else:
            shutil.copyfile(source, target)
            with target.open("rb+") as stream:
                os.fsync(stream.fileno())
        self.index["permanent"][source.name] = _sha256(target)[0]
        self.save()

    def hold(self, kind, reason):
        _require(kind in (HOLD_DATASET, HOLD_INVESTIGATION), "unknown hold")
        _atomic_write(self.directory / kind, _json(dict(reason=reason, placed_at=_stamp(_now()))))
        self.log(action="HOLD", session_id=self.session_id, hold=kind, reason=reason)

    def release(self, kind, reason):
        """Explicit removal of a hold (the only way a held session becomes deletable)."""
        path = self.directory / kind
        _require(path.exists(), "no such hold")
        path.unlink()
        self.log(action="RELEASE", session_id=self.session_id, hold=kind, reason=reason)


def _journal_session(journal_path):
    with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
        return fetch_record(connection, 1).session_id


def _seal(journal_path, session_id, index):
    with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
        row = connection.execute("SELECT sequence FROM journal_records WHERE record_id=? AND event_type=?",
                                 (f"{session_id}:segment:{index}", SEGMENT_SEALED)).fetchone()
        return None if row is None else json.loads(fetch_record(connection, row[0]).payload_json)


def archive_sealed_segment(evidence_directory, journal_path, archive_root, index):
    """Lossless early archive of sealed segment `index`: its seal must exist and every byte must match it."""
    evidence_directory = Path(evidence_directory)
    session_id = _journal_session(journal_path)
    seal = _seal(journal_path, session_id, index)
    _require(seal is not None, f"segment {index} is not sealed in the journal")
    frames_name, evidence_name, manifest_name = segment_names(index)
    manifest = evidence_directory / manifest_name
    _require(manifest.is_file() and manifest.read_bytes() == manifest_bytes(seal)
             and hashlib.sha256(manifest.read_bytes()).hexdigest() == seal["manifest_sha256"],
             f"segment {index} manifest is missing or differs from its seal")
    archive = SessionArchive(archive_root, session_id)
    for name, kind in ((frames_name, "frames"), (evidence_name, "evidence")):
        if name in archive.index["detail"]:
            continue  # already archived: idempotent
        source = evidence_directory / name
        _require(source.is_file() and source.stat().st_size == seal[kind]["bytes"], f"{name} differs from its seal")
        archive.add_detail(source, expected_sha256=seal[kind]["sha256"], sealed=index)
    archive.add_permanent(manifest)
    return archive


def archive_closed_session(evidence_directory, journal_path, archive_root, *, verification=None):
    """Archive everything left of a closed session (clean halt or quarantine) and record its outcome.

    verification: the streaming verifier's result. A clean, QUALIFIED_EVIDENCE session becomes
    SESSION_VERIFIED_FINAL; anything else gets HOLD_INVESTIGATION automatically.
    """
    evidence_directory, journal_path = Path(evidence_directory), Path(journal_path)
    session_directory = journal_path.parent
    clean = (session_directory / "clean_halt.json").is_file()
    quarantined = (session_directory / "quarantine.json").is_file()
    _require(clean or quarantined, "only a closed session (certified or quarantined) is archived as closed")
    session_id = _journal_session(journal_path)
    with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
        seals = connection.execute("SELECT COUNT(*) FROM journal_records WHERE event_type=?", (SEGMENT_SEALED,)).fetchone()[0]
    for index in range(seals):
        archive = archive_sealed_segment(evidence_directory, journal_path, archive_root, index)
    archive = SessionArchive(archive_root, session_id)
    for name in segment_names(seals)[:2]:  # the open last segment: anchored by the final digest and the halt
        source = evidence_directory / name
        if name not in archive.index["detail"] and source.is_file():
            archive.add_detail(source, sealed=None)
    for name in PERMANENT_FILES:
        for directory in (session_directory, evidence_directory):
            if (directory / name).is_file():
                archive.add_permanent(directory / name)
                break
    status = None if verification is None else verification.get("status")
    final = clean and not quarantined and status == "QUALIFIED_EVIDENCE"
    if verification is not None:
        report = archive.directory / "VERIFICATION.json"
        _atomic_write(report, _json(verification))
        archive.index["permanent"]["VERIFICATION.json"] = _sha256(report)[0]
    archive.index.update(closed_at=_stamp(_now()), outcome=FINAL if final else "NOT_FINAL",
                         sealed_segments=seals)
    archive.save()
    if not final:
        archive.hold(HOLD_INVESTIGATION, "quarantined, unverified or not qualified: " + str(status))
    return archive


def write_permanent_summary(archive, *, summary, retained_days=DETAIL_DAYS):
    """PERMANENT_SUMMARY.json: what remains after the detail expires, with the declared reproducibility."""
    index = archive.index
    _require(index["closed_at"] is not None, "only a closed session has a permanent summary")
    closed = datetime.fromisoformat(index["closed_at"])
    value = dict(session_id=archive.session_id, outcome=index["outcome"],
                 verification_sha256=index["permanent"].get("VERIFICATION.json"),
                 certificate_sha256=index["permanent"].get("clean_halt.json"),
                 quarantine_sha256=index["permanent"].get("quarantine.json"),
                 manifests={k: v for k, v in index["permanent"].items() if k.endswith(".manifest.json")},
                 detail={name: dict(sha256=d["sha256"], bytes=d["bytes"]) for name, d in index["detail"].items()},
                 detail_expires_at=_stamp(closed + timedelta(days=retained_days)),
                 reproducibility=("REPLAY_FROM_ARCHIVE_UNTIL_DETAIL_EXPIRES" if index["outcome"] == FINAL
                                  else "HELD_UNTIL_INVESTIGATION_RELEASED"),
                 summary=summary)
    path = archive.directory / SUMMARY
    _atomic_write(path, _json(value))
    index["permanent"][SUMMARY] = _sha256(path)[0]
    archive.save()
    return value


def _deletable(archive, name, record, now, window):
    """The reasons a detail file must be kept (empty: deletable)."""
    reasons, index = [], archive.index
    if (archive.directory / HOLD_DATASET).exists():
        reasons.append("HOLD_DATASET")
    if (archive.directory / HOLD_INVESTIGATION).exists():
        reasons.append("HOLD_INVESTIGATION")
    if index["closed_at"] is None:
        reasons.append("SESSION_OPEN")
    elif datetime.fromisoformat(index["closed_at"]) + window > now:
        reasons.append("WITHIN_DETAIL_WINDOW")
    if index["outcome"] != FINAL:
        reasons.append("NOT_SESSION_VERIFIED_FINAL")
    summary = archive.directory / SUMMARY
    if not summary.is_file() or index["permanent"].get(SUMMARY) != _sha256(summary)[0]:
        reasons.append("PERMANENT_SUMMARY_MISSING_OR_ALTERED")
    elif json.loads(summary.read_text(encoding="utf-8"))["detail"].get(name, {}).get("sha256") != record["sha256"]:
        reasons.append("PERMANENT_SUMMARY_DOES_NOT_DECLARE_FILE")
    path = archive.directory / record["archive"]
    if not path.is_file() or _sha256(path) != (record["archive_sha256"], record["archive_bytes"]):
        reasons.append("ARCHIVE_ALTERED_OR_MISSING")
    elif _sha256(path, compressed=True) != (record["sha256"], record["bytes"]):
        reasons.append("ARCHIVE_DOES_NOT_RE_READ")
    return reasons


def plan_retention(archive_root, *, now=None, window=timedelta(days=DETAIL_DAYS)):
    """Dry run: every detail file with DELETE or KEEP and its reasons; nothing is changed."""
    now, plan = now or _now(), []
    for directory in sorted(Path(archive_root).glob("session-*")):
        archive = SessionArchive(archive_root, directory.name[len("session-"):])
        for name, record in sorted(archive.index["detail"].items()):
            if record.get("deleted_at"):
                continue
            reasons = _deletable(archive, name, record, now, window)
            plan.append(dict(session_id=archive.session_id, file=name, archive=record["archive"],
                             bytes=record["archive_bytes"], action="KEEP" if reasons else "DELETE", reasons=reasons))
    return plan


def apply_retention(archive_root, plan, *, now=None, window=timedelta(days=DETAIL_DAYS)):
    """Execute exactly the DELETE entries of a plan, re-checking each; returns the executed entries."""
    now, done = now or _now(), []
    for entry in plan:
        if entry["action"] != "DELETE":
            continue
        archive = SessionArchive(archive_root, entry["session_id"])
        record = archive.index["detail"][entry["file"]]
        _require(not record.get("deleted_at") and not _deletable(archive, entry["file"], record, now, window),
                 f"{entry['file']} is no longer deletable; the plan is stale")
        (archive.directory / record["archive"]).unlink()
        record["deleted_at"] = _stamp(now)
        archive.save()
        archive.log(action="DELETE", session_id=archive.session_id, file=entry["file"], sha256=record["sha256"],
                    archive_sha256=record["archive_sha256"], reason="DETAIL_RETENTION_EXPIRED_VERIFIED_SUMMARIZED")
        done.append(entry)
    return done


def detail_bytes(archive_root):
    """Bytes held at detail level (archived, not yet deleted)."""
    total = 0
    for path in Path(archive_root).glob(f"session-*/{INDEX}"):
        index = json.loads(path.read_text(encoding="utf-8"))
        total += sum(d["archive_bytes"] for d in index["detail"].values() if not d.get("deleted_at"))
    return total


def admit_session(archive_root, *, free_bytes, detail_budget_bytes, journal_reserve_bytes, projected_detail_bytes):
    """Admission of a new session (§3.7): held and unexpired detail, the live journal reserve and the new
    session's projected detail must fit both the free disk and the detail budget. Never deletes to make room."""
    held = detail_bytes(archive_root)
    reasons = []
    if held + projected_detail_bytes > detail_budget_bytes:
        reasons.append(f"DETAIL_BUDGET: held={held} projected={projected_detail_bytes} budget={detail_budget_bytes}")
    if journal_reserve_bytes + projected_detail_bytes > free_bytes:
        reasons.append(f"FREE_DISK: free={free_bytes} reserve={journal_reserve_bytes} projected={projected_detail_bytes}")
    holds = sorted(p.parent.name for kind in (HOLD_DATASET, HOLD_INVESTIGATION) for p in Path(archive_root).glob(f"session-*/{kind}"))
    return dict(admitted=not reasons, reasons=reasons, held_detail_bytes=held, holds=holds)
