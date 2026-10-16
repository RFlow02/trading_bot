"""Inspect historical owners and unresolved evidence; never apply a journal tail."""

from contextlib import closing
from dataclasses import dataclass
from enum import Enum
import hashlib
import json
from pathlib import Path
import sqlite3

from oms.oms_files.command_preparer import PreparedCommand
from oms.oms_files.execution_response import ExecutionResponse
from paper_execution.paper_files.event_queue import EVENT_PRIORITY
from paper_execution.paper_files.paper_models import PaperEventType
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import (
    read_only_journal_uri, DurableJournal, JournalCompatibilityError, JournalRecord, JournalStorageError, VerifiedMemo, _canonical_payload, _is_canonical_text,
)
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.state_bridge import (
    RecoveryIncompleteError, RecoveryStateError,
    _compact_mode, _fill_registry, _history, _require, _restore_state, _state,
    _verified_history,
    _verified_projection,
)
from risk.risk_files.risk_config import RiskConfig


class TailStatus(str, Enum):
    COMPLETE_HISTORY = "T00"
    CYCLE_STARTED = "T01"
    INTENT_PREPARED = "T02"
    FEEDBACK_OBSERVED = "T03"
    # A caller's lost COMMIT acknowledgment cannot be inferred from stored rows.
    # Reopening resolves visible facts to T00/T01/T02/T03/T05, never to T04.
    COMMIT_AMBIGUOUS = "T04"
    NO_COMPLETE_CHECKPOINT = "T05"


@dataclass(frozen=True)
class UnresolvedCycleEvidence:
    """Declared IDs/times and observed DTOs, never proof of routing/application.

    The batch IDs and decision time are declared by START even before their
    batch exists. A v1 START also declares the feedback time; in v2 it is
    observed after Paper advances, so a tail without FEEDBACK has None (never 0). tail_records preserves their source, original correlations,
    record IDs and complete processed-event metadata without inventing events.
    F02 remains possible in a tail with no returned feedback.
    """

    stage: TailStatus
    cycle_id: str
    intent_record_id: str
    feedback_record_id: str
    decision_processed_at_ms: int
    feedback_processed_at_ms: int | None
    prepared_commands: tuple[PreparedCommand, ...]
    observed_responses: tuple[ExecutionResponse, ...]
    final_time_ms: int | None


@dataclass(frozen=True, slots=True)
class HistoricalCandidate:
    """Canonical historical data, with no mutable owner or execution methods.

    The snapshot reuses the full bridge state, plus its observed fill registry
    and verified RiskConfig. Its SHA-256 checks content integrity, not trusted
    provenance, reconciliation or operational authority. Direct construction
    does not establish those guarantees. read_snapshot returns a fresh copy.
    """

    session_id: str
    checkpoint_id: str
    covered_sequence: int
    snapshot_json: str
    snapshot_sha256: str

    def __post_init__(self):
        _require(all(type(value) is str and value.strip() and "\x00" not in value
                     for value in (self.session_id, self.checkpoint_id)), "invalid historical candidate identity")
        _require(type(self.covered_sequence) is int and self.covered_sequence > 0,
                 "invalid historical candidate coverage")
        _require(type(self.snapshot_json) is str and type(self.snapshot_sha256) is str,
                 "historical snapshot and digest must be immutable text")
        payload = json.loads(self.snapshot_json)
        _require(type(payload) is dict and {"owners", "fill_responses", "risk_config"} <= set(payload)
                 <= {"owners", "fill_responses", "risk_config", "last_confirmed_final_time_ms", "place_arrival_policy"}
                 and type(payload["owners"]) is dict
                 and set(payload["owners"]) == {"orders", "exchange_index", "audit", "accounting",
                     "processed_fill_ids", "risk_session", "id_generator", "last_local_ms"}
                 and type(payload["fill_responses"]) is list and type(payload["risk_config"]) is dict,
                 "invalid historical snapshot schema")
        if "last_confirmed_final_time_ms" in payload:
            _require(type(payload["last_confirmed_final_time_ms"]) is int
                     and payload["last_confirmed_final_time_ms"] >= 0, "invalid confirmed exchange cutoff")
        if 'place_arrival_policy' in payload:
            from paper_execution.paper_files.paper_models import PlaceArrivalPolicy
            PlaceArrivalPolicy(payload['place_arrival_policy'])
        # codec.digest is sha256 of the canonical text, which must equal snapshot_json.
        _require(_is_canonical_text(self.snapshot_json)
                 and hashlib.sha256(self.snapshot_json.encode("utf-8")).hexdigest() == self.snapshot_sha256,
                 "historical snapshot is not canonical or its digest differs")

    def read_snapshot(self) -> dict:
        """Return independent JSON data for consultation, never runtime owners."""
        return json.loads(self.snapshot_json)

    @property
    def last_confirmed_final_time_ms(self) -> int | None:
        """Verified covered feedback time; legacy in-memory snapshots lack it."""
        return json.loads(self.snapshot_json).get("last_confirmed_final_time_ms")


@dataclass(frozen=True)
class RecoveryInspection:
    """Frozen envelope containing an immutable historical snapshot, if any.

    No checkpoint means candidate/IDs/coverage are None, including genesis-only.
    T05 takes precedence then; evidence.stage still describes a pending cycle.
    T00 has no tail, but the candidate is still unreconciled with Paper.
    """

    candidate: HistoricalCandidate | None
    checkpoint_id: str | None
    covered_sequence: int | None
    tail_records: tuple[JournalRecord, ...]
    tail_status: TailStatus
    unresolved_evidence: tuple[UnresolvedCycleEvidence, ...]


def inspect_verified_prefix(journal, verified_config, *, verified_genesis):
    """Opt-in serial writer inspection, with a revalidated acceleration witness.

    Historical/archive inspection remains a full, independent replay. No MATCH
    verdict is cached: every caller still compares the current live owners and
    the surviving PaperExchange, including every retained response and order.
    """
    prefix = journal._verified_prefix
    _require(prefix is not None, 'verified journal prefix required')
    records, (genesis, history, checkpoints, stage) = _verified_history(journal, verified_genesis, verified_config)
    _require(stage == 'START' and bool(checkpoints) and prefix.restore is not None, 'complete verified checkpoint required')
    validated = prefix.history.get('validated_cycles', 0)
    previous_time = history[validated-1][2]['final_time_ms'] if validated else None
    symbol = genesis['initial_state']['accounting']['symbol']
    for _, prepared, feedback in history[validated:]:
        _prepared(prepared, symbol)
        _feedback(feedback)
        _require(previous_time is None or feedback['final_time_ms'] >= previous_time, 'observed Paper feedback clock regressed')
        previous_time = feedback['final_time_ms']
    record, payload = checkpoints[-1]
    restored = _restore_state(payload['state'], genesis, history, verified_config, record.session_id,
        record.record_id, payload['covered_sequence'], compact=_compact_mode(payload["version"]), _verified_previous=_verified_projection(prefix))
    prefix.history['validated_cycles'] = len(history)
    snapshot = dict(owners=_state(restored.order_store, restored.audit_trail, restored.accounting_state,
        restored.processed_fill_ids, restored.risk_session, restored.id_generator, restored.local_time_guard),
        fill_responses=[_response(response) for response in restored.fill_responses],
        risk_config=codec.config_payload(verified_config), last_confirmed_final_time_ms=history[-1][2]['final_time_ms'])
    if 'place_arrival_policy' in genesis['configuration']:
        snapshot['place_arrival_policy']=genesis['configuration']['place_arrival_policy']
    text = _canonical_payload(snapshot)
    candidate = HistoricalCandidate(record.session_id, record.record_id, payload['covered_sequence'], text,
                                    hashlib.sha256(text.encode('utf-8')).hexdigest())
    return RecoveryInspection(candidate, record.record_id, payload['covered_sequence'], (), TailStatus.COMPLETE_HISTORY, ())


def _version(payload, field):
    if type(payload[field]) is not int or payload[field] != 1:
        raise JournalCompatibilityError("unsupported execution evidence payload version")


def _prepared(payload, symbol):
    _require(type(payload) is dict and set(payload) == {"payload_version", "session_id", "batch_id",
        "decision_id", "decision_processed_at_ms", "commands", "risk"}, "invalid prepared evidence schema")
    _version(payload, "payload_version")
    _require(type(payload["commands"]) is list and type(payload["decision_processed_at_ms"]) is int,
             "invalid prepared command list or time")
    risk = payload["risk"]
    _require(type(risk) is dict and set(risk) == {"decision", "error"}
             and (risk["error"] is None or type(risk["error"]) is str), "invalid prepared Risk evidence")
    decision = codec.risk_decision(risk["decision"])
    _require(decision.symbol == symbol, "prepared Risk symbol differs from genesis")
    commands = tuple(codec.prepared(value) for value in payload["commands"])
    _require(all(codec.prepared_payload(item) == encoded and item.order.symbol == symbol
                 and item.order.updated_at_ms == payload["decision_processed_at_ms"]
                 for item, encoded in zip(commands, payload["commands"])), "invalid prepared DTO or timestamp")
    return commands


# Decoded evidence of one exact stored payload. History payloads come from
# json.loads of verified canonical rows, so this C-level encoding is injective
# and equals the stored text; the decoded DTOs are frozen.
_EVIDENCE = VerifiedMemo(64 * 1024 * 1024)


def _json_key(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


_FEEDBACK_KEYS = frozenset({"version", "session_id", "feedback_batch_id", "observing_cycle_id",
    "feedback_processed_at_ms", "final_time_ms", "execution_responses", "processed_event_metadata"})


def _feedback(payload):
    _require(type(payload) is dict and set(payload) in (_FEEDBACK_KEYS, _FEEDBACK_KEYS | {"clock"},
             _FEEDBACK_KEYS | {"clock", "epoch_index", "epoch_id"}), "invalid feedback evidence schema")
    if "epoch_id" in payload:  # v3 (multi-epoch Clock): v2 plus the epoch binding, checked by the Clock cursor
        if type(payload["version"]) is not int or payload["version"] != 3:
            raise JournalCompatibilityError("unsupported execution evidence payload version")
    elif "clock" in payload:  # v2: observed feedback time with its original Clock observations
        if type(payload["version"]) is not int or payload["version"] != 2:
            raise JournalCompatibilityError("unsupported execution evidence payload version")
    else:
        _version(payload, "version")
    final_time = payload["final_time_ms"]
    _require(type(final_time) is int and final_time >= 0
             and type(payload["feedback_processed_at_ms"]) is int
             and type(payload["execution_responses"]) is list
             and type(payload["processed_event_metadata"]) is list, "invalid feedback time or lists")
    responses = tuple(codec.response(value) for value in payload["execution_responses"])
    _require(all(_response(item) == encoded and item.processed_at_ms <= final_time
                 for item, encoded in zip(responses, payload["execution_responses"])), "invalid feedback response DTO or time")
    previous_key, event_ids = None, set()
    for event in payload["processed_event_metadata"]:
        _require(type(event) is dict and set(event) == {"scheduled_at_ms", "sequence_id", "event_type",
            "priority", "client_order_id", "market_symbol", "market_exchange_timestamp_ms", "trade_id"},
            "invalid processed event metadata schema")
        event_type = PaperEventType(event["event_type"])
        _require(type(event["scheduled_at_ms"]) is int and 0 <= event["scheduled_at_ms"] <= final_time
                 and type(event["sequence_id"]) is int and event["sequence_id"] > 0
                 and type(event["priority"]) is int and event["priority"] == EVENT_PRIORITY[event_type],
                 "invalid processed event identity/time/priority")
        for name in ("client_order_id", "market_symbol", "trade_id"):
            _require(event[name] is None or type(event[name]) is str and bool(event[name].strip()), "invalid event text")
        market_time = event["market_exchange_timestamp_ms"]
        _require(market_time is None or type(market_time) is int and market_time >= 0, "invalid market event time")
        key = (event["scheduled_at_ms"], event["priority"], event["sequence_id"])
        _require((previous_key is None or previous_key < key) and event["sequence_id"] not in event_ids,
                 "processed event metadata reordered or repeated")
        previous_key = key
        event_ids.add(event["sequence_id"])
    return responses


def inspect_recovery_history(
    journal_path, verified_config: RiskConfig, *, verified_genesis: JournalRecord,
) -> RecoveryInspection:
    """Read/validate all visible records and separate a checkpoint from its tail.

    Uses SQLite mode=ro and DurableJournal's existing schema/integrity/row
    validation without append, initialization or changing journal mode. A
    read transaction supplies a consistent set of visible records. The caller
    still owns serial access; no exclusive process ownership is established.
    One streaming history scan verifies all checkpoint digests/delta manifests.
    Only the covered prefix is projected with the existing frozen primitives.
    All observed fills, including the tail, undergo the existing global identity
    check, but none of the tail's commands/responses are applied or routed.

    Missing/invalid history raises; there is no fallback from corrupt evidence.
    Tail records lack their own checksum until a checkpoint covers them: this
    validates available structure/causality, not authenticity or Paper truth.
    Commit-ack ambiguity is caller knowledge; no flag can manufacture T04.
    """
    path = Path(journal_path)
    if not path.is_file():
        raise RecoveryIncompleteError("journal is absent")
    try:
        with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
            connection.execute("BEGIN")
            records = DurableJournal._read_checked(connection)
        genesis, history, checkpoints, stage = _history(
            records, verified_genesis, verified_config, allow_incomplete=True)
        symbol = genesis["initial_state"]["accounting"]["symbol"]
        seen_record_ids = set()
        for record in records:
            if record.event_type == "RECOVERY_CYCLE_STARTED":
                start = json.loads(record.payload_json)
                declared_ids = {record.record_id, start["intent_record_id"], start["feedback_record_id"]}
                _require(len(declared_ids) == 3 and not declared_ids & seen_record_ids,
                         "START declares repeated or previously used record IDs")
            seen_record_ids.add(record.record_id)
        # Validate all execution evidence, also payloads not yet sealed by a CP.
        previous_final_time = None
        for _, prepared, feedback in history:
            prepared_text, feedback_text = _json_key(prepared), _json_key(feedback)
            _EVIDENCE.get(("PREPARED", symbol, prepared_text), lambda: _prepared(prepared, symbol), len(prepared_text))
            _EVIDENCE.get(("FEEDBACK", feedback_text), lambda: _feedback(feedback), len(feedback_text))
            _require(previous_final_time is None or feedback["final_time_ms"] >= previous_final_time,
                     "observed Paper feedback clock regressed")
            previous_final_time = feedback["final_time_ms"]
        _fill_registry(history, verified_genesis.session_id)

        checkpoint = checkpoints[-1] if checkpoints else None
        tail = records[checkpoint[0].sequence:] if checkpoint else records[1:]
        evidence = ()
        if tail:
            start = json.loads(tail[0].payload_json)
            prepared = json.loads(tail[1].payload_json) if len(tail) >= 2 else None
            feedback = json.loads(tail[2].payload_json) if len(tail) >= 3 else None
            status = {"PREPARED": TailStatus.CYCLE_STARTED, "FEEDBACK": TailStatus.INTENT_PREPARED,
                      "CHECKPOINT": TailStatus.FEEDBACK_OBSERVED}[stage]
            declared_feedback_ms = (start["feedback_processed_at_ms"] if start["version"] == 1
                                    else None if feedback is None else feedback["feedback_processed_at_ms"])
            evidence = (UnresolvedCycleEvidence(status, start["cycle_id"], start["intent_record_id"],
                start["feedback_record_id"], start["decision_processed_at_ms"], declared_feedback_ms,
                () if prepared is None else _prepared(prepared, symbol),
                () if feedback is None else _feedback(feedback),
                None if feedback is None else feedback["final_time_ms"]),)
        else:
            status = TailStatus.COMPLETE_HISTORY

        if checkpoint is None:
            return RecoveryInspection(None, None, None, tail, TailStatus.NO_COMPLETE_CHECKPOINT, evidence)
        record, payload = checkpoint
        candidate = _restore_state(payload["state"], genesis, history[:len(checkpoints)], verified_config,
            record.session_id, record.record_id, payload["covered_sequence"], compact=_compact_mode(payload["version"]))
        snapshot = dict(owners=_state(candidate.order_store, candidate.audit_trail, candidate.accounting_state,
            candidate.processed_fill_ids, candidate.risk_session, candidate.id_generator, candidate.local_time_guard),
            fill_responses=[_response(response) for response in candidate.fill_responses],
            risk_config=codec.config_payload(candidate.risk_session.risk_config),
            last_confirmed_final_time_ms=history[len(checkpoints) - 1][2]["final_time_ms"])
        if 'place_arrival_policy' in genesis['configuration']:
            snapshot['place_arrival_policy']=genesis['configuration']['place_arrival_policy']
        snapshot_json = _canonical_payload(snapshot)  # codec.digest(snapshot) hashes this same text
        historical = HistoricalCandidate(record.session_id, record.record_id, payload["covered_sequence"],
                                         snapshot_json, hashlib.sha256(snapshot_json.encode("utf-8")).hexdigest())
        return RecoveryInspection(historical, record.record_id, payload["covered_sequence"], tail, status, evidence)
    except (sqlite3.Error, OSError) as error:
        raise JournalStorageError("cannot inspect the journal") from error
    except RecoveryStateError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
        raise RecoveryStateError("invalid inspection evidence") from error
