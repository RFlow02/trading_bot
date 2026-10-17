"""D-LR-10 §3.3: provisional verification of sealed evidence segments while the session runs.

ProvisionalSegmentVerifier carries its OWN state from one sealed segment to the next and never
trusts a snapshot produced by the component under verification:
- the journal up to each seal, through the D-LR-9 StreamingVerifier (history, Clock cursor,
  owners, index, seal digest) plus the bindings, keys and lifecycle the evidence checks need;
- the capture of the segment, continuing frame numbers, chain and trade identities;
- the evidence rows of the segment, continuing the evidence chain;
- the native Paper replay of every cycle of the segment, on its own PaperExchange;
- the per-row checks of the final verifier (bindings, diagnostics, replay, Clock authority).
The per-row and per-cycle steps are the final verifier's own (streaming_evidence).

For segment k it writes segment-k.verified.json: SEGMENT_VERIFIED_PROVISIONAL with the digest of
its state at the boundary (evidence tail, capture tail and events, replayed-cycle chain, journal
sequence and Clock state), or SEGMENT_REFUSED with the problems; a refusal latches and no later
segment is verified. A provisional marker proves that this stretch is coherent; it never
qualifies the session: SESSION_VERIFIED_FINAL needs the qualified halt and the final verification.
A verifier that stops is restarted from the beginning of the session.
"""
from recovery.recovery_files.execution_evidence import genesis_instrument
import hashlib
import json
import os
from pathlib import Path
import pickle

from recovery.recovery_files.durable_journal import DurableJournal, JournalError, iter_checked_from
from recovery.recovery_files.evidence_segments import SEGMENT_SEALED, manifest_bytes, segment_names
from recovery.recovery_files.execution_evidence import DIAGNOSTICS_SCHEMA_V3, DIAGNOSTICS_SCHEMAS, digest
from recovery.recovery_files.streaming_evidence import (
    FEEDBACK, PREPARED, SCHEMA, START, _Capture, _ClockPoints, _EpochRows, _Journal, _NativeCycles, _Work,
    _add_lifecycle, _binding_problems, _diagnostic_problems, _key, _known, _lines, _replay_problems)
from recovery.recovery_files.streaming_replay import StreamingVerifier
from recovery.recovery_files.trial_evidence import CYCLE_FIELDS, GENESIS_SHA, TrialEvidenceError, _line

PROVISIONAL, REFUSED = "SEGMENT_VERIFIED_PROVISIONAL", "SEGMENT_REFUSED"
MARKER_SCHEMA = "STARK_SEGMENT_VERIFICATION_V1"
ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError, JournalError)


def marker_name(index):
    return f"segment-{index:06d}.verified.json"


class _One:
    """One evidence row in the shape the per-row helpers iterate (rows.payloads(kind))."""

    def __init__(self, row):
        self.row = row

    def payloads(self, kind):
        return [self.row["payload"]] if self.row["kind"] == kind else []


def _segment_file(directory, name):
    """The operational segment file, or its lossless archive when it was archived early."""
    path = Path(directory) / name
    return path if path.exists() or not path.with_name(name + ".xz").exists() else path.with_name(name + ".xz")


class ProvisionalSegmentVerifier:
    def __init__(self, directory, journal_path, *, verified_config, verified_genesis, work_directory=None,
                 archive_directory=None):
        self.directory, self.journal_path = Path(directory), Path(journal_path)
        self.archive_directory = None if archive_directory is None else Path(archive_directory)
        self.config, self.reference = verified_config, verified_genesis
        self.work = _Work(work_directory)
        self.capture = _Capture([], self.work, genesis_instrument(json.loads(verified_genesis.payload_json)))
        self.journal = _Journal(self.journal_path, self.work, scan=False)
        DurableJournal._check_schema(self.journal.connection)
        self.history = StreamingVerifier(self.journal_path, verified_config, verified_genesis=verified_genesis)
        self.points = self.epoch = self.replayer = self.first_sequence = None
        self.header = self.declared = self.full = None
        self.diagnostics_state = dict(expected=0)
        self.index, self.failed, self.journal_sequence, self.seal_sequence = 0, None, 0, 0
        self.row_previous, self.row_number = GENESIS_SHA, 0
        self.replayed, self.replay_chain = 0, GENESIS_SHA

    # -- journal ------------------------------------------------------------------------------------
    def _advance_journal(self, until, problems):
        db = self.work.db
        for record in iter_checked_from(self.journal.connection, self.journal_sequence, limit=until - self.journal_sequence):
            payload = self.journal.index_record(record)
            if record.sequence == 1:
                self.points = _ClockPoints(record, self.work)
            elif record.event_type in (PREPARED, FEEDBACK):
                kind, name = ("prepared", "decision_id") if record.event_type == PREPARED else ("feedback", "observing_cycle_id")
                db.execute("INSERT INTO keyed VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET sequence=excluded.sequence",
                           (kind, _key(payload[name]), record.sequence))
                if record.event_type == FEEDBACK:
                    _add_lifecycle(self.work, payload)
            if record.sequence != 1:
                self.points.record(record, problems)
            self.journal_sequence = record.sequence
        if self.journal_sequence != until:
            raise TrialEvidenceError("journal ends before the seal")
        self.history.advance(until - self.history.last_sequence)  # D-LR-9: history, owners, index, seal digest

    # -- one evidence file --------------------------------------------------------------------------
    def _rows(self, path, problems):
        """The rows of one evidence file, continuing the chain; (row, offset, length) plus the file's statistics."""
        rows, sha, size, first = [], hashlib.sha256(), 0, self.row_number
        for _, offset, raw in _lines([path]):
            number = self.row_number
            if not raw.endswith(b"\n"):
                raise TrialEvidenceError(f"row {number} is truncated")
            row = json.loads(raw[:-1])
            if (row.get("schema") != SCHEMA or row.get("sequence") != number or row.get("previous_sha256") != self.row_previous
                    or _line(row).encode("utf-8") != raw[:-1]):
                raise TrialEvidenceError(f"row {number} breaks the evidence chain")
            self.row_previous, self.row_number = hashlib.sha256(raw[:-1]).hexdigest(), number + 1
            sha.update(raw)
            size += len(raw)
            if number == 0:
                self.header = row
                if row["kind"] != "TRIAL_HEADER":
                    problems.append("TRIAL_HEADER_MISSING")
                self.declared = row["payload"].get("execution_diagnostics") if row["kind"] == "TRIAL_HEADER" else None
                self.full = row["payload"].get("paper_orders_full_digest") if self.declared == DIAGNOSTICS_SCHEMA_V3 else None
            rows.append((row, offset, len(raw)))
        stats = dict(sha256=sha.hexdigest(), bytes=size, rows=len(rows), first=first, last=first + len(rows) - 1,
                     tail_sha256=self.row_previous)
        return rows, stats

    # -- one sealed segment -------------------------------------------------------------------------
    def advance(self):
        """Verify every segment sealed since the previous call; returns the markers written."""
        markers = []
        if self.failed is not None:
            return markers
        sealed = [s for (s,) in self.journal.connection.execute(
            "SELECT sequence FROM journal_records WHERE event_type=? AND sequence>? ORDER BY sequence",
            (SEGMENT_SEALED, self.seal_sequence)).fetchall()]
        for sequence in sealed:
            marker = self._segment(sequence)
            markers.append(marker)
            if marker["status"] != PROVISIONAL:
                break
        return markers

    def _segment(self, seal_sequence):
        index, problems = self.index, []
        try:
            seal = json.loads(self.journal.at(seal_sequence).payload_json)
            if seal.get("index") != index:
                raise TrialEvidenceError("seal index does not continue the verified segments")
            previous_seal = self.seal_sequence
            self._advance_journal(seal_sequence, problems)
            frames_name, evidence_name, manifest_name = segment_names(index)
            evidence_path = _segment_file(self.directory, evidence_name)
            self.capture.extend([_segment_file(self.directory, frames_name)])
            rows, evidence_stats = self._rows(evidence_path, problems)
            self._check_rows(rows, evidence_path, previous_seal, seal_sequence, problems)
            keys = ("sha256", "bytes", "rows", "first", "last", "tail_sha256")
            for kind, observed in (("frames", self.capture.files[index]), ("evidence", evidence_stats)):
                if {k: observed[k] for k in keys} != {k: seal[kind][k] for k in keys}:
                    problems.append(f"SEGMENT_{index}: {kind} file differs from its seal")
            manifest = self.directory / manifest_name
            if not manifest.exists() and self.archive_directory is not None:
                manifest = self.archive_directory / manifest_name
            content = manifest.read_bytes() if manifest.exists() else None
            if content != manifest_bytes(seal) or hashlib.sha256(content).hexdigest() != seal["manifest_sha256"]:
                problems.append(f"SEGMENT_{index}: manifest missing or differs from its seal")
        except ERRORS as error:
            problems.append(f"SEGMENT_VERIFICATION_INVALID: {type(error).__name__}: {error}")
        status = REFUSED if problems else PROVISIONAL
        marker = dict(schema=MARKER_SCHEMA, session_id=self.reference.session_id, index=index, status=status,
                      problems=problems, seal_sequence=seal_sequence,
                      state=None if problems else self.state())
        if problems:
            self.failed = problems[0]
        else:
            self.index, self.seal_sequence = index + 1, seal_sequence
        path = self.directory / marker_name(index)
        temporary = path.with_name(path.name + ".tmp")
        with temporary.open("wb") as stream:
            stream.write((json.dumps(marker, sort_keys=True, indent=1) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        return marker

    def state(self):
        cursor = self.history.cursor.get("clock")
        return dict(evidence_tail=self.row_previous, evidence_rows=self.row_number, capture_tail=self.capture.tail,
                    capture_events=self.capture.events, replayed_cycles=self.replayed, replayed_chain=self.replay_chain,
                    journal_sequence=self.journal_sequence, clock=None if cursor is None else cursor.state())

    def _check_rows(self, rows, path, previous_seal, seal_sequence, problems):
        work, db, journal = self.work, self.work.db, self.journal
        cycles = []
        for row, offset, length in rows:
            if row["kind"] == "CYCLE":
                payload = row["payload"]
                missing = [name for name in CYCLE_FIELDS if payload.get(name) is None]
                if missing:
                    problems.append(f"{payload.get('cycle_id')}: missing {','.join(missing)}")
                cycle_id = payload["cycle_id"]
                if type(cycle_id) is not str:
                    raise TypeError("cycle identifiers must be text")
                cycles.append(cycle_id)
                diagnostics = payload.get("execution_diagnostics")
                if not (type(diagnostics) is dict and diagnostics.get("status") == "RECORDED"):
                    problems.append(f"{cycle_id}: EXECUTION_DIAGNOSTICS_NOT_RECORDED")
                elif type(self.full) is bool and ("paper_orders_sha256" in diagnostics) != self.full:
                    problems.append("V3_FULL_DIGEST_DIFFERS_FROM_DECLARATION")
            elif row["kind"] == "CYCLE_FAILED":
                problems.append("CYCLE_FAILED inside a sealed segment")
        started = [s for (s,) in db.execute("SELECT raw FROM journal_cycle WHERE event_type=? AND sequence>? AND sequence<=? "
                                            "ORDER BY sequence", (START, previous_seal, seal_sequence))]
        if sorted(started) != sorted(cycles):
            problems.append(f"JOURNAL_CYCLES_NOT_COVERED: journal={len(started)} evidence={len(cycles)}")
        if self.declared not in DIAGNOSTICS_SCHEMAS:
            problems.append("INSUFFICIENT_EVIDENCE: complete semantic proof not recorded by this schema")
            return
        by_id = {row["payload"]["cycle_id"]: row for row, _, _ in rows if row["kind"] == "CYCLE"}

        def read(cycle_id):
            return by_id.get(cycle_id, {}).get("payload", {}).get("execution_diagnostics") if type(cycle_id) is str else None
        mismatches, missing = [], []
        for (sequence,) in db.execute("SELECT sequence FROM journal_cycle WHERE event_type=? AND sequence>? AND sequence<=? "
                                      "ORDER BY sequence", (START, previous_seal, seal_sequence)).fetchall():
            start = json.loads(journal.at(sequence).payload_json)
            key = start["cycle_id"]
            d = read(key)
            if self.replayer is None:
                if type(d) is not dict:
                    raise TrialEvidenceError("the first cycle records no execution diagnostics")
                self.first_sequence = d.get("capture_first_sequence")
                self.replayer = _NativeCycles(json.loads(journal.genesis.payload_json), start, float(d["amount_step"]),
                                              self.declared == DIAGNOSTICS_SCHEMA_V3, self.first_sequence, self.capture, work,
                                              symbol=self.capture.instrument.symbol)
            first = d.get("capture_first_sequence") if type(d) is dict else self.first_sequence
            if type(first) is not int or first < 1 or first != self.first_sequence:
                mismatches.append("CAPTURE_SCOPE_CHANGED")
                break
            if not _known(work, "feedback", key) or not _known(work, "prepared", key):
                missing.append(key + ": incomplete journal cycle")
                break
            keyed = lambda kind: json.loads(journal.at(work.one("SELECT sequence FROM keyed WHERE kind=? AND key=?",
                                                                 (kind, _key(key)))[0]).payload_json)
            if not self.replayer.cycle(start, lambda: d, lambda: keyed("prepared"), lambda: keyed("feedback"),
                                       mismatches, missing):
                break
            value = work.one("SELECT value FROM replayed WHERE cycle_id=?", (key,))[0]
            self.replay_chain = hashlib.sha256((self.replay_chain + key + digest(pickle.loads(value))).encode("utf-8")).hexdigest()
            self.replayed += 1
        problems += mismatches + missing
        if self.epoch is None:
            self.epoch = _EpochRows(self.history.cursor["clock"], self.capture, journal, self.points,
                                    lambda: self.journal_sequence, self.journal_path, self.config, self.reference)
        transitions_before = len(self.epoch.seen)
        for row, _, _ in rows:
            one = _One(row)
            problems += _binding_problems(one, journal)
            problems += _diagnostic_problems(self.declared, one, journal, work, self.diagnostics_state)
            if row["kind"] == "CYCLE":
                problems += _replay_problems(one, work)
            self.epoch.row(row, problems)
        expected = [record_id for record_id, sequence in self.points.transitions.items()
                    if previous_seal < sequence <= seal_sequence]
        if self.epoch.seen[transitions_before:] != expected:
            problems.append("RENEWAL_ROWS_NOT_CONTIGUOUS_OR_COMPLETE")
        self.epoch.carries([self.points.transitions[record_id] for record_id in expected])

    def close(self):
        for resource in (self.history, self.journal, self.work):
            try:
                resource.close()
            except Exception:
                pass


def follow(directory, journal_path, genesis_path, risk_config_json, *, stop_file, poll_seconds=5.0):
    """Separate-process mode: verify each new seal of a running session until stopped or refused.

    The retained GENESIS (written by the runner when the session was created) and the plan's
    Risk configuration are inputs; the journal is read-only. Never inside the trading loop.
    """
    import time
    from recovery.recovery_files.durable_journal import JournalRecord
    from research.run_mexc_recovery_shadow import risk_config
    genesis = JournalRecord(**json.loads(Path(genesis_path).read_text(encoding="utf-8")))
    config = risk_config(json.loads(Path(risk_config_json).read_text(encoding="utf-8")))
    verifier = ProvisionalSegmentVerifier(directory, journal_path, verified_config=config, verified_genesis=genesis)
    markers = []
    try:
        while True:
            markers += verifier.advance()
            if verifier.failed is not None or Path(stop_file).exists():
                markers += verifier.advance() if verifier.failed is None else []
                return markers
            time.sleep(poll_seconds)
    finally:
        verifier.close()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--journal", required=True)
    parser.add_argument("--genesis", required=True)
    parser.add_argument("--risk-config", required=True)
    parser.add_argument("--stop-file", required=True)
    parser.add_argument("--poll-seconds", type=float, default=5.0)
    args = parser.parse_args()
    markers = follow(args.directory, args.journal, args.genesis, args.risk_config, stop_file=args.stop_file,
                     poll_seconds=args.poll_seconds)
    print(json.dumps([dict(index=m["index"], status=m["status"]) for m in markers]))
    return 0 if all(m["status"] == PROVISIONAL for m in markers) else 1


if __name__ == "__main__":
    raise SystemExit(main())
