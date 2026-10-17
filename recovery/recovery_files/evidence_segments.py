"""D-LR-10 phase 1: segmented trial evidence and its EVIDENCE_SEGMENT_SEALED control record.

A segment k is frames-k.ndjson plus evidence-k.ndjson: byte-identical lines of today's
frames.ndjson and trial_evidence.ndjson. Their chains (capture prefix_sha256, evidence
previous_sha256) continue across segments, so the concatenation is exactly today's file.

Sealing, always between completed cycles and only right after an execution checkpoint:
1. both files are flushed, fsynced and closed; their SHA-256, sizes, counts, first/last
   numbers and chain tails were computed while writing;
2. segment-k.manifest.json is written atomically: the seal payload without its own digest;
3. the owner appends EVIDENCE_SEGMENT_SEALED (control record, no index row, covered by the
   seal V2 at halt); its payload carries the manifest digest and chains to the previous seal;
4. only then the next segment opens.

A crash before 3 leaves an unsealed segment: never qualified evidence. The journal record
is the anchor; the manifest and the files must match it. The last segment of a session is
not sealed in the journal: like today's single file it is anchored by the runner's final
evidence digest and the clean-halt certificate.

Declared in GENESIS v2 configuration["evidence_segments"]; without it the record is refused.
A seal never coincides with a Clock barrier: both must immediately follow a checkpoint.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path

SEGMENT_SEALED = "EVIDENCE_SEGMENT_SEALED"
POLICY_KEYS = frozenset({"version", "max_frames", "max_bytes", "max_seconds"})
DEFAULT_POLICY = dict(version=1, max_frames=50_000, max_bytes=64 * 1024 * 1024, max_seconds=1800)
HARD_FACTOR = 2  # a segment closes at the first boundary past its target; past twice the target writing fails closed
SEAL_KEYS = frozenset({"version", "session_id", "seal_id", "index", "checkpoint", "frames", "evidence",
                       "previous_seal_sha256", "manifest_sha256"})
FILE_KEYS = frozenset({"name", "sha256", "bytes", "rows", "first", "last", "tail_sha256"})
CHECKPOINT_KEYS = frozenset({"sequence", "record_id", "sha256"})
ZERO = "0" * 64


class EvidenceSegmentError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise EvidenceSegmentError(message)


def _hex64(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def validate_segment_policy(policy):
    _require(type(policy) is dict and set(policy) == POLICY_KEYS and policy["version"] == 1,
             "invalid evidence segment policy")
    for name in ("max_frames", "max_bytes", "max_seconds"):
        _require(type(policy[name]) is int and policy[name] >= 1, f"invalid evidence segment {name}")
    _require(policy["max_bytes"] >= 1024, "evidence segment byte target below 1 KiB")
    return policy


def segment_names(index):
    return f"frames-{index:06d}.ndjson", f"evidence-{index:06d}.ndjson", f"segment-{index:06d}.manifest.json"


def manifest_bytes(payload):
    """The manifest file: the seal payload without its own digest, canonical JSON plus newline."""
    body = {key: value for key, value in payload.items() if key != "manifest_sha256"}
    return (json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


class SegmentCursor:
    """Verified continuity of the seals of one session (kept by the journal replay's Clock cursor)."""

    def __init__(self, session_id, policy):
        self.session_id, self.policy = session_id, validate_segment_policy(policy)
        self.index, self.frames_next, self.frames_tail = 0, 1, ZERO
        self.evidence_next, self.evidence_tail, self.previous = 0, ZERO, ZERO

    def payload(self, *, checkpoint_record, frames, evidence):
        """The next seal payload for the given closed files (validated again when committed)."""
        payload = dict(version=1, session_id=self.session_id, seal_id=f"{self.session_id}:segment:{self.index}",
                       index=self.index, checkpoint=dict(sequence=checkpoint_record.sequence,
                           record_id=checkpoint_record.record_id,
                           sha256=hashlib.sha256(checkpoint_record.payload_json.encode("utf-8")).hexdigest()),
                       frames=frames, evidence=evidence, previous_seal_sha256=self.previous)
        payload["manifest_sha256"] = hashlib.sha256(manifest_bytes(payload)).hexdigest()
        return payload

    def _file(self, value, name, first, tail, limit):
        _require(type(value) is dict and set(value) == FILE_KEYS and value["name"] == name, f"invalid sealed {name}")
        _require(_hex64(value["sha256"]) and _hex64(value["tail_sha256"]), f"invalid sealed {name} digest")
        for key in ("bytes", "rows", "first", "last"):
            _require(type(value[key]) is int, f"invalid sealed {name} {key}")
        _require(value["first"] == first and value["rows"] >= 0 and value["last"] == first + value["rows"] - 1,
                 f"sealed {name} does not continue the previous segment")
        _require(0 <= value["bytes"] <= HARD_FACTOR * self.policy["max_bytes"] and (value["rows"] == 0) == (value["bytes"] == 0),
                 f"sealed {name} exceeds its capacity")
        _require(value["rows"] > 0 or value["tail_sha256"] == tail, f"empty sealed {name} changes the chain tail")
        _require(limit is None or value["rows"] <= HARD_FACTOR * limit, f"sealed {name} exceeds its capacity")

    def on_seal(self, record, payload, *, previous_record):
        _require(type(payload) is dict and set(payload) == SEAL_KEYS and payload["version"] == 1,
                 "invalid EVIDENCE_SEGMENT_SEALED schema")
        _require(payload["session_id"] == record.session_id == self.session_id
                 and payload["seal_id"] == record.record_id == record.correlation_id
                 == f"{self.session_id}:segment:{self.index}" and payload["index"] == self.index,
                 "seal identity or index does not continue the session")
        _require(previous_record.event_type == "RECOVERY_STATE_CHECKPOINT" and previous_record.sequence == record.sequence - 1,
                 "a seal must immediately follow an execution checkpoint")
        checkpoint = payload["checkpoint"]
        _require(type(checkpoint) is dict and set(checkpoint) == CHECKPOINT_KEYS
                 and checkpoint == dict(sequence=previous_record.sequence, record_id=previous_record.record_id,
                     sha256=hashlib.sha256(previous_record.payload_json.encode("utf-8")).hexdigest()),
                 "seal does not cover the preceding checkpoint")
        frames_name, evidence_name, _ = segment_names(self.index)
        self._file(payload["frames"], frames_name, self.frames_next, self.frames_tail, self.policy["max_frames"])
        self._file(payload["evidence"], evidence_name, self.evidence_next, self.evidence_tail, None)
        _require(payload["previous_seal_sha256"] == self.previous, "seal chain differs")
        _require(payload["manifest_sha256"] == hashlib.sha256(manifest_bytes(payload)).hexdigest(),
                 "seal manifest digest differs from its payload")
        frames, evidence = payload["frames"], payload["evidence"]
        self.frames_next, self.frames_tail = frames["last"] + 1, frames["tail_sha256"]
        self.evidence_next, self.evidence_tail = evidence["last"] + 1, evidence["tail_sha256"]
        self.previous = hashlib.sha256(record.payload_json.encode("utf-8")).hexdigest()
        self.index += 1

    def state(self):
        return dict(index=self.index, frames_next=self.frames_next, evidence_next=self.evidence_next,
                    previous_seal_sha256=self.previous)


class SegmentFile:
    """One append-only segment file, created exclusively; hashes and counts exactly what it writes."""

    def __init__(self, path):
        self.path = Path(path)
        self._file = self.path.open("xb")
        self._sha, self.bytes, self.rows = hashlib.sha256(), 0, 0

    def write(self, data):
        written = self._file.write(data)
        if written != len(data):
            raise OSError("incomplete segment write")
        self._sha.update(data)
        self.bytes += len(data)
        self.rows += data.count(b"\n")
        return written

    def flush(self):
        self._file.flush()

    def fileno(self):
        return self._file.fileno()

    def close(self):
        """fsync and close; returns the file's SHA-256."""
        if self._file is not None:
            self._file.flush()
            os.fsync(self._file.fileno())
            self._file.close()
            self._file = None
        return self._sha.hexdigest()


class SegmentedFrames:
    """File-like frame output for drain_frames; rotates only when sealed.

    Each row is one CausalFrame line; its receipt sequence and prefix_sha256 give the
    segment's first/last numbers and chain tail. Writing past HARD_FACTOR x the target
    fails closed (the drain then fails the session, as the single-file capacity does).
    """

    def __init__(self, directory, policy):
        self.directory, self.policy = Path(directory), validate_segment_policy(policy)
        self.index, self.total, self.next, self.tail = 0, 0, 1, ZERO
        self._open()

    def _open(self):
        self.current, self.first = SegmentFile(self.directory / segment_names(self.index)[0]), self.next

    def write(self, row):
        frame = json.loads(row)
        _require(frame["receipt"]["sequence"] == self.next, "segmented frames out of sequence")
        if (self.current.rows + 1 > HARD_FACTOR * self.policy["max_frames"]
                or self.current.bytes + len(row) > HARD_FACTOR * self.policy["max_bytes"]):
            raise OSError("EVIDENCE_SEGMENT_CAPACITY_EXCEEDED")
        written = self.current.write(row)
        self.total += len(row)
        self.next, self.tail = self.next + 1, frame["prefix_sha256"]
        return written

    def flush(self):
        self.current.flush()

    def tell(self):
        return self.total

    def due(self):
        return self.current.rows >= self.policy["max_frames"] or self.current.bytes >= self.policy["max_bytes"]

    def close_segment(self):
        """Close segment `index` (fsync) and open the next one; returns its sealed description."""
        current, name = self.current, segment_names(self.index)[0]
        sha = current.close()
        sealed = dict(name=name, sha256=sha, bytes=current.bytes, rows=current.rows, first=self.first,
                      last=self.first + current.rows - 1, tail_sha256=self.tail)
        self.index += 1
        self._open()
        return sealed

    def close(self):
        return self.current.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def write_manifest(directory, payload):
    """segment-k.manifest.json, atomically: temporary file, fsync, rename (and directory fsync where supported)."""
    path = Path(directory) / segment_names(payload["index"])[2]
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(manifest_bytes(payload))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    if os.name != "nt":  # Windows cannot open a directory for fsync; the rename itself is atomic there
        handle = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    return path


@dataclass
class EvidenceSegments:
    """Seals frames and evidence segments together, through the owner, between cycles.

    due(local_ms): a target of the policy (frames, bytes or local time A0) is reached.
    seal(owner): when the owner is ready (otherwise None: the next boundary retries), close
    both files, prepare the payload, write the manifest, commit the control record, then
    continue in the next segment. Once the files are closed every failure is terminal: the
    owner quarantines the session and the closed segment stays unsealed, never qualified.
    """
    directory: Path
    policy: dict
    frames: object
    evidence: object
    opened_ms: int | None = None
    sealed: int = 0
    started_ms: int | None = None

    def written_bytes(self):
        return self.frames.total + self.evidence.total_bytes()

    def budget_exceeded(self, local_ms, *, declared_end_ms, budget_bytes):
        """S7: the evidence written so far plus its projection to the declared end exceed the budget.

        The projection uses the measured rate since the first cycle; the caller then closes the
        openings and drains. Nothing is ever deleted to make room.
        """
        if self.started_ms is None:
            self.started_ms = local_ms
        written, elapsed = self.written_bytes(), max(1, local_ms - self.started_ms)
        projected = written + written * max(0, declared_end_ms - local_ms) // elapsed
        return projected > budget_bytes

    def due(self, local_ms):
        if self.opened_ms is None:
            self.opened_ms = local_ms
        if self.started_ms is None:
            self.started_ms = local_ms
        return (self.frames.due() or self.evidence.due()
                or local_ms - self.opened_ms >= self.policy["max_seconds"] * 1000)

    def seal(self, owner, local_ms):
        if not owner.evidence_seal_ready():
            return None
        frames, evidence = self.frames.close_segment(), self.evidence.close_segment()
        payload = owner.prepare_evidence_seal(frames=frames, evidence=evidence)
        write_manifest(self.directory, payload)
        record = owner.commit_evidence_seal(payload)
        self.opened_ms, self.sealed = local_ms, self.sealed + 1
        return record
