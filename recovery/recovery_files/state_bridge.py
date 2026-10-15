"""Coherent logical checkpoints and isolated restoration; Paper is never restored."""

from dataclasses import dataclass, replace
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path

from accounting.accounting_files.accounting_engine import apply_execution_result
from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.paper_closed_loop import PaperClosedLoopStepResult
from integration.integration_files.risk_session_state import RiskSessionState
from oms.oms_files.audit_trail import AuditEventType, AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator, prepare_cancel_command, prepare_place_command
from oms.oms_files.execution_response import ExecutionResponse, ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard
from paper_execution.paper_files.paper_models import PlaceArrivalPolicy
from recovery.recovery_files.durable_journal import (
    DurableJournal, JournalCompatibilityError, JournalRecord, VerifiedMemo, _canonical_payload, _validate_text, record_key,
)
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.feedback_batch_journal import _response
from recovery.recovery_files.prepared_batch_journal import _order
from risk.risk_files.risk_config import RiskConfig
from risk.risk_files.risk_models import LatchPhase


class RecoveryStateError(ValueError):
    """Persistent state or live capture cannot establish a coherent candidate."""


class RecoveryIncompleteError(RecoveryStateError):
    """Missing checkpoint or unresolved tail; no restored owners are returned."""


@dataclass(frozen=True)
class RestoredOwners:
    """Mutable owners for isolated reconstruction/verification, never authority.

    No Paper state, reconciliation, operational adoption or RUNNING permission.
    History inspection exports a HistoricalCandidate instead of these owners.
    """

    session_id: str
    checkpoint_id: str
    covered_sequence: int
    order_store: OrderStore
    audit_trail: AuditTrail
    accounting_state: AccountingState
    processed_fill_ids: frozenset[str]
    fill_responses: tuple[ExecutionResponse, ...]
    risk_session: RiskSessionState
    id_generator: ClientOrderIdGenerator
    local_time_guard: LocalTimeGuard
    place_arrival_policy: PlaceArrivalPolicy = PlaceArrivalPolicy.HISTORICAL_REST


def _require(condition, message):
    if not condition:
        raise RecoveryStateError(message)


_START_V1 = frozenset({"version", "session_id", "cycle_id", "intent_record_id", "feedback_record_id",
                       "decision_processed_at_ms", "feedback_processed_at_ms"})
# v2: the feedback time is OBSERVED after Paper advances; START declares only the cutoff and its evidence.
_START_V2 = frozenset({"version", "session_id", "cycle_id", "intent_record_id", "feedback_record_id",
    "decision_processed_at_ms", "decision_clock", "previous_frontier_ms", "target_exchange_ms",
    "routing_budget_ms", "feedback_deadline_monotonic_ns", "compensation_ms", "publication_delay_ms",
    "qualification_ref", "completeness_ref"})
_CLOCK_KEYS = frozenset({"wall_ns", "monotonic_before_ns", "monotonic_after_ns"})
NS_PER_MS = 1_000_000


def _clock_observation(value, name):
    _require(type(value) is dict and set(value) == _CLOCK_KEYS
             and all(type(item) is int and item >= 0 for item in value.values())
             and value["monotonic_after_ns"] >= value["monotonic_before_ns"], f"invalid {name} Clock observation")
    return value


def _validate_start_v2(start):
    for name in ("previous_frontier_ms", "target_exchange_ms", "routing_budget_ms",
                 "feedback_deadline_monotonic_ns", "compensation_ms", "publication_delay_ms"):
        _require(type(start[name]) is int and start[name] >= 0, f"invalid cycle {name}")
    for name in ("qualification_ref", "completeness_ref"):
        _validate_text(start[name], name)
    decision = _clock_observation(start["decision_clock"], "decision")
    _require(start["previous_frontier_ms"] < start["target_exchange_ms"], "cycle frontier must advance")
    _require(decision["monotonic_before_ns"] + start["routing_budget_ms"] * NS_PER_MS
             <= start["feedback_deadline_monotonic_ns"], "feedback deadline precedes routing deadline")


def _validate_feedback_v2(start, feedback):
    """Observed feedback must follow the declared cutoff, in order and inside both deadlines."""
    _require(type(feedback.get("clock")) is dict
             and set(feedback["clock"]) == {"route_ready", "route_end", "feedback"}, "invalid feedback Clock evidence")
    ready, end, observed = (_clock_observation(feedback["clock"][name], name)
                            for name in ("route_ready", "route_end", "feedback"))
    decision = start["decision_clock"]
    route_deadline = decision["monotonic_before_ns"] + start["routing_budget_ms"] * NS_PER_MS
    _require(type(feedback.get("feedback_processed_at_ms")) is int
             and feedback["feedback_processed_at_ms"] >= start["decision_processed_at_ms"],
             "observed feedback precedes the decision")
    _require(decision["monotonic_after_ns"] <= ready["monotonic_before_ns"]
             and ready["monotonic_after_ns"] <= end["monotonic_before_ns"]
             and end["monotonic_after_ns"] <= observed["monotonic_before_ns"], "cycle Clock observations are not ordered")
    _require(end["monotonic_after_ns"] <= route_deadline
             and observed["monotonic_after_ns"] <= start["feedback_deadline_monotonic_ns"],
             "cycle Clock observation exceeds its declared deadline")


def feedback_time(start, feedback):
    """Local feedback time by payload version: v1 declared by START, v2 observed in FEEDBACK."""
    return start["feedback_processed_at_ms"] if start["version"] == 1 else feedback["feedback_processed_at_ms"]


# Pure functions of one exact record: its canonical prefix row, decoded Risk
# decision and checkpoint state digest. Storage is still re-read and every byte
# of the prefix is still hashed; a changed record is a different key.
_RECORD_CANONICAL = VerifiedMemo(64 * 1024 * 1024)
_RECORD_DECISIONS = VerifiedMemo(32 * 1024 * 1024)
_RECORD_DIGESTS = VerifiedMemo(32 * 1024 * 1024)


class _PrefixDigest:
    """Stream the exact v1 canonical root; each checked row is hashed once."""

    def __init__(self):
        self._hash = hashlib.sha256(b'{"records":[')
        self._count = 0

    def add(self, item):
        if self._count:
            self._hash.update(b',')
        self._hash.update(_RECORD_CANONICAL.get(record_key(item), lambda: _canonical_payload(dict(
            sequence=item.sequence, session_id=item.session_id, record_id=item.record_id, event_type=item.event_type,
            correlation_id=item.correlation_id, payload_json=item.payload_json,
            schema_version=item.schema_version)).encode("utf-8"), 2 * len(item.payload_json)))
        self._count += 1

    def digest(self):
        prefix = self._hash.copy()
        prefix.update(b']}')
        return prefix.hexdigest()


def _prefix_digest(records):
    prefix = _PrefixDigest()
    for item in records:
        prefix.add(item)
    return prefix.digest()


def _state(store, audit, accounting, fills, risk_session, generator, guard):
    _require(type(fills) is frozenset, "processed_fill_ids must be frozenset")
    _require(all(key == order.client_order_id and order.symbol == accounting.symbol
                 for key, order in store.orders_by_client_id.items()), "invalid client index or order symbol")
    indexed = [order for order in store.orders_by_client_id.values() if order.exchange_order_id is not None]
    expected_index = {order.exchange_order_id: order.client_order_id for order in indexed}
    _require(len(expected_index) == len(indexed) and store.client_id_by_exchange_id == expected_index,
             "inconsistent or duplicate exchange index")
    return dict(
        orders=[_order(store.orders_by_client_id[key]) for key in sorted(store.orders_by_client_id)],
        exchange_index=dict(sorted(store.client_id_by_exchange_id.items())),
        audit=[codec.audit_payload(entry) for entry in audit.entries()],
        accounting=codec.accounting_payload(accounting), processed_fill_ids=sorted(fills),
        risk_session=codec.session_payload(risk_session),
        id_generator=dict(prefix=generator.prefix, next_sequence=generator.next_sequence),
        last_local_ms=guard.last_local_ms,
    )


def record_session_genesis(
    journal, *, session_id, genesis_id, order_store, audit_trail, accounting_state,
    processed_fill_ids, risk_session, fee_schedule, id_generator, local_time_guard, trial=None,
    place_arrival_policy=PlaceArrivalPolicy.HISTORICAL_REST,
):
    """Record a new, initially empty OMS/audit/dedup session once.

    Preserve the returned immutable JournalRecord outside the journal as the
    caller's verified initial reference. A self-described DB alone is not an
    attestation. Initial Accounting, Risk latch/baselines and ID/time are explicit.
    An optional declared trial contract (D1.4B-5) joins the fingerprinted
    configuration; without it the payload is byte-identical to before.
    """
    _require(not journal.read_records(), "genesis requires an empty journal")
    _require(not order_store.orders_by_client_id and not order_store.client_id_by_exchange_id
             and not audit_trail.entries() and processed_fill_ids == frozenset(), "genesis requires empty OMS/audit/dedup")
    risk_session.__post_init__()
    accounting_state.__post_init__()
    fee_schedule.__post_init__()
    configuration = dict(risk_config=codec.config_payload(risk_session.risk_config),
                         fee_schedule=dict(maker_rate=str(fee_schedule.maker_rate), taker_rate=str(fee_schedule.taker_rate)),
                         decimal_context=codec.context_payload())
    _require(type(place_arrival_policy) is PlaceArrivalPolicy, "explicit PlaceArrivalPolicy required")
    if place_arrival_policy is not PlaceArrivalPolicy.HISTORICAL_REST:
        configuration["place_arrival_policy"] = place_arrival_policy.value
    if trial is not None:
        _require(type(trial) is dict, "trial contract must be a JSON object")
        configuration["trial"] = trial
    return journal.append(session_id=session_id, record_id=genesis_id, event_type="SESSION_GENESIS",
        correlation_id=session_id, payload=dict(version=1, session_id=session_id,
            configuration=configuration, configuration_fingerprint=codec.digest(configuration),
            initial_state=_state(order_store, audit_trail, accounting_state, processed_fill_ids,
                                 risk_session, id_generator, local_time_guard)))


def _genesis(records, reference, config):
    _require(type(reference) is JournalRecord, "verified_genesis must be the externally retained JournalRecord")
    _require(bool(records) and records[0] == reference, "missing or incompatible verified SESSION_GENESIS")
    _require(reference.sequence == 1 and reference.event_type == "SESSION_GENESIS"
             and reference.correlation_id == reference.session_id, "invalid SESSION_GENESIS identity")
    payload = json.loads(reference.payload_json)
    _require(set(payload) == {"version", "session_id", "configuration", "configuration_fingerprint", "initial_state"}
             and type(payload["version"]) is int and payload["version"] == 1
             and payload["session_id"] == reference.session_id, "invalid genesis schema")
    configuration = payload["configuration"]
    _require(configuration["risk_config"] == codec.config_payload(config), "verified RiskConfig differs from genesis")
    _require(codec.digest(configuration) == payload["configuration_fingerprint"], "configuration fingerprint mismatch")
    _require({"risk_config", "fee_schedule", "decimal_context"} <= set(configuration)
             <= {"risk_config", "fee_schedule", "decimal_context", "trial", "place_arrival_policy"},
             "unknown restoration configuration")
    PlaceArrivalPolicy(configuration.get("place_arrival_policy", PlaceArrivalPolicy.HISTORICAL_REST.value))
    _require("trial" not in configuration or type(configuration["trial"]) is dict, "invalid trial contract")
    state = payload["initial_state"]
    _require(not state["orders"] and not state["exchange_index"] and not state["audit"]
             and state["processed_fill_ids"] == [], "unsupported nonempty initial OMS/audit/dedup")
    codec.accounting(state["accounting"])
    codec.session(state["risk_session"], config)
    ClientOrderIdGenerator(**state["id_generator"])
    codec.arithmetic_context(configuration["decimal_context"])
    return payload


def _history(records, reference, config, *, allow_pending=False, allow_incomplete=False, _cursor=None):
    """Inspection may expose an unfinished tail, never skip structural checks."""
    genesis = _genesis(records, reference, config)
    completed, checkpoints, cycle_ids = [], [], set()
    previous_latch = codec.latch(genesis["initial_state"]["risk_session"]["latch"])
    previous_time = genesis["initial_state"]["last_local_ms"]
    stage, start, prepared, feedback = "START", None, None, None
    cycle_version = None
    prefix, checkpoint_version, audit_entries = _PrefixDigest(), None, []
    offset = 0
    if _cursor:
        _require(_cursor['reference'] == reference and _cursor['configuration'] == codec.config_payload(config),
                 'incremental history binding differs')
        (offset, completed, checkpoints, cycle_ids, previous_latch, previous_time, stage, start, prepared,
         feedback, cycle_version, prefix, checkpoint_version, audit_entries) = _cursor['state']
        _require(offset <= len(records) and records[offset-1] == _cursor['last_record'], 'incremental prefix coverage differs')
    for index in range(offset, len(records)):
        record = records[index]
        _require(record.sequence == index + 1 and record.session_id == reference.session_id,
                 "journal sequence gap or foreign session")
        if index == 0:
            prefix.add(record)
            continue
        payload = json.loads(record.payload_json)
        if stage == "START":
            _require(record.event_type == "RECOVERY_CYCLE_STARTED", "expected cycle start; unknown or duplicate checkpoint")
            version = payload.get("version") if type(payload) is dict else None
            _require(type(version) is int and version in (1, 2) and cycle_version in (None, version),
                     "unknown or mixed cycle payload versions")
            cycle_version = version
            _require(set(payload) == (_START_V1 if version == 1 else _START_V2), "invalid cycle start schema")
            _require(payload["cycle_id"] == record.correlation_id and payload["cycle_id"] not in cycle_ids
                     and payload["session_id"] == record.session_id, "invalid or repeated cycle identity")
            for name in ("cycle_id", "intent_record_id", "feedback_record_id"):
                _validate_text(payload[name], name)
            for name in ("decision_processed_at_ms",) + (("feedback_processed_at_ms",) if version == 1 else ()):
                _require(type(payload[name]) is int and payload[name] >= 0, "invalid cycle timestamp")
            if version == 1:
                _require(payload["feedback_processed_at_ms"] >= payload["decision_processed_at_ms"], "cycle time regression")
            else:
                _validate_start_v2(payload)
            _require(previous_time is None or payload["decision_processed_at_ms"] >= previous_time, "local clock regressed")
            if version == 1:
                previous_time = payload["feedback_processed_at_ms"]
            cycle_ids.add(payload["cycle_id"])
            start, stage = payload, "PREPARED"
        elif stage == "PREPARED":
            _require(record.event_type == "OMS_PREPARED_BATCH" and record.record_id == start["intent_record_id"]
                     and record.correlation_id == start["cycle_id"], "missing or unbound prepared batch")
            _require(payload["payload_version"] == 1 and payload["session_id"] == record.session_id
                     and payload["batch_id"] == record.record_id and payload["decision_id"] == start["cycle_id"]
                     and payload["decision_processed_at_ms"] == start["decision_processed_at_ms"], "prepared metadata mismatch")
            _require(payload["risk"] is not None, "restoration requires explicit Risk-enabled history")
            decision = payload["risk"]["decision"]
            _require(decision["evaluated_at_ms"] == start["decision_processed_at_ms"], "Risk evaluation time mismatch")
            next_latch = _RECORD_DECISIONS.get(record_key(record), lambda: codec.risk_decision(decision),
                                               len(record.payload_json)).next_latch
            phases = tuple(LatchPhase)
            _require(phases.index(next_latch.phase) >= phases.index(previous_latch.phase)
                     and next_latch.last_evaluated_at_ms == start["decision_processed_at_ms"], "incompatible RiskLatch progression")
            if previous_latch.phase is not LatchPhase.NORMAL:
                _require(next_latch.triggered_at_ms == previous_latch.triggered_at_ms
                         and set(previous_latch.trigger_codes) <= set(next_latch.trigger_codes), "lost Risk hard-stop provenance")
            previous_latch = next_latch
            prepared, stage = payload, "FEEDBACK"
        elif stage == "FEEDBACK":
            _require(record.event_type == "PAPER_FEEDBACK_OBSERVED" and record.record_id == start["feedback_record_id"]
                     and record.correlation_id == start["cycle_id"], "missing or unbound feedback batch")
            _require(payload["version"] == start["version"] and payload["session_id"] == record.session_id
                     and payload["feedback_batch_id"] == record.record_id and payload["observing_cycle_id"] == start["cycle_id"],
                     "feedback metadata mismatch")
            if start["version"] == 1:
                _require(payload["feedback_processed_at_ms"] == start["feedback_processed_at_ms"], "feedback metadata mismatch")
            else:
                _validate_feedback_v2(start, payload)
                previous_time = payload["feedback_processed_at_ms"]
            feedback, stage = payload, "CHECKPOINT"
            completed.append((start, prepared, feedback))
        else:
            _require(record.event_type == "RECOVERY_STATE_CHECKPOINT", "expected checkpoint; unresolved cycle")
            _require(set(payload) == {"version", "session_id", "checkpoint_id", "covered_sequence",
                "last_completed_cycle_id", "configuration_fingerprint", "covered_prefix_sha256", "state", "state_sha256"}, "invalid checkpoint schema")
            version = payload["version"]
            if type(version) is not int or version not in (1, 2) or checkpoint_version not in (None, version):
                raise JournalCompatibilityError("unknown or mixed checkpoint payload versions")
            checkpoint_version = version
            _require(payload["checkpoint_id"] == record.record_id and payload["session_id"] == record.session_id
                     and payload["last_completed_cycle_id"] == record.correlation_id == start["cycle_id"]
                     and type(payload["covered_sequence"]) is int and payload["covered_sequence"] == record.sequence - 1,
                     "checkpoint identity or coverage mismatch")
            _require(payload["configuration_fingerprint"] == genesis["configuration_fingerprint"]
                     and payload["covered_prefix_sha256"] == prefix.digest()
                     and payload["state_sha256"] == _RECORD_DIGESTS.get(record_key(record),
                         lambda: codec.digest(payload["state"]), len(record.payload_json)), "checkpoint digest/configuration mismatch")
            if version == 2:
                state = payload["state"]
                _require(type(state) is dict and set(state) == {"audit", "owners_sha256"}, "invalid compact state schema")
                _require(type(state["owners_sha256"]) is str and len(state["owners_sha256"]) == 64
                         and all(value in "0123456789abcdef" for value in state["owners_sha256"]), "invalid owner witness")
                delta = state["audit"]
                _require(type(delta) is dict and set(delta) == {"from_entry", "to_entry", "entries"}
                         and type(delta["from_entry"]) is int and type(delta["to_entry"]) is int
                         and type(delta["entries"]) is list and delta["from_entry"] == len(audit_entries)
                         and delta["to_entry"] == delta["from_entry"] + len(delta["entries"]), "audit delta coverage mismatch")
                audit_entries.extend(delta["entries"])
            checkpoints.append((record, payload))
            stage = "START"
        prefix.add(record)
    if stage != "START" and not allow_incomplete and not (allow_pending and stage == "CHECKPOINT"):
        raise RecoveryIncompleteError(f"unresolved journal tail: waiting for {stage}")
    if _cursor is not None:
        _cursor.update(reference=reference, configuration=codec.config_payload(config), last_record=records[-1],
            prefix=prefix,
            state=(len(records), completed, checkpoints, cycle_ids, previous_latch, previous_time, stage, start,
                   prepared, feedback, cycle_version, prefix, checkpoint_version, audit_entries))
    if checkpoints and checkpoint_version == 2:
        # Expand only the latest candidate, after validating each stored delta.
        record, payload = checkpoints[-1]
        checkpoints = checkpoints[:-1] + [(record, dict(payload, state=dict(payload["state"], audit=audit_entries)))]
    return genesis, completed, checkpoints, stage


def _verified_history(journal, reference, config, **kwargs):
    records = journal.verified_records()
    cursor = None if journal._verified_prefix is None else journal._verified_prefix.history
    try:
        return records, _history(records, reference, config, _cursor=cursor, **kwargs)
    except BaseException:
        if cursor is not None:
            cursor.clear()
            journal.close()
        raise


def _verified_projection(prefix):
    if prefix is None or prefix.restore is None:
        return None
    previous, cycles, audit_count, witness = prefix.restore
    record = prefix.records[previous.covered_sequence]
    payload = json.loads(record.payload_json)
    _require(record.event_type == 'RECOVERY_STATE_CHECKPOINT' and record.record_id == previous.checkpoint_id,
             'acceleration checkpoint binding differs')
    durable_witness = payload['state']['owners_sha256'] if payload['version']==2 else codec.digest(payload['state'])
    _require(witness == durable_witness, 'acceleration witness differs from durable checkpoint')
    return prefix.restore


def begin_recovery_cycle(journal, verified_config, *, verified_genesis, start_record_id, cycle_id,
                         intent_record_id, feedback_record_id, decision_processed_at_ms,
                         feedback_processed_at_ms=None, clock_evidence=None):
    """Commit a marker BEFORE all cycle mutations; never calls OMS or Paper.

    The serial caller must install real R1-D/E callbacks using these exact IDs
    and times, then checkpoint only after carrying the completed result. Every
    mutation on the covered owners must obey this discipline. No process lock
    or interlock on legacy APIs is supplied.
    Exactly one of feedback_processed_at_ms (v1, declared) or clock_evidence
    (v2: CycleClock.start_evidence(); the feedback time is observed later and
    journalled with FEEDBACK) is required. A session never mixes versions.
    """
    records, (genesis, history, _, _) = _verified_history(journal, verified_genesis, verified_config)
    for value, name in ((cycle_id, "cycle_id"), (intent_record_id, "intent_record_id"), (feedback_record_id, "feedback_record_id")):
        _validate_text(value, name)
    _require((feedback_processed_at_ms is None) != (clock_evidence is None),
             "exactly one of declared feedback time or Clock evidence is required")
    version = 1 if clock_evidence is None else 2
    _require(not history or history[-1][0]["version"] == version, "unknown or mixed cycle payload versions")
    if version == 1:
        _require(type(decision_processed_at_ms) is int and type(feedback_processed_at_ms) is int
                 and 0 <= decision_processed_at_ms <= feedback_processed_at_ms, "invalid cycle time")
    else:
        _require(type(decision_processed_at_ms) is int and decision_processed_at_ms >= 0, "invalid cycle time")
    _require(cycle_id not in {item[0]["cycle_id"] for item in history}, "cycle identity already completed")
    previous_time = (feedback_time(history[-1][0], history[-1][2]) if history
                     else genesis["initial_state"]["last_local_ms"])
    _require(previous_time is None or decision_processed_at_ms >= previous_time, "cycle time regression")
    identifiers = (start_record_id, intent_record_id, feedback_record_id)
    _require(len(set(identifiers)) == 3 and not set(identifiers) & {item.record_id for item in records}, "cycle record IDs must be distinct and unused")
    declared = (dict(feedback_processed_at_ms=feedback_processed_at_ms) if version == 1
                else dict(clock_evidence))
    payload = dict(version=version, session_id=verified_genesis.session_id, cycle_id=cycle_id,
        intent_record_id=intent_record_id, feedback_record_id=feedback_record_id,
        decision_processed_at_ms=decision_processed_at_ms, **declared)
    _require(set(payload) == (_START_V1 if version == 1 else _START_V2), "invalid cycle start schema")
    if version == 2:
        _validate_start_v2(payload)
    return journal.append(session_id=verified_genesis.session_id, record_id=start_record_id,
        event_type="RECOVERY_CYCLE_STARTED", correlation_id=cycle_id, payload=payload)


def _fill_registry(history, session_id):
    registry = {}
    for _, _, feedback in history:
        for encoded in feedback["execution_responses"]:
            observed = codec.response(encoded)
            _require(_response(observed) == encoded, "invalid response schema or numeric representation")
            if observed.response_type is not ExecutionResponseType.FILL_RECEIVED:
                continue
            identity = dict(encoded, session_id=session_id)
            identity.pop("processed_at_ms")  # observation time is not execution identity
            if observed.fill_id in registry:
                _require(registry[observed.fill_id][0] == identity, "incompatible global fill identity/ownership/payload")
            else:
                registry[observed.fill_id] = (identity, observed)
    return tuple(registry[key][1] for key in sorted(registry))


def _restore_state(state, genesis, history, config, session_id, checkpoint_id, covered_sequence, *, compact=False,
                   _verified_previous=None):
    """Verify the acquired evidence with frozen transitions on NEW local owners."""
    keys = {"audit", "owners_sha256"} if compact else {
        "orders", "exchange_index", "audit", "accounting", "processed_fill_ids",
        "risk_session", "id_generator", "last_local_ms"}
    _require(set(state) == keys, "invalid owner state schema")
    initial = genesis["initial_state"]
    configuration = genesis["configuration"]
    accounting = codec.accounting(initial["accounting"])
    fees = FeeSchedule(**{name: Decimal(value) for name, value in configuration["fee_schedule"].items()})
    generator = ClientOrderIdGenerator(**initial["id_generator"])
    store, audit, guard, fills = OrderStore(), AuditTrail(), LocalTimeGuard(), frozenset()
    if initial["last_local_ms"] is not None:
        guard.accept(initial["last_local_ms"])
    audit_offset, cycle_offset = 0, 0
    previous_registry = {}
    if _verified_previous is not None:
        previous, cycle_offset, audit_offset, witness = _verified_previous
        _require(previous.session_id == session_id and cycle_offset <= len(history), 'incremental projection binding differs')
        actual_previous = _state(previous.order_store, previous.audit_trail, previous.accounting_state,
            previous.processed_fill_ids, previous.risk_session, previous.id_generator, previous.local_time_guard)
        _require(codec.digest(actual_previous) == witness, 'verified acceleration owners changed')
        store, audit, accounting, fills, generator, guard = (previous.order_store, previous.audit_trail,
            previous.accounting_state, previous.processed_fill_ids, previous.id_generator, previous.local_time_guard)
        _require(state['audit'][:audit_offset] == actual_previous['audit'], 'committed audit prefix changed')
        for response in previous.fill_responses:
            encoded = dict(_response(response), session_id=session_id)
            encoded.pop('processed_at_ms')
            previous_registry[response.fill_id] = (encoded, response)
    commands, responses, action_times = [], [], set()
    new_history = history[cycle_offset:]
    for start, batch, feedback in new_history:
        local_feedback = feedback_time(start, feedback)
        guard.accept(start["decision_processed_at_ms"])
        guard.accept(local_feedback)
        action_times.add((start["cycle_id"], start["decision_processed_at_ms"]))
        _require(batch["risk"]["decision"]["symbol"] == accounting.symbol, "Risk symbol mismatch")
        commands += [(start["cycle_id"], start["decision_processed_at_ms"], value) for value in batch["commands"]]
        responses += [replace(codec.response(value), processed_at_ms=local_feedback)
                      for value in feedback["execution_responses"]]
    for response in _fill_registry(new_history, session_id):
        encoded = dict(_response(response), session_id=session_id)
        encoded.pop('processed_at_ms')
        if response.fill_id in previous_registry:
            _require(previous_registry[response.fill_id][0] == encoded, 'incompatible global fill identity/ownership/payload')
        else:
            previous_registry[response.fill_id] = (encoded, response)
    registry = tuple(previous_registry[key][1] for key in sorted(previous_registry))
    command_index, response_index, pending_update, planned = 0, 0, None, []
    with localcontext(codec.arithmetic_context(configuration["decimal_context"])):
        for encoded in state["audit"][audit_offset:]:
            entry = codec.audit_entry(encoded)
            _require(codec.audit_payload(entry) == encoded, "audit is not a complete canonical DTO")
            if pending_update is not None:
                _require(entry.event_type is AuditEventType.ORDER_STATE_UPDATED
                         and (entry.decision_id, entry.recorded_at_ms, entry.order_state) == pending_update,
                         "missing or inconsistent audit state update")
                pending_update = None
            elif entry.event_type is AuditEventType.ACTION_PLANNED:
                _require(not planned and (entry.decision_id, entry.recorded_at_ms) in action_times, "unbound action or unfinished plan")
                planned = list(entry.plan.commands)
            elif entry.event_type is AuditEventType.COMMAND_PREPARED:
                _require(command_index < len(commands) and bool(planned), "extra or unplanned prepared command")
                cycle, timestamp, command = commands[command_index]
                expected = codec.prepared(command)
                _require((entry.decision_id, entry.recorded_at_ms) == (cycle, timestamp)
                         and codec.prepared_payload(entry.prepared_command) == command
                         and entry.prepared_command.command == planned.pop(0), "prepared command/provenance mismatch")
                if expected.command.command_type.value == "PLACE":
                    applied = prepare_place_command(expected.command, store, generator, timestamp)
                else:
                    applied = prepare_cancel_command(expected.command, store, timestamp)
                _require(codec.prepared_payload(applied) == command, "prepared state differs from frozen projection")
                pending_update = (cycle, timestamp, applied.order)
                command_index += 1
            elif entry.event_type is AuditEventType.EXECUTION_RESPONSE_RECEIVED:
                _require(not planned and response_index < len(responses)
                         and entry.execution_response == responses[response_index]
                         and entry.recorded_at_ms == entry.execution_response.processed_at_ms, "response omitted/reordered or remap mismatch")
                _require(entry.decision_id == audit.resolve_response_decision_id(entry.execution_response), "wrong response origin")
                applied = apply_execution_response(entry.execution_response, store, fills)
                fills = applied.processed_fill_ids
                accounting = apply_execution_result(accounting, applied, fees)
                pending_update = (entry.decision_id, entry.recorded_at_ms, applied.order)
                response_index += 1
            else:
                raise RecoveryStateError("unpaired audit state update")
            audit.append(entry)
    _require(pending_update is None and not planned and command_index == len(commands)
             and response_index == len(responses), "incomplete audit application")
    expected_session = dict(initial["risk_session"], latch=history[-1][1]["risk"]["decision"]["next_latch"])
    risk_session = codec.session(expected_session if compact else state["risk_session"], config)
    _require(codec.session_payload(risk_session) == expected_session, "Risk latch or original baseline mismatch")
    _require({value.fill_id for value in registry} == set(fills), "fill registry and OMS dedup disagree")
    actual = _state(store, audit, accounting, fills, risk_session, generator, guard)
    _require(codec.digest(actual) == state["owners_sha256"] if compact else actual == state,
             "snapshot owners/indices/accounting/IDs/clock disagree with frozen projection")
    return RestoredOwners(session_id, checkpoint_id, covered_sequence, store, audit, accounting,
                          fills, registry, risk_session, generator, guard,
                          PlaceArrivalPolicy(configuration.get("place_arrival_policy", PlaceArrivalPolicy.HISTORICAL_REST.value)))


def record_state_checkpoint(
    journal, verified_config, *, verified_genesis, checkpoint_id, completed_step,
    order_store, audit_trail, accounting_state, processed_fill_ids, risk_session, id_generator, local_time_guard,
    payload_version=1,
):
    """Acquire under serial ownership AFTER all completed-result snapshots are carried.

    Default: validate every covered batch against the full live audit using
    frozen local transitions. The explicit verified-prefix mode reuses isolated
    verification owners anchored to their durable checkpoint; it applies only
    new audit entries, then checks the SAME complete live state and witness.
    Neither mode snapshots unfinished applications or calls any Paper API.

    Version 1 retains the original full snapshots. Explicit version 2 stores
    an audit delta and a witness of the SAME fully validated live owners. A
    session cannot mix versions; no existing record is rewritten.
    """
    records, (genesis, history, checkpoints, stage) = _verified_history(
        journal, verified_genesis, verified_config, allow_pending=True)
    if type(payload_version) is not int or payload_version not in (1, 2) or (
            checkpoints and checkpoints[-1][1]["version"] != payload_version):
        raise JournalCompatibilityError("unknown or mixed checkpoint payload versions")
    _require(stage == "CHECKPOINT" and type(completed_step) is PaperClosedLoopStepResult, "no completed pending cycle")
    start, prepared, feedback = history[-1]
    _require(completed_step.decision_result.risk_result is not None
             and completed_step.decision_result.risk_result.decision_id == start["cycle_id"]
             and [codec.prepared_payload(value) for value in completed_step.decision_result.oms_result.prepared_commands] == prepared["commands"]
             and [_response(value) for value in completed_step.feedback_result.advance_result.execution_responses] == feedback["execution_responses"]
             and completed_step.feedback_result.advance_result.final_time_ms == feedback["final_time_ms"], "completed result is not bound to pending journal cycle")
    _require(accounting_state is completed_step.feedback_result.accounting_state
             and processed_fill_ids is completed_step.feedback_result.processed_fill_ids
             and risk_session is completed_step.next_risk_session, "completed Accounting/dedup/Risk snapshots were not carried")
    _require(codec.config_payload(risk_session.risk_config) == genesis["configuration"]["risk_config"]
             and codec.context_payload() == genesis["configuration"]["decimal_context"], "live configuration/context drift")
    state = _state(order_store, audit_trail, accounting_state, processed_fill_ids, risk_session, id_generator, local_time_guard)
    acceleration = journal._verified_prefix
    restored = _restore_state(state, genesis, history, verified_config, verified_genesis.session_id,
        checkpoint_id, records[-1].sequence, _verified_previous=_verified_projection(acceleration))
    if payload_version == 2:
        previous_audit = checkpoints[-1][1]["state"]["audit"] if checkpoints else []
        audit_entries = state["audit"]
        _require(audit_entries[:len(previous_audit)] == previous_audit, "committed audit prefix changed")
        state = dict(owners_sha256=codec.digest(state), audit=dict(
            from_entry=len(previous_audit), to_entry=len(audit_entries), entries=audit_entries[len(previous_audit):]))
    record = journal.append(session_id=verified_genesis.session_id, record_id=checkpoint_id,
        event_type="RECOVERY_STATE_CHECKPOINT", correlation_id=start["cycle_id"], payload=dict(version=payload_version,
            session_id=verified_genesis.session_id, checkpoint_id=checkpoint_id, covered_sequence=records[-1].sequence,
            last_completed_cycle_id=start["cycle_id"], configuration_fingerprint=genesis["configuration_fingerprint"],
            covered_prefix_sha256=(_prefix_digest(records) if acceleration is None else acceleration.history['prefix'].digest()),
            state=state, state_sha256=codec.digest(state)))
    if acceleration is not None:
        witness = codec.digest(_state(restored.order_store, restored.audit_trail, restored.accounting_state,
            restored.processed_fill_ids, restored.risk_session, restored.id_generator, restored.local_time_guard))
        acceleration.restore = (restored, len(history), len(restored.audit_trail.entries()), witness)
        acceleration.projection_cycles += 1
    return record


def restore_owners(journal_path, verified_config: RiskConfig, *, verified_genesis: JournalRecord) -> RestoredOwners:
    """Open/validate all records and restore a historical checkpoint candidate.

    Missing genesis/checkpoint, any tail, unknown record, inconsistent fill or
    projection rejects restoration. The verified genesis must come from the
    trusted initial producer, not be obtained from this unverified journal.
    The result contains mutable owners for isolated verification/reconstruction;
    it does not authorize their operational use.
    No Paper, reconciliation, global context mutation or Gate authorization.
    """
    path = Path(journal_path)
    if not path.is_file():
        raise RecoveryIncompleteError("journal is absent")
    try:
        with DurableJournal(path) as journal:
            records = journal.read_records()
        genesis, history, checkpoints, _ = _history(records, verified_genesis, verified_config)
        if not checkpoints:
            raise RecoveryIncompleteError("no completed checkpoint; not an empty restored session")
        record, payload = checkpoints[-1]
        return _restore_state(payload["state"], genesis, history, verified_config, record.session_id,
                              record.record_id, payload["covered_sequence"], compact=payload["version"] == 2)
    except RecoveryStateError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
        raise RecoveryStateError("invalid restoration evidence") from error
