"""Per-cycle evidence of a supervised trial: diagnostic, durable, hash-chained, never authoritative.

The DurableJournal remains the only authority for owner state and recovery.
Rows record what the runner observed around each owned call (Q0, schedule,
cutoff, opening, last-trade, venue verdicts, durations, drain, stop). Each row
is canonical JSON chained by SHA-256 to its predecessor and is flushed and
fsynced before the next decision. verify_trial_evidence binds rows to journal
records; a missing, altered or unbound row means UNQUALIFIED. Nothing is ever
reconstructed or backfilled.

Execution diagnostics (declared in TRIAL_HEADER) must be present in every cycle,
append-only, and causally bound: each unmodeled opportunity names a trade the
journal says PaperExchange processed in that cycle, inside its frontier, available
before D, after the order arrived, and is never a fill. Older evidence without
the declaration verifies as before and reports the diagnostics as not recorded.
"""
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import closing

from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.execution_evidence import (genesis_instrument, DIAGNOSTICS_SCHEMA, DIAGNOSTICS_SCHEMA_V3, DIAGNOSTICS_SCHEMAS,
                                                        MAX_UNMODELED, captured_events, native_replay, digest)

SCHEMA = "STARK_TRIAL_EVIDENCE_V1"
GENESIS_SHA = "0" * 64
CYCLE_FIELDS = ("cycle_id", "schedule", "q0_ref", "decision", "decision_local_ms", "cutoff_ms", "opening", "venue",
                "risk", "intents", "responses", "accounting", "durations_ms", "deadlines", "drain", "market_top")


class TrialEvidenceError(ValueError):
    pass


def _line(row):
    return json.dumps(row, allow_nan=False, sort_keys=True, separators=(",", ":"))


class TrialEvidence:
    """Single writer; append-only file created exclusively; bounded size."""

    def __init__(self, path, *, max_bytes):
        if type(max_bytes) is not int or max_bytes < 1024:
            raise TrialEvidenceError("explicit evidence capacity required")
        self.path, self.max_bytes = Path(path), max_bytes
        self._file = self.path.open("xb")
        self.sequence, self.previous, self.bytes, self.failed = 0, GENESIS_SHA, 0, None

    def append(self, kind, payload):
        if self.failed or self._file is None:
            raise TrialEvidenceError("evidence writer is failed or closed: " + str(self.failed))
        row = dict(schema=getattr(self, "_schema", SCHEMA), sequence=self.sequence, kind=kind, previous_sha256=self.previous, payload=payload)
        try:
            data = (_line(row) + "\n").encode("utf-8")
            if self.bytes + len(data) > self.max_bytes:
                raise TrialEvidenceError("TRIAL_EVIDENCE_CAPACITY_EXCEEDED")
            if self._file.write(data) != len(data):
                raise OSError("incomplete evidence write")
            self._file.flush()
            os.fsync(self._file.fileno())
        except BaseException as error:
            self.failed = f"{type(error).__name__}: {error}"
            raise
        self.previous = hashlib.sha256(data[:-1]).hexdigest()
        self.sequence += 1
        self.bytes += len(data)
        return self.previous

    def close(self):
        if self._file is not None:
            self._file.close()
            self._file = None


def read_evidence(path):
    """Rows in order; any break of the chain, schema or sequence is terminal."""
    return _read_evidence_schema(path, SCHEMA)


def _read_evidence_schema(path, schema):
    rows, previous = [], GENESIS_SHA
    with Path(path).open("rb") as stream:
        for number, raw in enumerate(stream):
            if not raw.endswith(b"\n"):
                raise TrialEvidenceError(f"row {number} is truncated")
            row = json.loads(raw[:-1])
            if (row.get("schema") != schema or row.get("sequence") != number or row.get("previous_sha256") != previous
                    or _line(row).encode("utf-8") != raw[:-1]):
                raise TrialEvidenceError(f"row {number} breaks the evidence chain")
            previous = hashlib.sha256(raw[:-1]).hexdigest()
            rows.append(row)
    return rows


def _digest(record):
    return hashlib.sha256(record.payload_json.encode("utf-8")).hexdigest()


def verify_trial_evidence(evidence_path, journal_path=None, *, expected_final_sha256=None, frames_path=None, frame_bytes=None):
    """Controlled validation; malformed evidence is never interpreted as a positive result."""
    try:
        return _verify_trial_evidence(evidence_path, journal_path, expected_final_sha256=expected_final_sha256,
                                      frames_path=frames_path, frame_bytes=frame_bytes)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        return dict(status="UNQUALIFIED", diagnostics="INSUFFICIENT_EVIDENCE", cycles=0,
                    problems=[f"EVIDENCE_INVALID: {type(error).__name__}: {error}"])


def _verify_trial_evidence(evidence_path, journal_path=None, *, expected_final_sha256=None, frames_path=None, frame_bytes=None, _rows=None):
    """Bind evidence to the authoritative journal. Returns problems; never repairs.

    A chain protects every row except the last; expected_final_sha256 (recorded
    by the runner outside the file) anchors the tail as well.
    """
    problems = []
    try:
        rows = read_evidence(evidence_path) if _rows is None else _rows
    except (OSError, ValueError) as error:
        return dict(status="UNQUALIFIED", problems=["EVIDENCE_UNREADABLE: " + str(error)], cycles=0)
    final_sha256 = hashlib.sha256(_line(rows[-1]).encode("utf-8")).hexdigest() if rows else GENESIS_SHA
    if expected_final_sha256 is None:
        problems.append("EVIDENCE_TAIL_NOT_ANCHORED")
    elif expected_final_sha256 != final_sha256:
        problems.append("EVIDENCE_FINAL_HASH_DIFFERS")
    kinds = [row["kind"] for row in rows]
    if not rows or kinds[0] != "TRIAL_HEADER":
        problems.append("TRIAL_HEADER_MISSING")
    if not rows or kinds[-1] != "TRIAL_END":
        problems.append("TRIAL_END_MISSING")
    cycles = [row["payload"] for row in rows if row["kind"] == "CYCLE"]
    failed = [row["payload"] for row in rows if row["kind"] == "CYCLE_FAILED"]
    for payload in cycles:
        missing = [name for name in CYCLE_FIELDS if payload.get(name) is None]
        if missing:
            problems.append(f"{payload.get('cycle_id')}: missing {','.join(missing)}")
    if journal_path is None:
        problems.append("JOURNAL_NOT_SUPPLIED")
        return dict(status="UNQUALIFIED", problems=problems, cycles=len(cycles))
    with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
        records = DurableJournal._read_checked(connection)
    by_cycle = {}
    for record in records:
        payload = json.loads(record.payload_json)
        cycle_id = payload.get("cycle_id") or payload.get("decision_id") or payload.get("observing_cycle_id")
        if record.event_type == "RECOVERY_STATE_CHECKPOINT":
            cycle_id = record.record_id.rsplit(":checkpoint", 1)[0]
        if cycle_id:
            by_cycle.setdefault(cycle_id, {})[record.event_type] = record
    started = sorted(k for k, v in by_cycle.items() if "RECOVERY_CYCLE_STARTED" in v)
    # A failed attempt may or may not have committed START; it covers only a START that exists.
    covered = [p["cycle_id"] for p in cycles] + [p["cycle_id"] for p in failed if p.get("cycle_id") in started]
    if sorted(covered) != started:
        problems.append(f"JOURNAL_CYCLES_NOT_COVERED: journal={len(started)} evidence={len(covered)}")
    for payload in cycles:
        bound = by_cycle.get(payload["cycle_id"], {})
        complete = all(kind in bound for kind in ("RECOVERY_CYCLE_STARTED", "OMS_PREPARED_BATCH",
                                                    "PAPER_FEEDBACK_OBSERVED", "RECOVERY_STATE_CHECKPOINT"))
        if not complete:
            problems.append(payload["cycle_id"] + ": journal records incomplete")
            continue
        start = json.loads(bound["RECOVERY_CYCLE_STARTED"].payload_json)
        prepared = json.loads(bound["OMS_PREPARED_BATCH"].payload_json)
        if (start["decision_clock"] != payload["decision"] or start["target_exchange_ms"] != payload["target_frontier_ms"]
                or start["previous_frontier_ms"] != payload["previous_frontier_ms"]):
            problems.append(payload["cycle_id"] + ": decision or frontier differs from START")
        intents = [(c["command_type"], c["order"]["client_order_id"]) for c in prepared["commands"]]
        if intents != [tuple(value[:2]) for value in payload["intents"]]:
            problems.append(payload["cycle_id"] + ": intents differ from PREPARED")
        if prepared["risk"]["decision"]["action"] != payload["risk"]["action"]:
            problems.append(payload["cycle_id"] + ": Risk action differs from PREPARED")
    declared = rows[0]["payload"].get("execution_diagnostics") if rows and kinds[0] == "TRIAL_HEADER" else None
    diagnostics = "NOT_RECORDED" if declared is None else declared
    if declared is not None:
        problems += _diagnostic_problems(declared, cycles, by_cycle)
        if declared == DIAGNOSTICS_SCHEMA_V3:
            # The optional full digest is declared once; rows cannot silently add or drop it.
            full = rows[0]["payload"].get("paper_orders_full_digest")
            if type(full) is not bool:
                problems.append("V3_FULL_DIGEST_DECLARATION_MISSING")
            elif any(type(p.get("execution_diagnostics")) is dict and p["execution_diagnostics"].get("status") == "RECORDED"
                     and ("paper_orders_sha256" in p["execution_diagnostics"]) != full for p in cycles):
                problems.append("V3_FULL_DIGEST_DIFFERS_FROM_DECLARATION")
        if cycles:
            if declared not in DIAGNOSTICS_SCHEMAS:
                problems.append("INSUFFICIENT_EVIDENCE: complete semantic proof not recorded by this schema")
            elif all(type(p.get("execution_diagnostics")) is dict and p["execution_diagnostics"].get("status") == "RECORDED"
                     for p in cycles):
                frames_path = frames_path or Path(evidence_path).with_name("frames.ndjson")
                source = captured_events(path=frames_path, data=frame_bytes,
                                         instrument=genesis_instrument(json.loads(records[0].payload_json)))
                step = float(cycles[0]["execution_diagnostics"]["amount_step"])
                replayed = native_replay([(r.record_id, r.event_type, json.loads(r.payload_json)) for r in records],
                                        source, step, evidence_rows=rows, expected_final_sha256=expected_final_sha256)
                problems += replayed["mismatches"] if replayed["status"] == "NOT_FAITHFUL" else []
                for p in cycles:
                    expected = replayed["cycles"].get(p["cycle_id"])
                    if expected is None:
                        problems.append(p["cycle_id"] + ": INSUFFICIENT_EVIDENCE: native cycle not reproduced")
                        continue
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
                if replayed["status"] == "INSUFFICIENT_EVIDENCE":
                    # A failed tail may lack feedback. Only the fully recorded completed cycles are certified.
                    missing = [m for m in replayed["mismatches"] if "complete semantic input/state proof" in m
                               and any(m.startswith(p["cycle_id"] + ":") for p in cycles)]
                    problems += missing
    return dict(status="QUALIFIED_EVIDENCE" if not problems else "UNQUALIFIED", problems=problems, diagnostics=diagnostics,
                diagnostic_scope="COMPLETED_CYCLES" if declared is not None else "NOT_RECORDED",
                final_sha256=final_sha256, cycles=len(cycles), failed_cycles=len(failed), rows=len(rows),
                journal_records=len(records), journal_cycles=len(started))


def _diagnostic_problems(schema, cycles, by_cycle):
    """Completeness, append-only order and causal journal binding of the declared diagnostics."""
    problems, expected, placed, identities = [], 0, set(), set()
    for payload in cycles:
        cycle_id = payload["cycle_id"]
        placed |= {value[1] for value in payload["intents"] if value[0] == "PLACE"}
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
        feedback = by_cycle.get(cycle_id, {}).get("PAPER_FEEDBACK_OBSERVED")
        processed = set() if feedback is None else {
            (e["trade_id"], e["market_exchange_timestamp_ms"]) for e in json.loads(feedback.payload_json)["processed_event_metadata"]
            if e["event_type"] == "MARKET_TRADE"}
        decision = payload["decision"]["monotonic_before_ns"]
        for item in recorded:
            trade, order = item["trade"], item["order"]
            identity = (item["client_order_id"], trade["trade_id"], trade["exchange_timestamp_ms"])
            if identity in identities:
                problems.append(f"{cycle_id}: UNMODELED_DUPLICATE_OPPORTUNITY")
            identities.add(identity)
            # Every inner object is mandatory, including original provenance.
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
                ("ORDER_NOT_PLACED", item["client_order_id"] not in placed or order["client_order_id"] != item["client_order_id"]),
                ("TRADE_NOT_PROCESSED_IN_CYCLE", (trade["trade_id"], trade["exchange_timestamp_ms"]) not in processed),
                ("OUTSIDE_FRONTIER", not payload["previous_frontier_ms"] < trade["exchange_timestamp_ms"] <= payload["target_frontier_ms"]),
                ("BEFORE_ORDER_ARRIVAL", order["arrival_at_ms"] is None or trade["exchange_timestamp_ms"] < order["arrival_at_ms"]),
                ("NOT_AVAILABLE_AT_DECISION", item["available"] is None or item["available"]["monotonic_after_ns"] > decision),
                ("VOLUME_EXCEEDS_TRADE", Decimal(item["available_quantity"]) > Decimal(trade["quantity"])
                 or Decimal(item["available_quantity"]) <= 0)) if bad]
            if reasons:
                problems.append(f"{cycle_id}: unmodeled {item['index']} {','.join(reasons)}")
    return problems
