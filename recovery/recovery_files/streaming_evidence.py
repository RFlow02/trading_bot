"""D-LR-10: bounded streaming verification of Multi-Epoch trial evidence.

verify_epoch_trial_evidence_streaming returns what epoch_trial.verify_epoch_trial_evidence
returns (status, problems, counts, Clock state) without materializing the evidence, the
journal or the capture. Rows, records and frames are read from disk in order, more than
once; every index the one-shot verifier keeps in a dict lives in a private SQLite work file
deleted afterwards. The journal history is re-derived with the bounded cursor of the D-LR-9
streaming replay. The native Paper replay keeps its own PaperExchange, exactly as the
one-shot replay (and the live session) does.

Memory: one row, one cycle, a bounded cache of re-decoded frames, the work file's page cache
and the replay's exchange; nothing grows with frames, rows or journal records. Inputs may be
segments: the concatenation of evidence_paths (frames_paths), in order, is the evidence
(capture) file, and each segment ends on a line.

Equivalence (D-LR-10 S2): the same verdict and the same problems as the one-shot verifier
for every capture within the one-shot capacity. For malformed rows or records (several at
once, or values of an unexpected type) this verifier may report a different first problem,
and it is never more permissive: it refuses where the one-shot verifier refuses. Beyond
CAPTURE_MAX_* the one-shot verifier refuses by construction and this one is the reference.
"""
from common.instrument import ETH_USDT
from collections import OrderedDict
import lzma
import shutil
from dataclasses import asdict
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import pickle
import sqlite3
import tempfile

from integration.integration_files.epoch_clock import chain_step
from market_data.market_files.trade_id_store import identity_text
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (AggressiveTradeEvent, BookLevelUpdate, PaperEventType,
                                                       PlaceArrivalPolicy)
from recovery.recovery_files.durable_journal import (fetch_record, index_lookup, iter_checked, iter_checked_from,
                                                     read_only_journal_uri, schema_version)
from recovery.recovery_files.epoch_journal import ClockCursor, TRANSITION
from recovery.recovery_files.execution_evidence import (genesis_instrument, 
    ACTIVE, DIAGNOSTICS_SCHEMA_V3, DIAGNOSTICS_SCHEMAS, MAX_ORDERS, MAX_UNMODELED, CaptureFrames, _event_metadata,
    _float, _response, digest, inputs_digest, opportunity_view, order_view, orders_chain_start, orders_chain_step,
    orders_delta, orders_digest, replay_result, verified_frame_events)
from recovery.recovery_files.journal_index import INDEXED_SCHEMA_VERSIONS
from recovery.recovery_files.state_bridge import _genesis, _history, _require, cycle_identity_check
from recovery.recovery_files.streaming_replay import _Window
from recovery.recovery_files.trial_evidence import CYCLE_FIELDS, GENESIS_SHA, TrialEvidenceError, _line

SCHEMA = "STARK_TRIAL_EVIDENCE_V2"
START, PREPARED, FEEDBACK, CHECKPOINT = ("RECOVERY_CYCLE_STARTED", "OMS_PREPARED_BATCH", "PAPER_FEEDBACK_OBSERVED",
                                         "RECOVERY_STATE_CHECKPOINT")
FRAME_CACHE = 4096  # re-decoded frames kept; a cycle reads a few recent ones
_WORK = """
CREATE TABLE frame(number INTEGER PRIMARY KEY, file INTEGER NOT NULL, offset INTEGER NOT NULL,
                   length INTEGER NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE event(position INTEGER PRIMARY KEY, number INTEGER NOT NULL, item INTEGER NOT NULL,
                   exchange_ms NOT NULL, receipt_sequence NOT NULL, available_ns NOT NULL, digest TEXT NOT NULL);
CREATE TABLE trade_identity(trade_id TEXT PRIMARY KEY, content TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE row_at(cycle_id TEXT PRIMARY KEY, file INTEGER NOT NULL, offset INTEGER NOT NULL,
                    length INTEGER NOT NULL, proof BLOB NOT NULL);
CREATE TABLE covered(n INTEGER PRIMARY KEY, cycle_id TEXT NOT NULL);
CREATE TABLE evidence_cycle(cycle_id TEXT PRIMARY KEY) WITHOUT ROWID;
CREATE TABLE journal_cycle(cycle_id TEXT NOT NULL, event_type TEXT NOT NULL, sequence INTEGER NOT NULL,
                           raw TEXT, PRIMARY KEY(cycle_id, event_type)) WITHOUT ROWID;
CREATE TABLE keyed(kind TEXT NOT NULL, key TEXT NOT NULL, sequence INTEGER NOT NULL, PRIMARY KEY(kind, key));
CREATE TABLE lifecycle(client TEXT NOT NULL, kind TEXT NOT NULL, at_ms NOT NULL, PRIMARY KEY(client, kind)) WITHOUT ROWID;
CREATE TABLE replayed(cycle_id TEXT PRIMARY KEY, value BLOB NOT NULL);  -- rowid: replay order
CREATE TABLE member(kind TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY(kind, key)) WITHOUT ROWID;
CREATE TABLE clock_point(sequence INTEGER PRIMARY KEY, state BLOB NOT NULL);
"""
_INDEXES = """
CREATE INDEX event_by_time ON event(exchange_ms);
CREATE INDEX event_by_digest ON event(digest);
CREATE INDEX lifecycle_arrival ON lifecycle(kind, at_ms);
CREATE INDEX journal_cycle_raw ON journal_cycle(event_type, raw);
"""


def _key(value):
    """The dict-key identity of a JSON value: hashable as the one-shot dict requires, exact as text."""
    hash(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


class _Work:
    """Private scratch database: indexes only, deleted on close; never evidence, never durable."""

    def __init__(self, directory):
        handle, self.path = tempfile.mkstemp(prefix="stark-streaming-evidence-", suffix=".sqlite3", dir=directory)
        os.close(handle)
        self.db = sqlite3.connect(self.path, isolation_level=None)
        for pragma in ("journal_mode = OFF", "synchronous = OFF", "temp_store = FILE", "cache_size = -65536"):
            self.db.execute("PRAGMA " + pragma)
        self.db.executescript(_WORK + _INDEXES)
        self.db.execute("BEGIN")

    def plain(self, path, limit=4):
        """A seekable copy of an archived file for random access: decompressed into the work area (bounded LRU)."""
        path = Path(path)
        if path.suffix != ".xz":
            return path
        cache = self.__dict__.setdefault("_plain", OrderedDict())
        copy = cache.get(path)
        if copy is None:
            copy = Path(self.path + f".plain{len(cache)}-{abs(hash(str(path)))}")
            with lzma.open(path, "rb") as source, copy.open("wb") as target:
                shutil.copyfileobj(source, target, 1 << 20)
            cache[path] = copy
            while len(cache) > limit:
                _, old = cache.popitem(last=False)
                old.unlink(missing_ok=True)
        else:
            cache.move_to_end(path)
        return copy

    def one(self, sql, arguments=()):
        return self.db.execute(sql, arguments).fetchone()

    def put(self, sql, arguments):
        self.db.execute(sql, arguments)

    def member(self, kind, key):
        return self.one("SELECT 1 FROM member WHERE kind=? AND key=?", (kind, _key(key))) is not None

    def add(self, kind, key):
        self.db.execute("INSERT OR IGNORE INTO member VALUES (?, ?)", (kind, _key(key)))

    def close(self):
        db, self.db = getattr(self, "db", None), None
        if db is not None:
            db.close()
        for copy in self.__dict__.get("_plain", {}).values():
            copy.unlink(missing_ok=True)
        try:
            os.unlink(self.path)
        except OSError:
            pass


class _StoredIdentities:
    """CaptureFrames' trade-identity map in the work file; canonical text equality (A4 identity_text)."""

    def __init__(self, work):
        self.work = work

    def get(self, key):
        row = self.work.one("SELECT content FROM trade_identity WHERE trade_id=?", (_key(key),))
        return None if row is None else row[0]

    def same(self, stored, content):
        return stored == identity_text(content)

    def put(self, key, content):
        self.work.put("INSERT INTO trade_identity VALUES (?, ?)", (_key(key), identity_text(content)))


def _closed(files, start, tail=GENESIS_SHA):
    """Per-file statistics as a seal states them: numbers continue over files, an empty file keeps the tail."""
    result, running = [], start
    for stats in files:
        tail = stats["tail_sha256"] if stats["rows"] else tail
        result.append(dict(sha256=stats["sha256"].hexdigest(), bytes=stats["bytes"], rows=stats["rows"], first=running,
                           last=running + stats["rows"] - 1, tail_sha256=tail))
        running += stats["rows"]
    return result


def _open(path):
    """A segment file, or its lossless .xz archive (D-LR-10) read back transparently."""
    path = Path(path)
    return lzma.open(path, "rb") if path.suffix == ".xz" else path.open("rb")


def _lines(paths):
    """(file, offset, line) over the concatenated files; offsets are in the original (decompressed) bytes."""
    for index, path in enumerate(paths):
        with _open(path) as stream:
            offset = 0
            for line in stream:
                yield index, offset, line
                offset += len(line)


class _Rows:
    """Evidence rows from disk; every pass re-checks the chain and must end on the same tail."""

    def __init__(self, paths, work=None):
        self.paths, self.tail, self.count, self.last, self.files = list(paths), None, 0, None, None
        self.work = work

    def __iter__(self):
        previous, number, last = GENESIS_SHA, 0, None
        files = [dict(sha256=hashlib.sha256(), bytes=0, rows=0, tail_sha256=GENESIS_SHA) for _ in self.paths]
        for index, offset, raw in _lines(self.paths):
            if not raw.endswith(b"\n"):
                raise TrialEvidenceError(f"row {number} is truncated")
            row = json.loads(raw[:-1])
            if (row.get("schema") != SCHEMA or row.get("sequence") != number or row.get("previous_sha256") != previous
                    or _line(row).encode("utf-8") != raw[:-1]):
                raise TrialEvidenceError(f"row {number} breaks the evidence chain")
            previous, last = hashlib.sha256(raw[:-1]).hexdigest(), row
            if self.files is None:
                stats = files[index]
                stats["sha256"].update(raw)
                stats["bytes"] += len(raw)
                stats["rows"] += 1
                stats["tail_sha256"] = previous
            yield index, offset, len(raw), row
            number += 1
        if self.tail is None:
            self.tail, self.count, self.last = previous, number, last
            self.files = _closed(files, 0)
        elif (previous, number) != (self.tail, self.count):
            raise TrialEvidenceError("evidence changed during verification")

    def payloads(self, kind):
        return (row["payload"] for _, _, _, row in self if row["kind"] == kind)

    def read(self, file, offset, length):
        path = self.paths[file] if self.work is None else self.work.plain(self.paths[file])
        with Path(path).open("rb") as stream:
            stream.seek(offset)
            raw = stream.read(length)
        row = json.loads(raw[:-1])
        if not raw.endswith(b"\n") or _line(row).encode("utf-8") != raw[:-1]:
            raise TrialEvidenceError("evidence changed during verification")
        return row


class _Capture:
    """The verified capture: an event index in the work file plus a bounded cache of re-decoded frames."""

    def __init__(self, paths, work, instrument=ETH_USDT):
        self.instrument = instrument
        self.paths, self.work, self.cache, self.indexed = list(paths), work, OrderedDict(), False
        self._frames, self.number, self.events, self.tail, self.files = None, 0, 0, GENESIS_SHA, []

    def index(self):
        """captured_events' complete verification, frame by frame; the events go to the index."""
        paths, self.paths = self.paths, []
        self.extend(paths)
        self.indexed = True

    def extend(self, paths):
        """Verify and index further capture files, continuing numbers, chain and trade identities (segments)."""
        if self._frames is None:
            self._frames = CaptureFrames(identity=_StoredIdentities(self.work), instrument=self.instrument)
        frames, number, position, db = self._frames, self.number, self.events, self.work.db
        base, paths = len(self.paths), list(paths)
        self.paths += paths
        files = [dict(sha256=hashlib.sha256(), bytes=0, rows=0, tail_sha256=GENESIS_SHA) for _ in paths]
        start, tail = number + 1, frames.previous
        for local, offset, line in _lines(paths):
            file = base + local
            number += 1
            stats = files[local]
            stats["sha256"].update(line)
            stats["bytes"] += len(line)
            stats["rows"] += 1
            # captured_events splits on \n, \r\n and a lone \r; a lone \r leaves a piece without \n.
            if not line.endswith(b"\n") or b"\r" in line.replace(b"\r\n", b""):
                raise ValueError("capture truncated or capacity exceeded")
            events = frames.frame(number, line)
            db.execute("INSERT INTO frame VALUES (?, ?, ?, ?, ?)", (number, file, offset, len(line),
                                                                    hashlib.sha256(line).hexdigest()))
            for item_index, item in enumerate(events):
                db.execute("INSERT INTO event VALUES (?, ?, ?, ?, ?, ?, ?)", (
                    position, number, item_index, item.event.exchange_timestamp_ms, item.provenance.receipt_sequence,
                    item.available.monotonic_after_ns, inputs_digest((item,))))
                position += 1
            stats["tail_sha256"] = frames.previous
        self.files += _closed(files, start, tail)
        self.tail, self.events, self.number = frames.previous, position, number

    def frame(self, number):
        events = self.cache.get(number)
        if events is None:
            file, offset, length, sha = self.work.one("SELECT file, offset, length, sha256 FROM frame WHERE number=?",
                                                      (number,))
            with self.work.plain(self.paths[file]).open("rb") as stream:
                stream.seek(offset)
                line = stream.read(length)
            if hashlib.sha256(line).hexdigest() != sha:
                raise ValueError("capture changed during verification")
            events = self.cache[number] = verified_frame_events(number, line, self.instrument)
            if len(self.cache) > FRAME_CACHE:
                self.cache.popitem(last=False)
        else:
            self.cache.move_to_end(number)
        return events

    def get(self, input_sha256):
        """by_digest.get of the one-shot verifier: the last event with this digest, or None."""
        row = self.work.one("SELECT number, item FROM event WHERE digest=? ORDER BY position DESC LIMIT 1",
                            (input_sha256,))
        return None if row is None else self.frame(row[0])[row[1]]

    def admitted(self, previous, target, first_sequence, start):
        """execution_evidence.admitted_inputs over the indexed capture: the same filter, in capture order."""
        rows = self.work.db.execute(
            "SELECT number, item FROM event WHERE exchange_ms > ? AND exchange_ms <= ? AND receipt_sequence >= ? "
            "AND available_ns <= ? ORDER BY position",
            (previous, target, first_sequence, start["decision_clock"]["monotonic_before_ns"])).fetchall()
        return tuple(self.frame(number)[item] for number, item in rows)


class _Journal:
    """Read-only journal: one checked pass builds the indexes; records are re-fetched by sequence."""

    def __init__(self, path, work, *, scan=True):
        self.connection = sqlite3.connect(read_only_journal_uri(path), uri=True)
        self.work, self.records, self.genesis, self.transitions = work, 0, None, OrderedDict()
        if scan:
            for record in iter_checked(self.connection):  # the checks of DurableJournal._read_checked
                self.index_record(record)

    def index_record(self, record):
        """Index one validated record (in sequence order): cycle bindings and barriers."""
        self.records += 1
        if self.genesis is None:
            self.genesis = record
        payload = json.loads(record.payload_json)
        cycle_id = payload.get("cycle_id") or payload.get("decision_id") or payload.get("observing_cycle_id")
        if record.event_type == CHECKPOINT:
            cycle_id = record.record_id.rsplit(":checkpoint", 1)[0]
        if cycle_id:
            self.work.db.execute("INSERT INTO journal_cycle VALUES (?, ?, ?, ?) ON CONFLICT DO UPDATE SET sequence=excluded.sequence",
                                 (_key(cycle_id), record.event_type, record.sequence, cycle_id if type(cycle_id) is str else None))
        if record.event_type == TRANSITION:
            self.transitions[record.record_id] = record.sequence
        return payload

    def at(self, sequence):
        return fetch_record(self.connection, sequence)

    def bound(self, cycle_id, event_type):
        row = self.work.one("SELECT sequence FROM journal_cycle WHERE cycle_id=? AND event_type=?",
                            (_key(cycle_id), event_type))
        return None if row is None else self.at(row[0])

    def of_type(self, event_type):
        """Records of one type, in sequence order."""
        for (sequence,) in self.connection.execute(
                "SELECT sequence FROM journal_records WHERE event_type=? ORDER BY sequence", (event_type,)):
            yield self.at(sequence)

    def next_of_type(self, event_type, after):
        row = self.connection.execute("SELECT sequence FROM journal_records WHERE event_type=? AND sequence>? "
                                      "ORDER BY sequence LIMIT 1", (event_type, after)).fetchone()
        return None if row is None else self.at(row[0])

    def close(self):
        connection, self.connection = getattr(self, "connection", None), None
        if connection is not None:
            connection.close()


def verify_epoch_trial_evidence_streaming(evidence_paths, journal_path, *, verified_config, verified_genesis,
                                          expected_final_sha256, frames_paths, work_directory=None, digests=False,
                                          chain_points=()):
    """Bounded form of epoch_trial.verify_epoch_trial_evidence (same contract, same results).

    digests=True adds result["digests"]: the evidence tail, the capture tail and event count, and a
    chain over every natively replayed cycle (its unmodeled items and order views), so that two
    verifications (e.g. original files and their lossless archive) can be compared beyond the verdict.
    chain_points: replayed-cycle counts at which the chain is also reported (provisional cross-checks).
    """
    if isinstance(evidence_paths, (str, os.PathLike)):
        evidence_paths = [evidence_paths]
    if isinstance(frames_paths, (str, os.PathLike)):
        frames_paths = [frames_paths]
    work = journal = None
    try:
        work = _Work(work_directory)
        rows = _Rows(evidence_paths, work)
        for _ in rows:  # read_epoch_evidence: the whole chain first
            pass
        capture = _Capture(frames_paths, work, genesis_instrument(json.loads(verified_genesis.payload_json)))
        result = _verify(rows, journal_path, work, capture, expected_final_sha256)
        problems = result["problems"]
        if journal_path is None:
            raise TypeError("journal path required")
        journal = result.pop("_journal")
        cursor = _clock_cursor(journal, verified_genesis, verified_config)
        if cursor is None:
            raise TrialEvidenceError("V2 evidence requires the new journal contract")
        if not capture.indexed:
            capture.index()
        _epoch_checks(rows, journal, capture, cursor, problems, journal_path, verified_config, verified_genesis, work)
        if getattr(cursor, "segments", None) is not None:
            problems += _segment_problems(rows, capture, journal, evidence_paths, frames_paths)
        result.update(status="QUALIFIED_EVIDENCE" if not problems else "UNQUALIFIED", clock=cursor.state(),
                      clock_schema=SCHEMA)
        if digests:
            chain, points, wanted = GENESIS_SHA, {}, set(chain_points)
            for count, (cycle_id, value) in enumerate(work.db.execute("SELECT cycle_id, value FROM replayed ORDER BY rowid"), 1):
                chain = hashlib.sha256((chain + cycle_id + digest(pickle.loads(value))).encode("utf-8")).hexdigest()
                if count in wanted:
                    points[count] = chain
            result["digests"] = dict(evidence_tail=rows.tail, capture_tail=capture.tail, capture_events=capture.events,
                                     replayed_cycles=work.db.execute("SELECT COUNT(*) FROM replayed").fetchone()[0],
                                     replayed_chain=chain, **(dict(replayed_chain_at=points) if wanted else {}))
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        return dict(status="UNQUALIFIED", cycles=0, problems=[f"CLOCK_EVIDENCE_INVALID: {type(error).__name__}: {error}"])
    finally:
        if journal is not None:
            journal.close()
        if work is not None:
            work.close()


def _verify(rows, journal_path, work, capture, expected_final_sha256):
    """trial_evidence._verify_trial_evidence over streamed rows, records and frames."""
    problems, db = [], work.db
    final_sha256 = hashlib.sha256(_line(rows.last).encode("utf-8")).hexdigest() if rows.count else GENESIS_SHA
    if expected_final_sha256 is None:
        problems.append("EVIDENCE_TAIL_NOT_ANCHORED")
    elif expected_final_sha256 != final_sha256:
        problems.append("EVIDENCE_FINAL_HASH_DIFFERS")
    first_kind = last_kind = header = None
    for number, (_, _, _, row) in enumerate(rows):
        kind = row["kind"]
        if number == 0:
            first_kind, header = kind, row
        last_kind = kind
    if not rows.count or first_kind != "TRIAL_HEADER":
        problems.append("TRIAL_HEADER_MISSING")
    if not rows.count or last_kind != "TRIAL_END":
        problems.append("TRIAL_END_MISSING")
    declared = header["payload"].get("execution_diagnostics") if rows.count and first_kind == "TRIAL_HEADER" else None
    full = header["payload"].get("paper_orders_full_digest") if declared == DIAGNOSTICS_SCHEMA_V3 else None
    cycles = failed = 0
    first_cycle, all_recorded, full_differs, missing_cycle_id, failed_ids = None, True, False, None, []
    for file, offset, length, row in rows:
        if row["kind"] == "CYCLE":
            payload = row["payload"]
            cycles += 1
            first_cycle = payload if first_cycle is None else first_cycle
            missing = [name for name in CYCLE_FIELDS if payload.get(name) is None]
            if missing:
                problems.append(f"{payload.get('cycle_id')}: missing {','.join(missing)}")
            diagnostics = payload.get("execution_diagnostics")
            recorded = type(diagnostics) is dict and diagnostics.get("status") == "RECORDED"
            all_recorded &= recorded
            if recorded and type(full) is bool and ("paper_orders_sha256" in diagnostics) != full:
                full_differs = True
            if "cycle_id" not in payload:
                missing_cycle_id = missing_cycle_id or KeyError("cycle_id")
                continue
            cycle_id = payload["cycle_id"]
            if type(cycle_id) is not str:
                raise TypeError("cycle identifiers must be text")
            db.execute("INSERT INTO covered(cycle_id) VALUES (?)", (cycle_id,))
            db.execute("INSERT OR IGNORE INTO evidence_cycle VALUES (?)", (cycle_id,))
            proof = (type(diagnostics) is dict, diagnostics.get("schema") if type(diagnostics) is dict else None,
                     diagnostics.get("capture_first_sequence") if type(diagnostics) is dict else None)
            db.execute("INSERT INTO row_at VALUES (?, ?, ?, ?, ?) ON CONFLICT DO UPDATE SET file=excluded.file, "
                       "offset=excluded.offset, length=excluded.length, proof=excluded.proof",
                       (cycle_id, file, offset, length, pickle.dumps(proof)))
        elif row["kind"] == "CYCLE_FAILED":
            row["payload"]
            failed += 1
            failed_ids.append(row["payload"].get("cycle_id"))  # a failed attempt ends the trial: at most one
    if journal_path is None:
        problems.append("JOURNAL_NOT_SUPPLIED")
        return dict(status="UNQUALIFIED", problems=problems, cycles=cycles)
    journal = _Journal(journal_path, work)
    try:
        started = db.execute("SELECT COUNT(*), COUNT(raw) FROM journal_cycle WHERE event_type=?", (START,)).fetchone()
        if started[0] != started[1]:
            raise TypeError("cycle identifiers must be text")  # the one-shot sorted() needs comparable IDs
        started = started[0]
        if missing_cycle_id is not None:
            raise missing_cycle_id
        for cycle_id in failed_ids:
            if type(cycle_id) is str and db.execute("SELECT 1 FROM journal_cycle WHERE event_type=? AND raw=?",
                                                    (START, cycle_id)).fetchone() is not None:
                db.execute("INSERT INTO covered(cycle_id) VALUES (?)", (cycle_id,))
        covered = db.execute("SELECT COUNT(*) FROM covered").fetchone()[0]
        # sorted(covered) != started as two ordered streams (BINARY collation is code point order).
        mismatch = covered != started or any(a != b for (a,), (b,) in zip(
            db.execute("SELECT cycle_id FROM covered ORDER BY cycle_id"),
            db.execute("SELECT raw FROM journal_cycle WHERE event_type=? ORDER BY raw", (START,))))
        if mismatch:
            problems.append(f"JOURNAL_CYCLES_NOT_COVERED: journal={started} evidence={covered}")
        problems += _binding_problems(rows, journal)
        diagnostics = "NOT_RECORDED" if declared is None else declared
        if declared is not None:
            problems += _diagnostic_problems(declared, rows, journal, work)
            if declared == DIAGNOSTICS_SCHEMA_V3:
                if type(full) is not bool:
                    problems.append("V3_FULL_DIGEST_DECLARATION_MISSING")
                elif full_differs:
                    problems.append("V3_FULL_DIGEST_DIFFERS_FROM_DECLARATION")
            if cycles:
                if declared not in DIAGNOSTICS_SCHEMAS:
                    problems.append("INSUFFICIENT_EVIDENCE: complete semantic proof not recorded by this schema")
                elif all_recorded:
                    capture.index()
                    step = float(first_cycle["execution_diagnostics"]["amount_step"])
                    replayed = _native_replay(journal, capture, rows, step, expected_final_sha256, work,
                                              symbol=capture.instrument.symbol)
                    problems += replayed["mismatches"] if replayed["status"] == "NOT_FAITHFUL" else []
                    problems += _replay_problems(rows, work)
                    if replayed["status"] == "INSUFFICIENT_EVIDENCE":
                        problems += [m for m in replayed["mismatches"] if "complete semantic input/state proof" in m
                                     and _names_evidence_cycle(m, work)]
        return dict(status="QUALIFIED_EVIDENCE" if not problems else "UNQUALIFIED", problems=problems,
                    diagnostics=diagnostics, diagnostic_scope="COMPLETED_CYCLES" if declared is not None else "NOT_RECORDED",
                    final_sha256=final_sha256, cycles=cycles, failed_cycles=failed, rows=rows.count,
                    journal_records=journal.records, journal_cycles=started, _journal=journal)
    except BaseException:
        journal.close()
        raise


def _names_evidence_cycle(message, work):
    """any(message.startswith(p["cycle_id"] + ":") for p in cycles), by exact prefix lookups."""
    index = message.find(":")
    while index >= 0:
        if work.one("SELECT 1 FROM evidence_cycle WHERE cycle_id=?", (message[:index],)) is not None:
            return True
        index = message.find(":", index + 1)
    return False


def _binding_problems(rows, journal):
    problems = []
    for payload in rows.payloads("CYCLE"):
        bound = {kind: journal.bound(payload["cycle_id"], kind) for kind in (START, PREPARED, FEEDBACK, CHECKPOINT)}
        if not all(bound.values()):
            problems.append(payload["cycle_id"] + ": journal records incomplete")
            continue
        start = json.loads(bound[START].payload_json)
        prepared = json.loads(bound[PREPARED].payload_json)
        if (start["decision_clock"] != payload["decision"] or start["target_exchange_ms"] != payload["target_frontier_ms"]
                or start["previous_frontier_ms"] != payload["previous_frontier_ms"]):
            problems.append(payload["cycle_id"] + ": decision or frontier differs from START")
        intents = [(c["command_type"], c["order"]["client_order_id"]) for c in prepared["commands"]]
        if intents != [tuple(value[:2]) for value in payload["intents"]]:
            problems.append(payload["cycle_id"] + ": intents differ from PREPARED")
        if prepared["risk"]["decision"]["action"] != payload["risk"]["action"]:
            problems.append(payload["cycle_id"] + ": Risk action differs from PREPARED")
    return problems


def _diagnostic_problems(schema, rows, journal, work, state=None):
    """trial_evidence._diagnostic_problems; the placed and seen sets live in the work file.

    state carries the unmodeled counter across calls (provisional verification, one segment per call).
    """
    state = dict(expected=0) if state is None else state
    problems, expected = [], state["expected"]
    for payload in rows.payloads("CYCLE"):
        cycle_id = payload["cycle_id"]
        for value in payload["intents"]:
            if value[0] == "PLACE":
                work.add("placed", value[1])
        value = payload.get("execution_diagnostics")
        if type(value) is not dict or value.get("schema") != schema or value.get("status") != "RECORDED":
            problems.append(f"{cycle_id}: EXECUTION_DIAGNOSTICS_INCOMPLETE "
                            f"{None if type(value) is not dict else value.get('status')}")
            continue
        unmodeled = value["unmodeled"]
        recorded = unmodeled["recorded"]
        if type(recorded) is not list or len(recorded) > MAX_UNMODELED or any(
                type(unmodeled[name]) is not int or unmodeled[name] < 0 for name in ("first_index", "total", "truncated")):
            problems.append(f"{cycle_id}: UNMODELED_COUNTER_OR_CAPACITY_INVALID")
            continue
        aggregate = Decimal(unmodeled["truncated_available_quantity"])
        if not aggregate.is_finite() or aggregate < 0 or (unmodeled["truncated"] == 0 and aggregate != 0):
            problems.append(f"{cycle_id}: UNMODELED_AGGREGATE_INVALID")
        if (unmodeled["first_index"] != expected or [r["index"] for r in recorded] != list(
                range(expected, expected + len(recorded))) or unmodeled["total"] != expected + len(recorded) + unmodeled["truncated"]):
            problems.append(f"{cycle_id}: UNMODELED_SEQUENCE_NOT_CONTIGUOUS")
        expected = unmodeled["total"]
        feedback = journal.bound(cycle_id, FEEDBACK)
        processed = set() if feedback is None else {
            (e["trade_id"], e["market_exchange_timestamp_ms"]) for e in json.loads(feedback.payload_json)["processed_event_metadata"]
            if e["event_type"] == "MARKET_TRADE"}
        decision = payload["decision"]["monotonic_before_ns"]
        for item in recorded:
            trade, order = item["trade"], item["order"]
            identity = (item["client_order_id"], trade["trade_id"], trade["exchange_timestamp_ms"])
            if work.member("opportunity", identity):
                problems.append(f"{cycle_id}: UNMODELED_DUPLICATE_OPPORTUNITY")
            work.add("opportunity", identity)
            if any(type(item[name]) is not dict for name in ("trade", "order", "received", "available", "provenance")):
                problems.append(f"{cycle_id}: EXECUTION_DIAGNOSTICS_INCOMPLETE")
                continue
            quantity, volume = Decimal(trade["quantity"]), Decimal(item["available_quantity"])
            if not quantity.is_finite() or not volume.is_finite() or quantity <= 0:
                problems.append(f"{cycle_id}: UNMODELED_VOLUME_INVALID")
                continue
            reasons = [name for name, bad in (
                ("NOT_A_FILL", item["certified_fill"] is not False or item["reason"] != "unknown_queue"
                 or item["queue_at_trade"] != "UNKNOWN"),
                ("ORDER_NOT_PLACED", not work.member("placed", item["client_order_id"])
                 or order["client_order_id"] != item["client_order_id"]),
                ("TRADE_NOT_PROCESSED_IN_CYCLE", (trade["trade_id"], trade["exchange_timestamp_ms"]) not in processed),
                ("OUTSIDE_FRONTIER", not payload["previous_frontier_ms"] < trade["exchange_timestamp_ms"] <= payload["target_frontier_ms"]),
                ("BEFORE_ORDER_ARRIVAL", order["arrival_at_ms"] is None or trade["exchange_timestamp_ms"] < order["arrival_at_ms"]),
                ("NOT_AVAILABLE_AT_DECISION", item["available"] is None or item["available"]["monotonic_after_ns"] > decision),
                ("VOLUME_EXCEEDS_TRADE", Decimal(item["available_quantity"]) > Decimal(trade["quantity"])
                 or Decimal(item["available_quantity"]) <= 0)) if bad]
            if reasons:
                problems.append(f"{cycle_id}: unmodeled {item['index']} {','.join(reasons)}")
    state["expected"] = expected
    return problems


def _replay_problems(rows, work):
    """The per-cycle comparison of _verify_trial_evidence with the replayed cycles in the work file."""
    problems = []
    for p in rows.payloads("CYCLE"):
        stored = work.one("SELECT value FROM replayed WHERE cycle_id=?", (p["cycle_id"],))
        if stored is None:
            problems.append(p["cycle_id"] + ": INSUFFICIENT_EVIDENCE: native cycle not reproduced")
            continue
        expected = pickle.loads(stored[0])
        d, items = p["execution_diagnostics"], expected["items"]
        u = d["unmodeled"]
        if (u["first_index"] != expected["first_index"] or u["total"] != expected["total"]
                or digest(u["recorded"]) != digest(items[:MAX_UNMODELED])):
            problems.append(p["cycle_id"] + ": OPPORTUNITY_SEMANTICS_DIFFER_FROM_NATIVE_PAPER")
        rest = items[MAX_UNMODELED:]
        volume = sum((Decimal(i["available_quantity"]) for i in rest), Decimal(0))
        if u["truncated"] != len(rest) or Decimal(u["truncated_available_quantity"]) != volume:
            problems.append(p["cycle_id"] + ": TRUNCATED_AGGREGATE_DIFFERS_FROM_NATIVE_PAPER")
        if digest(d["orders"]) != digest(expected["orders"]) or d["orders_truncated"] != expected["orders_truncated"]:
            problems.append(p["cycle_id"] + ": ORDER_DIAGNOSTICS_DIFFER_FROM_NATIVE_PAPER")
    return problems


def _native_replay(journal, capture, rows, amount_step, expected_final_sha256, work, symbol="ETH/USDT"):
    """execution_evidence.native_replay with the journal, the capture and the proof read from disk.

    The replayed cycles go to the work file (cleared when the replay is invalid, as the one-shot
    result then carries none); queue_at_arrival and the unmodeled list are not needed by the verifier.
    """
    db = work.db
    try:
        first_start = next(journal.of_type(START), None)
        if first_start is None:
            return replay_result("NO_CYCLES")
        if expected_final_sha256 is not None and rows.tail != expected_final_sha256:
            raise ValueError("semantic proof tail differs")
        for kind, event_type, name in (("prepared", PREPARED, "decision_id"), ("feedback", FEEDBACK, "observing_cycle_id")):
            for record in journal.of_type(event_type):
                db.execute("INSERT INTO keyed VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET sequence=excluded.sequence",
                           (kind, _key(json.loads(record.payload_json)[name]), record.sequence))
        firsts = lambda: (s for is_dict, schema, s in (pickle.loads(p) for (p,) in db.execute(
            "SELECT proof FROM row_at ORDER BY rowid")) if is_dict and schema in DIAGNOSTICS_SCHEMAS and s is not None)
        chained = any(is_dict and schema == DIAGNOSTICS_SCHEMA_V3 for is_dict, schema, _ in (
            pickle.loads(p) for (p,) in db.execute("SELECT proof FROM row_at ORDER BY rowid")))
        first_sequence = min(firsts(), default=1)
        if any(type(v) is not int or v < 1 or v != first_sequence for v in firsts()):
            return replay_result("NOT_FAITHFUL", ["CAPTURE_SCOPE_CHANGED"])
        replayer = _NativeCycles(json.loads(journal.genesis.payload_json), json.loads(first_start.payload_json),
                                 amount_step, chained, first_sequence, capture, work, symbol=symbol)
        for (sequence,) in db.execute("SELECT sequence FROM keyed WHERE kind='feedback' ORDER BY rowid").fetchall():
            _add_lifecycle(work, json.loads(journal.at(sequence).payload_json))

        def keyed(kind, key):
            return json.loads(journal.at(work.one("SELECT sequence FROM keyed WHERE kind=? AND key=?",
                                                  (kind, _key(key)))[0]).payload_json)
        mismatches, missing = [], []
        if expected_final_sha256 is None:
            missing.append("SEMANTIC_PROOF_NOT_ANCHORED")
        for record in journal.of_type(START):
            start = json.loads(record.payload_json)
            key = start["cycle_id"]
            if not _known(work, "feedback", key) or not _known(work, "prepared", key):
                missing.append(key + ": incomplete journal cycle")
                break
            located = (lambda: work.one("SELECT file, offset, length FROM row_at WHERE cycle_id=?", (key,))
                       if type(key) is str else None)
            proof = lambda: (lambda at: None if at is None else rows.read(*at)["payload"].get("execution_diagnostics"))(located())
            if not replayer.cycle(start, proof, lambda: keyed("prepared", key), lambda: keyed("feedback", key),
                                  mismatches, missing):
                break
        status = "NOT_FAITHFUL" if mismatches else "INSUFFICIENT_EVIDENCE" if missing else "FAITHFUL"
        return dict(status=status, mismatches=mismatches + missing)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        db.execute("DELETE FROM replayed")
        return replay_result("NOT_FAITHFUL", [f"REPLAY_INVALID: {type(error).__name__}: {error}"])


def _known(work, kind, key):
    return work.one("SELECT 1 FROM keyed WHERE kind=? AND key=?", (kind, _key(key))) is not None


def _add_lifecycle(work, feedback):
    """The lifecycle times of one FEEDBACK (the one-shot verifier's lifecycle dict, last value wins)."""
    for e in feedback["processed_event_metadata"]:
        if e["client_order_id"]:
            at_ms = e["scheduled_at_ms"]
            if e["event_type"] == "PLACE_ARRIVAL" and type(at_ms) is not int:
                raise TypeError("journal PLACE_ARRIVAL time is not an integer")
            work.db.execute("INSERT INTO lifecycle VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET at_ms=excluded.at_ms",
                            (_key(e["client_order_id"]), e["event_type"], pickle.dumps(at_ms)
                             if e["event_type"] != "PLACE_ARRIVAL" else at_ms))


class _NativeCycles:
    """The per-cycle body of execution_evidence.native_replay, on its own PaperExchange.

    Shared by the final verification (every START of the journal) and the provisional one
    (the STARTs of each sealed segment, in order); the replayed cycles go to the work file.
    """

    def __init__(self, genesis, start0, amount_step, chained, first_sequence, capture, work, *, symbol="ETH/USDT"):
        self.amount_step, self.chained, self.first_sequence = amount_step, chained, first_sequence
        self.capture, self.work = capture, work
        self.exchange = PaperExchange(SimulatedClock(start0["previous_frontier_ms"]), EventQueue(),
            max_book_age_ms=1000, amount_steps={symbol: amount_step}, execution_session_id=genesis["session_id"],
            place_arrival_policy=PlaceArrivalPolicy(genesis['configuration'].get('place_arrival_policy',
                PlaceArrivalPolicy.HISTORICAL_REST.value)))
        if chained:
            self.exchange.enable_evidence_tracking()
            self.chain_hash, self.chain_index = orders_chain_start(genesis["session_id"]), 0
        self.seen, self.statuses = 0, {}

    def lifecycle(self, client, event):
        row = self.work.one("SELECT at_ms FROM lifecycle WHERE client=? AND kind=?", (_key(client), event))
        if row is None:
            raise KeyError((client, event))
        return row[0] if event == "PLACE_ARRIVAL" else pickle.loads(row[0])

    def cycle(self, start, proof, prepared_of, feedback_of, mismatches, missing):
        """Replay one START; appends to mismatches/missing in the one-shot order. False ends the replay."""
        exchange, work, db, amount_step = self.exchange, self.work, self.work.db, self.amount_step
        key, previous, target = start["cycle_id"], start["previous_frontier_ms"], start["target_exchange_ms"]
        if exchange.current_time_ms != previous or target <= previous:
            mismatches.append(key + ": frontier differs")
            return False
        admitted = self.capture.admitted(previous, target, self.first_sequence, start)
        d = proof()
        required = (("inputs_sha256", "paper_orders_chain_sha256", "paper_orders_delta_count")
                    if type(d) is dict and d.get("schema") == DIAGNOSTICS_SCHEMA_V3 else ("inputs_sha256", "paper_orders_sha256"))
        if type(d) is not dict or d.get("schema") not in DIAGNOSTICS_SCHEMAS or not all(
                name in d for name in required + ("capture_first_sequence", "base_latency")):
            missing.append(key + ": complete semantic input/state proof not recorded")
        elif inputs_digest(admitted) != d["inputs_sha256"]:
            mismatches.append(key + ": semantic input digest differs")
        if (type(d) is dict and d.get("schema") in DIAGNOSTICS_SCHEMAS
                and Decimal(d["amount_step"]) != Decimal(str(amount_step))):
            mismatches.append(key + ": declared amount grid differs")
        for item in admitted:
            e = item.event
            kind, field = ((PaperEventType.MARKET_TRADE, "trade") if type(e) is AggressiveTradeEvent else
                (PaperEventType.BOOK_UPDATE, "book_update") if type(e) is BookLevelUpdate else
                (PaperEventType.TOP_OF_BOOK_UPDATE, "top_of_book"))
            exchange.event_queue.schedule(e.exchange_timestamp_ms, kind, None, previous, **{field: e})
        prepared = prepared_of()
        for command in prepared["commands"]:
            client = command["order"]["client_order_id"]
            base = d.get("base_latency") if type(d) is dict and d.get("schema") in DIAGNOSTICS_SCHEMAS else None

            def latency(name, event):
                return base[name] + start["compensation_ms"] if base is not None else self.lifecycle(client, event) - previous
            if command["command_type"] == "PLACE":
                order = command["order"]
                exchange.submit_place(client, order["symbol"], order["side"], _float(order["price"]),
                    _float(order["original_quantity"]), latency("place_arrival_ms", "PLACE_ARRIVAL"),
                    latency("place_ack_ms", "ORDER_ACK"))
            else:
                exchange.submit_cancel(client, latency("cancel_arrival_ms", "CANCEL_ARRIVAL"),
                                       latency("cancel_effective_ms", "CANCEL_EFFECTIVE"))
        processed, responses = [], []
        stops = [t for (t,) in db.execute("SELECT DISTINCT at_ms FROM lifecycle WHERE kind='PLACE_ARRIVAL' "
                                          "AND at_ms > ? AND at_ms <= ? ORDER BY at_ms", (previous, target))]
        for stop in stops + [target]:
            result = exchange.advance_to(stop)
            processed.extend(result.processed_events)
            responses.extend(result.execution_responses)
        feedback = feedback_of()
        if digest([_event_metadata(e) for e in processed]) != digest(feedback["processed_event_metadata"]):
            mismatches.append(key + ": complete processed event metadata differs")
        if digest([_response(r) for r in responses]) != digest(feedback["execution_responses"]):
            mismatches.append(key + ": complete responses differ")
        orders = exchange.orders_snapshot()
        if type(d) is dict and "paper_orders_sha256" in d and orders_digest(orders) != d["paper_orders_sha256"]:
            mismatches.append(key + ": complete Paper order state differs")
        if self.chained:
            self.chain_index += 1
            texts, _ = orders_delta(exchange.drain_evidence_changes())
            self.chain_hash = orders_chain_step(self.chain_hash, self.chain_index, texts)
            if type(d) is dict and d.get("schema") == DIAGNOSTICS_SCHEMA_V3 and (
                    d.get("paper_orders_chain_sha256") != self.chain_hash or d.get("paper_orders_delta_count") != len(texts)):
                mismatches.append(key + ": Paper order delta chain differs")
        opportunities = exchange.unmodeled_fill_opportunities()
        seen = self.seen
        new = opportunities[seen:]
        by_identity = {id(i.event): i for i in admitted}
        by_order = {o.client_order_id: o for o in orders}
        items = [opportunity_view(n, u, by_order[u.client_order_id], by_identity.get(id(u.trade)))
                 for n, u in enumerate(new, start=seen)]
        changed = [o for o in orders if o.status.value in ACTIVE or self.statuses.get(o.client_order_id) != o.status.value]
        if type(key) is str:
            db.execute("INSERT INTO replayed VALUES (?, ?) ON CONFLICT DO UPDATE SET value=excluded.value",
                       (key, pickle.dumps(dict(items=items, orders=[order_view(o) for o in changed[:MAX_ORDERS]],
                                               orders_truncated=max(0, len(changed) - MAX_ORDERS), first_index=seen,
                                               total=len(opportunities)))))
        self.statuses = {o.client_order_id: o.status.value for o in orders}
        self.seen = len(opportunities)
        return True


def _clock_cursor(journal, reference, config):
    """state_bridge._history over the whole journal, as the one-shot verifier calls it, in the bounded
    windowed form of the D-LR-9 streaming replay (same state machine; history never materialized)."""
    connection = journal.connection

    def lookup(kind, key, latest=True, before=None):
        return index_lookup(connection, kind, key, latest=latest, before=before)
    first = journal.genesis
    window = _Window(first)
    _genesis(window, reference, config)
    cursor = {"cycle_unique": cycle_identity_check(lookup)} if schema_version(connection) in INDEXED_SCHEMA_VERSIONS else {}

    def epoch_records(index):
        row = connection.execute("SELECT sequence FROM journal_records WHERE record_id=?",
                                 (f"{reference.session_id}:epoch:{index}",)).fetchone()
        _require(row is not None, "historical epoch record is absent")
        return fetch_record(connection, row[0]), fetch_record(connection, row[0] + 1)
    cursor["epoch_lookup"] = epoch_records

    def command_records(kind, client, before):
        row = index_lookup(connection, kind, client, before=before)
        if row is None:
            return None
        return (json.loads(fetch_record(connection, row[0] - 1).payload_json),
                json.loads(fetch_record(connection, row[0]).payload_json))
    cursor["command_lookup"] = command_records
    pending = False
    for record in iter_checked_from(connection, first.sequence):
        window.append(record)
        pending = True
        if record.event_type != CHECKPOINT:
            continue
        _history(window, reference, config, _cursor=cursor, _bounded=True)
        window.trim()
        pending = False
    if pending or window.count == 1:
        _history(window, reference, config, _cursor=cursor, _bounded=True)
    return cursor.get("clock")


def _segment_problems(rows, capture, journal, evidence_paths, frames_paths):
    """D-LR-10: every sealed segment's files match their EVIDENCE_SEGMENT_SEALED record and manifest.

    Sealed segments 0..S-1, then one open last segment S (anchored by the final evidence
    digest and the clean halt, as a single file is today); the files must be exactly these.
    """
    from recovery.recovery_files.evidence_segments import SEGMENT_SEALED, manifest_bytes, segment_names
    problems = []
    seals = [json.loads(record.payload_json) for record in journal.of_type(SEGMENT_SEALED)]
    count = len(seals) + 1
    names = ([Path(p).name.removesuffix(".xz") for p in frames_paths], [Path(p).name.removesuffix(".xz") for p in evidence_paths])
    if names != ([segment_names(k)[0] for k in range(count)], [segment_names(k)[1] for k in range(count)]):
        return [f"SEGMENT_FILES_DIFFER_FROM_SEALS: seals={len(seals)}"]
    keys = ("sha256", "bytes", "rows", "first", "last", "tail_sha256")
    for k, seal in enumerate(seals):
        for kind, observed in (("frames", capture.files[k]), ("evidence", rows.files[k])):
            if {key: observed[key] for key in keys} != {key: seal[kind][key] for key in keys}:
                problems.append(f"SEGMENT_{k}: {kind} file differs from its seal")
        manifest = Path(evidence_paths[k]).with_name(segment_names(k)[2])  # kept beside the file or its archive
        try:
            content = manifest.read_bytes()
        except OSError:
            content = None
        if content != manifest_bytes(seal) or hashlib.sha256(content).hexdigest() != seal["manifest_sha256"]:
            problems.append(f"SEGMENT_{k}: manifest missing or differs from its seal")
    return problems


def _epoch_checks(rows, journal, capture, cursor, problems, journal_path, verified_config, verified_genesis, work):
    """The Clock part of epoch_trial.verify_epoch_trial_evidence over streamed rows and records."""
    points = _ClockPoints(journal.genesis, work)
    for record in iter_checked_from(journal.connection, journal.genesis.sequence):
        points.record(record, problems)
    checker = _EpochRows(cursor, capture, journal, points, lambda: journal.records, journal_path, verified_config,
                         verified_genesis)
    for _, _, _, row in rows:
        checker.row(row, problems)
    checker.finish(problems)


class _ClockPoints:
    """The expected Clock authority at each journal sequence: the state changes at TRANSITION and START."""

    def __init__(self, genesis, work):
        self.db, self.transitions = work.db, OrderedDict()
        self.state = ClockCursor(genesis.session_id, json.loads(genesis.payload_json)['configuration']).state()
        self.db.execute("INSERT INTO clock_point VALUES (?, ?)", (genesis.sequence, pickle.dumps(self.state)))

    def record(self, record, problems):
        state = self.state
        if record.event_type == TRANSITION:
            payload = json.loads(record.payload_json)
            if set(payload['campaign']) != {'rows', 'anchor', 'selected_index', 'warmup', 'procedure'}:
                problems.append(record.record_id + ': FULL_ACQUISITION_PROCEDURE_NOT_RECORDED')
            state.update(active_index=payload['index'], active_epoch_id=payload['successor_epoch_id'],
                clock_chain=chain_step(state['clock_chain'], payload), transitions=state['transitions'] + 1,
                pending_barrier=dict(sequence=record.sequence, transition_id=record.record_id))
            self.transitions[record.record_id] = record.sequence
        elif record.event_type == START:
            state.update(cycles=state['cycles'] + 1, pending_barrier=None)
        else:
            return
        self.db.execute("INSERT INTO clock_point VALUES (?, ?)", (record.sequence, pickle.dumps(state)))

    def expected(self, sequence, records, root):
        if not 1 <= sequence <= records:
            return None
        point = self.db.execute("SELECT state FROM clock_point WHERE sequence<=? ORDER BY sequence DESC LIMIT 1",
                                (sequence,)).fetchone()
        return dict(pickle.loads(point[0]), clock_root=root, journal_sequence=sequence)


class _EpochRows:
    """The per-row Clock checks of the epoch verifier; last sequence and seen renewals carry across calls."""

    def __init__(self, cursor, capture, journal, points, records, journal_path, verified_config, verified_genesis):
        self.cursor, self.capture, self.journal, self.points, self.records = cursor, capture, journal, points, records
        self.journal_path, self.verified_config, self.verified_genesis = journal_path, verified_config, verified_genesis
        self.seen, self.last_sequence = [], 0

    def row(self, row, problems):
        from recovery.recovery_files.epoch_trial import _check_original_certificate
        cursor, capture, journal = self.cursor, self.capture, self.journal
        payload = row['payload']
        authority = payload['clock_authority']
        sequence = authority['journal_sequence']
        if (type(sequence) is not int or sequence < self.last_sequence
                or self.points.expected(sequence, self.records(), cursor.root) != authority):
            problems.append(f"row {row['sequence']}: CLOCK_AUTHORITY_DIFFERS_FROM_JOURNAL")
        self.last_sequence = sequence
        bindings = payload.get('event_clock_bindings', [])
        if row['kind'] == 'CYCLE':
            if len(bindings) != payload['admitted_events'] + payload['deferred_events']:
                problems.append(payload['cycle_id'] + ': EVENT_BINDING_COVERAGE_DIFFERS')
            identities = [binding['input_sha256'] for binding in bindings]
            if len(set(identities)) != len(identities):
                problems.append(payload['cycle_id'] + ': DUPLICATE_EVENT_CLOCK_BINDING')
            for certificate in bindings:
                _check_original_certificate(certificate, cursor, capture)
            admitted = tuple(capture.get(b['input_sha256']) for b in bindings
                if b['exchange_timestamp_ms'] <= payload['target_frontier_ms']
                and b['available']['monotonic_after_ns'] <= payload['decision']['monotonic_before_ns'])
            if len(admitted) != payload['admitted_events'] or inputs_digest(admitted) != payload['execution_diagnostics']['inputs_sha256']:
                problems.append(payload['cycle_id'] + ': ADMITTED_CLOCK_BINDINGS_DIFFER_FROM_NATIVE_INPUTS')
        if row['kind'] == 'RENEWAL':
            record = journal.at(self.points.transitions[payload['transition_id']])
            if payload['transition_sha256'] != hashlib.sha256(record.payload_json.encode()).hexdigest():
                problems.append('RENEWAL_PAYLOAD_DIFFERS')
            following = journal.next_of_type(START, record.sequence)
            proof = None if following is None else json.loads(following.payload_json)['barrier']
            if following is None:
                from recovery.recovery_files.fresh_session import verify_halted_session_offline
                directory = Path(self.journal_path).parent
                verify_halted_session_offline(directory, self.verified_config)
                certificate = json.loads((directory / 'clean_halt.json').read_text(encoding='utf-8'))
                if certificate['genesis'] != asdict(self.verified_genesis):
                    raise TrialEvidenceError('clean certificate GENESIS differs from the retained reference')
                proof = certificate['barrier_complete']
                if proof is None or proof['complete'] != payload['complete'] or proof['transition_id'] != record.record_id:
                    problems.append('RENEWAL_COMPLETION_DIFFERS')
            elif proof['complete'] != payload['complete'] or proof['transition_id'] != record.record_id:
                problems.append('RENEWAL_COMPLETION_DIFFERS')
            self.seen.append(record.record_id)

    def carries(self, sequences):
        from recovery.recovery_files.epoch_trial import _check_original_certificate
        for sequence in sequences:
            for certificate in json.loads(self.journal.at(sequence).payload_json)['carry']['public_events']:
                _check_original_certificate(certificate, self.cursor, self.capture)

    def finish(self, problems):
        if self.seen != list(self.points.transitions):
            problems.append('RENEWAL_ROWS_NOT_CONTIGUOUS_OR_COMPLETE')
        self.carries(self.points.transitions.values())
