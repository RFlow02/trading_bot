"""Coherent logical checkpoints and isolated restoration; Paper is never restored."""

from bisect import bisect_right
from functools import lru_cache
import copy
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
from recovery.recovery_files import checkpoint_v3 as v3
from recovery.recovery_files.epoch_journal import (
    GENESIS_CLOCK_KEYS, START_V3_EXTRA, TRANSITION, ClockCursor, EpochJournalError)
from recovery.recovery_files.succession_contract import SuccessionContractError, validate_contract
from recovery.recovery_files.evidence_segments import (
    SEGMENT_SEALED, EvidenceSegmentError, SegmentCursor, validate_segment_policy)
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
_START_V3 = _START_V2 | START_V3_EXTRA  # multi-epoch Clock: v2 plus the epoch binding (epoch_journal.py)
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
    """Stream the exact v1 canonical root; each checked row is hashed once.

    memo=False (bounded v3 cursor): every row is seen once, so the shared
    memo would only retain memory."""

    def __init__(self, memo=True):
        self._hash = hashlib.sha256(b'{"records":[')
        self._count = 0
        self._memo = memo

    def add(self, item):
        if self._count:
            self._hash.update(b',')
        compute = lambda: _canonical_payload(dict(
            sequence=item.sequence, session_id=item.session_id, record_id=item.record_id, event_type=item.event_type,
            correlation_id=item.correlation_id, payload_json=item.payload_json,
            schema_version=item.schema_version)).encode("utf-8")
        self._hash.update(_RECORD_CANONICAL.get(record_key(item), compute, 2 * len(item.payload_json))
                          if self._memo else compute())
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
    place_arrival_policy=PlaceArrivalPolicy.HISTORICAL_REST, checkpoint_version=2, clock=None,
    evidence_segments=None, succession_contract=None,
):
    """Record a new, initially empty OMS/audit/dedup session once.

    clock (STARK_MULTI_EPOCH_CLOCK_V1 only): the GENESIS v2 Clock fields of
    epoch_journal.genesis_clock; requires checkpoint v4. Without it: payload v1, unchanged.
    evidence_segments (D-LR-10, multi-epoch only): the declared segment policy that admits
    EVIDENCE_SEGMENT_SEALED control records. Without it the GENESIS is byte-identical to before.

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
    _require(type(checkpoint_version) is int and checkpoint_version in (2, 3, 4), "invalid genesis checkpoint version")
    if checkpoint_version in (3, 4):
        configuration["checkpoint_version"] = checkpoint_version
    if trial is not None:
        _require(type(trial) is dict, "trial contract must be a JSON object")
        configuration["trial"] = trial
    if clock is not None:
        _require(type(clock) is dict and set(clock) == GENESIS_CLOCK_KEYS and checkpoint_version == 4
                 and getattr(journal, "epoch_container", False), "the multi-epoch Clock requires v4 in a container-4 journal")
        configuration.update(clock)
        try:
            ClockCursor(session_id, configuration)
        except EpochJournalError as error:
            raise RecoveryStateError(str(error)) from error
    else:
        _require(not getattr(journal, "epoch_container", False), "a container-4 journal requires the multi-epoch Clock")
    if evidence_segments is not None:
        _require(clock is not None, "evidence segments require the multi-epoch Clock")
        try:
            configuration["evidence_segments"] = dict(validate_segment_policy(evidence_segments))
        except EvidenceSegmentError as error:
            raise RecoveryStateError(str(error)) from error
    if succession_contract is not None:  # opt-in, multi-epoch only; absent = byte-identical GENESIS
        _require(clock is not None, "a succession contract requires the multi-epoch Clock")
        try:
            configuration["succession_contract"] = dict(validate_contract(dict(succession_contract)))
        except SuccessionContractError as error:
            raise RecoveryStateError(str(error)) from error
    return journal.append(session_id=session_id, record_id=genesis_id, event_type="SESSION_GENESIS",
        correlation_id=session_id, payload=dict(version=1 if clock is None else 2, session_id=session_id,
            configuration=configuration, configuration_fingerprint=codec.digest(configuration),
            initial_state=_state(order_store, audit_trail, accounting_state, processed_fill_ids,
                                 risk_session, id_generator, local_time_guard)))


@lru_cache(maxsize=8)
def _clock_genesis_verified(session_id, payload_json):
    """Pure re-derivation of the GENESIS v2 Clock (descriptors, policy, root) from immutable record text.

    Only successes are cached (a refusal raises and is recomputed every time); bounded to 8 GENESIS texts.
    """
    ClockCursor(session_id, json.loads(payload_json)["configuration"])
    return True


def _genesis(records, reference, config):
    _require(type(reference) is JournalRecord, "verified_genesis must be the externally retained JournalRecord")
    _require(bool(records) and records[0] == reference, "missing or incompatible verified SESSION_GENESIS")
    _require(reference.sequence == 1 and reference.event_type == "SESSION_GENESIS"
             and reference.correlation_id == reference.session_id, "invalid SESSION_GENESIS identity")
    payload = json.loads(reference.payload_json)
    _require(set(payload) == {"version", "session_id", "configuration", "configuration_fingerprint", "initial_state"}
             and type(payload["version"]) is int and payload["version"] in (1, 2)
             and payload["session_id"] == reference.session_id, "invalid genesis schema")
    configuration = payload["configuration"]
    _require(configuration["risk_config"] == codec.config_payload(config), "verified RiskConfig differs from genesis")
    _require(codec.digest(configuration) == payload["configuration_fingerprint"], "configuration fingerprint mismatch")
    known = {"risk_config", "fee_schedule", "decimal_context", "trial", "place_arrival_policy", "checkpoint_version"}
    _require({"risk_config", "fee_schedule", "decimal_context"} <= set(configuration)
             <= (known | GENESIS_CLOCK_KEYS | {"evidence_segments", "succession_contract"} if payload["version"] == 2
                 else known),
             "unknown restoration configuration")
    if "succession_contract" in configuration:  # opt-in inventory carry / flat USDT rebind
        try:
            validate_contract(configuration["succession_contract"])
        except SuccessionContractError as error:
            raise RecoveryStateError(str(error)) from error
    if "evidence_segments" in configuration:  # D-LR-10: the declared policy that admits segment seals
        try:
            validate_segment_policy(configuration["evidence_segments"])
        except EvidenceSegmentError as error:
            raise RecoveryStateError(str(error)) from error
    if payload["version"] == 2:  # STARK_MULTI_EPOCH_CLOCK_V1: every Clock descriptor and the root are re-derived
        try:
            _clock_genesis_verified(reference.session_id, reference.payload_json)
        except EpochJournalError as error:
            raise RecoveryStateError(str(error)) from error
    _require("checkpoint_version" not in configuration or
             (type(configuration["checkpoint_version"]) is int and configuration["checkpoint_version"] in (3, 4)),
             "invalid declared checkpoint version")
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


def _v3_scan():
    """Accumulators recomputed while scanning v3 checkpoints (counts, chains, deltas)."""
    return dict(audit_count=0, audit_chain=v3.EMPTY_CHAIN, closed_count=0, closed_chain=v3.EMPTY_CHAIN, segments=[])


def _scan_v3_checkpoint(state, scan):
    """Validate one v3 delta against the running accumulators and fold it in."""
    _require(type(state) is dict and set(state) == {"audit", "closed", "chains", "owners_sha256"}, "invalid v3 state schema")
    _require(v3.is_chain(state["owners_sha256"]), "invalid owner witness")
    delta, closed, chains = state["audit"], state["closed"], state["chains"]
    _require(type(delta) is dict and set(delta) == {"from_entry", "to_entry", "entries"}
             and type(delta["from_entry"]) is int and type(delta["to_entry"]) is int
             and type(delta["entries"]) is list and delta["from_entry"] == scan["audit_count"]
             and delta["to_entry"] == delta["from_entry"] + len(delta["entries"])
             and all(type(entry) is dict for entry in delta["entries"]), "audit delta coverage mismatch")
    _require(type(closed) is dict and set(closed) == {"from_record", "to_record", "records"}
             and type(closed["from_record"]) is int and type(closed["to_record"]) is int
             and type(closed["records"]) is list and closed["from_record"] == scan["closed_count"]
             and closed["to_record"] == closed["from_record"] + len(closed["records"]), "closed delta coverage mismatch")
    try:
        for record in closed["records"]:
            v3.validate_closed_record(record)
        audit_chain = v3.chain_all(scan["audit_chain"], v3.AUDIT_DOMAIN, delta["entries"])
        closed_chain = v3.chain_all(scan["closed_chain"], v3.CLOSED_DOMAIN, closed["records"])
    except v3.CheckpointV3Error as error:
        raise RecoveryStateError(str(error)) from error
    _require(chains == dict(audit=audit_chain, closed=closed_chain), "v3 accumulator chain mismatch")
    scan.update(audit_count=delta["to_entry"], audit_chain=audit_chain, closed_count=closed["to_record"],
                closed_chain=closed_chain)
    scan["segments"].append((delta["entries"], closed["records"]))


def _history(records, reference, config, *, allow_pending=False, allow_incomplete=False, _cursor=None, _bounded=False):
    """Inspection may expose an unfinished tail, never skip structural checks.

    _bounded (v3 online cursor only): the cursor keeps the last cycle and
    checkpoint plus counts and chains instead of every payload, and the
    latest candidate is not expanded.
    """
    genesis = _genesis(records, reference, config)
    completed, checkpoints, cycle_ids = [], [], set()
    previous_latch = codec.latch(genesis["initial_state"]["risk_session"]["latch"])
    previous_time = genesis["initial_state"]["last_local_ms"]
    stage, start, prepared, feedback = "START", None, None, None
    cycle_version = None
    prefix, checkpoint_version, audit_entries = _PrefixDigest(memo=not _bounded), None, []
    def memo(cache, record, compute):
        return cache.get(record_key(record), compute, len(record.payload_json)) if not _bounded else compute()
    scan = _v3_scan()
    offset = 0
    # Full-history (offline) lookups of the multi-epoch replay: one index pass per history call, built on
    # first use, instead of one linear scan per lookup (quadratic over long journals). Same answers.
    lookup_index = {}

    def indexed():
        if not lookup_index:
            ids, commands = {}, {}
            for i in range(1, len(records)):
                record = records[i]
                ids[record.record_id] = i
                if record.event_type == 'OMS_PREPARED_BATCH':
                    for command in json.loads(record.payload_json)['commands']:
                        positions = commands.setdefault((command['command_type'], command['order']['client_order_id']), [])
                        if not positions or positions[-1] != i:
                            positions.append(i)
            lookup_index.update(ids=ids, commands=commands)
        return lookup_index

    def epoch_records(index):
        position = indexed()['ids'].get(f"{reference.session_id}:epoch:{index}")
        _require(position is not None, "historical epoch record is absent")
        record = records[position]
        return record, records[record.sequence]

    def command_records(kind, client_id, before):
        """The latest PREPARED batch with this command before `before` (and its START)."""
        positions = indexed()['commands'].get((kind, client_id), ())
        k = bisect_right(positions, min(before - 2, len(records) - 1)) - 1
        if k < 0:
            return None
        return json.loads(records[positions[k] - 1].payload_json), json.loads(records[positions[k]].payload_json)
    lookup_command = _cursor.get('command_lookup') if _cursor is not None else None
    lookup_epoch = _cursor.get("epoch_lookup") if _cursor is not None else None
    # Built once per history: an incremental call resumes the verified cursor kept in its state instead
    # (the GENESIS binding is re-checked below). Rebuilding it on every call re-derived root and identities.
    resuming = bool(_cursor and "state" in _cursor)
    clock = (ClockCursor(reference.session_id, genesis["configuration"], epoch_record_lookup=lookup_epoch or epoch_records, command_lookup=lookup_command or command_records)
             if genesis["version"] == 2 and not resuming else None)
    if clock is not None and "evidence_segments" in genesis["configuration"]:
        clock.segments = SegmentCursor(reference.session_id, genesis["configuration"]["evidence_segments"])
    # v4: cycle identity uniqueness is asked of the verified journal index, not of a retained set.
    cycle_unique = _cursor.get("cycle_unique") if _cursor is not None else None
    if resuming:
        _require(_cursor['reference'] == reference and _cursor['configuration'] == codec.config_payload(config),
                 'incremental history binding differs')
        (offset, completed, checkpoints, cycle_ids, previous_latch, previous_time, stage, start, prepared,
         feedback, cycle_version, prefix, checkpoint_version, audit_entries, scan, clock) = _cursor['state']
        _require(offset <= len(records) and records[offset-1] == _cursor['last_record'], 'incremental prefix coverage differs')
    for index in range(offset, len(records)):
        record = records[index]
        _require(record.sequence == index + 1 and record.session_id == reference.session_id,
                 "journal sequence gap or foreign session")
        if index == 0:
            prefix.add(record)
            continue
        payload = json.loads(record.payload_json)
        if stage == "START" and record.event_type == TRANSITION:
            # Multi-epoch Clock control record: only between cycles, verified, no economic delta.
            _require(clock is not None, "unknown control record in a single-epoch session")
            previous_record = records[index - 1]
            try:
                clock.on_transition(record, payload, previous_record=previous_record,
                                    previous_payload=json.loads(previous_record.payload_json),
                                    prefix_digest=prefix.digest(), genesis_record=records[0])
            except EpochJournalError as error:
                raise RecoveryStateError(str(error)) from error
            prefix.add(record)
            continue
        if stage == "START" and record.event_type == SEGMENT_SEALED:
            # D-LR-10 control record: between cycles, right after a checkpoint, no economic delta.
            segments = getattr(clock, "segments", None)
            _require(segments is not None, "unknown control record in a session without evidence segments")
            try:
                segments.on_seal(record, payload, previous_record=records[index - 1])
            except EvidenceSegmentError as error:
                raise RecoveryStateError(str(error)) from error
            prefix.add(record)
            continue
        if stage == "START":
            _require(record.event_type == "RECOVERY_CYCLE_STARTED", "expected cycle start; unknown or duplicate checkpoint")
            version = payload.get("version") if type(payload) is dict else None
            _require(type(version) is int and version in (1, 2, 3) and cycle_version in (None, version)
                     and (version == 3) == (clock is not None), "unknown or mixed cycle payload versions")
            cycle_version = version
            _require(set(payload) == {1: _START_V1, 2: _START_V2, 3: _START_V3}[version], "invalid cycle start schema")
            _require(payload["cycle_id"] == record.correlation_id and payload["session_id"] == record.session_id
                     and (cycle_unique(payload["cycle_id"], record.sequence) if cycle_unique is not None
                          else payload["cycle_id"] not in cycle_ids), "invalid or repeated cycle identity")
            for name in ("cycle_id", "intent_record_id", "feedback_record_id"):
                _validate_text(payload[name], name)
            for name in ("decision_processed_at_ms",) + (("feedback_processed_at_ms",) if version == 1 else ()):
                _require(type(payload[name]) is int and payload[name] >= 0, "invalid cycle timestamp")
            if version == 1:
                _require(payload["feedback_processed_at_ms"] >= payload["decision_processed_at_ms"], "cycle time regression")
            else:
                _validate_start_v2(payload)
            if version == 3:
                try:
                    clock.on_start(payload)
                except EpochJournalError as error:
                    raise RecoveryStateError(str(error)) from error
            _require(previous_time is None or payload["decision_processed_at_ms"] >= previous_time, "local clock regressed")
            if version == 1:
                previous_time = payload["feedback_processed_at_ms"]
            if cycle_unique is None:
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
            next_latch = memo(_RECORD_DECISIONS, record, lambda: codec.risk_decision(decision)).next_latch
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
                if start["version"] == 3:
                    try:
                        clock.on_feedback(start, payload)
                    except EpochJournalError as error:
                        raise RecoveryStateError(str(error)) from error
                previous_time = payload["feedback_processed_at_ms"]
            feedback, stage = payload, "CHECKPOINT"
            completed.append((start, prepared, feedback))
        else:
            _require(record.event_type == "RECOVERY_STATE_CHECKPOINT", "expected checkpoint; unresolved cycle")
            _require(set(payload) == {"version", "session_id", "checkpoint_id", "covered_sequence",
                "last_completed_cycle_id", "configuration_fingerprint", "covered_prefix_sha256", "state", "state_sha256"}, "invalid checkpoint schema")
            version = payload["version"]
            if type(version) is not int or version not in (1, 2, 3, 4) or checkpoint_version not in (None, version):
                raise JournalCompatibilityError("unknown or mixed checkpoint payload versions")
            checkpoint_version = version
            _require(genesis["configuration"].get("checkpoint_version", version) == version,
                     "checkpoint version differs from GENESIS")
            _require(payload["checkpoint_id"] == record.record_id and payload["session_id"] == record.session_id
                     and payload["last_completed_cycle_id"] == record.correlation_id == start["cycle_id"]
                     and type(payload["covered_sequence"]) is int and payload["covered_sequence"] == record.sequence - 1,
                     "checkpoint identity or coverage mismatch")
            _require(payload["configuration_fingerprint"] == genesis["configuration_fingerprint"]
                     and payload["covered_prefix_sha256"] == prefix.digest()
                     and payload["state_sha256"] == memo(_RECORD_DIGESTS, record,
                         lambda: codec.digest(payload["state"])), "checkpoint digest/configuration mismatch")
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
            elif version in (3, 4):  # v4: the v3 state, physically bounded owners
                _scan_v3_checkpoint(payload["state"], scan)
            checkpoints.append((record, payload))
            stage = "START"
        prefix.add(record)
    if stage != "START" and not allow_incomplete and not (allow_pending and stage == "CHECKPOINT"):
        raise RecoveryIncompleteError(f"unresolved journal tail: waiting for {stage}")
    if _cursor is not None:
        _cursor.update(reference=reference, configuration=codec.config_payload(config), last_record=records[-1],
            prefix=prefix, clock=clock,
            state=(len(records), completed, checkpoints, cycle_ids, previous_latch, previous_time, stage, start,
                   prepared, feedback, cycle_version, prefix, checkpoint_version, audit_entries, scan, clock))
        if _bounded:
            _require(checkpoint_version in (None, 3, 4), "bounded history requires v3 or v4 checkpoints")
            # Bounded memory: completed cycles and checkpoints are summarized by counts.
            _cursor["completed_count"] = _cursor.get("completed_count", 0) + len(completed) - (1 if _cursor.get("kept_cycle") else 0)
            _cursor["checkpoint_count"] = _cursor.get("checkpoint_count", 0) + len(checkpoints) - (1 if _cursor.get("kept_checkpoint") else 0)
            _cursor["kept_cycle"], _cursor["kept_checkpoint"] = bool(completed), bool(checkpoints)
            del completed[:-1], checkpoints[:-1], scan["segments"][:]
            return genesis, completed, checkpoints, stage
    if checkpoints and checkpoint_version in (3, 4):
        record, payload = checkpoints[-1]
        entries = [entry for audit, _ in scan["segments"] for entry in audit]
        checkpoints = checkpoints[:-1] + [(record, dict(payload, state=dict(payload["state"], audit=entries,
                                                                               closed_segments=list(scan["segments"]))))]
    if checkpoints and checkpoint_version == 2:
        # Expand only the latest candidate, after validating each stored delta.
        record, payload = checkpoints[-1]
        checkpoints = checkpoints[:-1] + [(record, dict(payload, state=dict(payload["state"], audit=audit_entries)))]
    return genesis, completed, checkpoints, stage


def cycle_identity_check(connection_lookup):
    """v4: a cycle ID is unique iff its only CYCLE index fact is this START record."""
    def unique(cycle_id, sequence):
        first, last = connection_lookup("CYCLE", cycle_id, latest=False), connection_lookup("CYCLE", cycle_id, latest=True)
        return first is not None and first[0] == last[0] == sequence
    return unique


def _bounded_prefix(journal):
    """The v3 bounded prefix of this journal, or None."""
    from recovery.recovery_files.journal_prefix import BoundedJournalPrefix
    prefix = journal._verified_prefix
    return prefix if isinstance(prefix, BoundedJournalPrefix) else None


def _verified_history(journal, reference, config, **kwargs):
    bounded = _bounded_prefix(journal)
    if bounded is not None:
        try:
            bounded.check()
            if "epoch_lookup" not in bounded.history:
                def epoch_records(index):
                    record = journal.record_for_id(f"{reference.session_id}:epoch:{index}")
                    return record, journal.record_at(record.sequence + 1)
                bounded.history["epoch_lookup"] = epoch_records
            if 'command_lookup' not in bounded.history:
                def command_records(kind, client, before):
                    row=journal.index_lookup(kind,client,before=before)
                    if row is None:return None
                    prepared=journal.record_at(row[0]);start=journal.record_at(row[0]-1)
                    return json.loads(start.payload_json),json.loads(prepared.payload_json)
                bounded.history['command_lookup']=command_records
            records = bounded.window()
            result = _history(records, reference, config, _cursor=bounded.history, _bounded=True, **kwargs)
            bounded.trim()
            return records, result
        except BaseException:
            bounded.history.clear()
            journal.close()
            raise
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
    version = 1 if clock_evidence is None else 3 if "epoch_id" in clock_evidence else 2
    _require(not history or history[-1][0]["version"] == version, "unknown or mixed cycle payload versions")
    if version == 1:
        _require(type(decision_processed_at_ms) is int and type(feedback_processed_at_ms) is int
                 and 0 <= decision_processed_at_ms <= feedback_processed_at_ms, "invalid cycle time")
    else:
        _require(type(decision_processed_at_ms) is int and decision_processed_at_ms >= 0, "invalid cycle time")
    bounded = _bounded_prefix(journal)
    if journal.indexed:  # v4: SQLite indexes answer, no retained identity sets
        _require(journal.index_lookup("CYCLE", cycle_id) is None, "cycle identity already completed")
    else:
        completed_ids = bounded.history["state"][3] if bounded is not None else {item[0]["cycle_id"] for item in history}
        _require(cycle_id not in completed_ids, "cycle identity already completed")
    previous_time = (feedback_time(history[-1][0], history[-1][2]) if history
                     else genesis["initial_state"]["last_local_ms"])
    _require(previous_time is None or decision_processed_at_ms >= previous_time, "cycle time regression")
    identifiers = (start_record_id, intent_record_id, feedback_record_id)
    used_ids = (journal.existing_record_ids(identifiers) if journal.indexed
                else bounded.record_ids if bounded is not None else {item.record_id for item in records})
    _require(len(set(identifiers)) == 3 and not set(identifiers) & used_ids, "cycle record IDs must be distinct and unused")
    declared = (dict(feedback_processed_at_ms=feedback_processed_at_ms) if version == 1
                else dict(clock_evidence))
    payload = dict(version=version, session_id=verified_genesis.session_id, cycle_id=cycle_id,
        intent_record_id=intent_record_id, feedback_record_id=feedback_record_id,
        decision_processed_at_ms=decision_processed_at_ms, **declared)
    _require(set(payload) == {1: _START_V1, 2: _START_V2, 3: _START_V3}[version], "invalid cycle start schema")
    if version in (2, 3):
        _validate_start_v2(payload)
    clock = (bounded.history.get("clock") if bounded is not None else None)
    _require((version == 3) == (clock is not None), "cycle version differs from the session Clock contract")
    if version == 3:
        try:
            copy.deepcopy(clock).on_start(payload)  # fail before COMMIT; the authoritative check is the replay's
        except EpochJournalError as error:
            raise RecoveryStateError(str(error)) from error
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


def _project_audit(encoded_entries, store, audit, generator, fills, accounting, fees, commands, responses,
                   action_times, *, on_entry=None):
    """Apply canonical audit entries with the frozen OMS/Accounting transitions.

    Shared by the full replay and the incremental v3 checkpoints, so both verify
    every entry against the journaled commands/responses identically. The caller
    owns the Decimal context. on_entry(entry, applied) observes each applied entry.
    """
    command_index, response_index, pending_update, planned = 0, 0, None, []
    for encoded in encoded_entries:
        entry = codec.audit_entry(encoded)
        _require(codec.audit_payload(entry) == encoded, "audit is not a complete canonical DTO")
        applied = None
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
        if on_entry is not None:
            on_entry(entry, applied)
    _require(pending_update is None and not planned and command_index == len(commands)
             and response_index == len(responses), "incomplete audit application")
    return fills, accounting


def _compact_mode(version):
    """Checkpoint payload version -> _restore_state mode (v1 full, v2 compact, v3 bounded)."""
    return {1: False, 2: True, 3: 3, 4: 3}[version]  # v4 journals replay with the full v3 algorithm


def _restore_state(state, genesis, history, config, session_id, checkpoint_id, covered_sequence, *, compact=False,
                   _verified_previous=None):
    """Verify the acquired evidence with frozen transitions on NEW local owners."""
    if compact == 3:
        _require(_verified_previous is None, "v3 full replay never uses acceleration owners")
        return _restore_state_v3(state, genesis, history, config, session_id, checkpoint_id, covered_sequence)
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
    with localcontext(codec.arithmetic_context(configuration["decimal_context"])):
        fills, accounting = _project_audit(state["audit"][audit_offset:], store, audit, generator, fills, accounting,
                                           fees, commands, responses, action_times)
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


def _touched_ids(entry):
    """Client IDs an applied audit entry can have mutated."""
    if entry.prepared_command is not None:
        return (entry.prepared_command.order.client_order_id,)
    if entry.execution_response is not None:
        return (entry.execution_response.client_order_id,)
    if entry.order_state is not None:
        return (entry.order_state.client_order_id,)
    return ()


def _fresh_owners(genesis):
    initial, configuration = genesis["initial_state"], genesis["configuration"]
    guard = LocalTimeGuard()
    if initial["last_local_ms"] is not None:
        guard.accept(initial["last_local_ms"])
    return dict(store=OrderStore(), audit=AuditTrail(), guard=guard, fills=frozenset(),
                accounting=codec.accounting(initial["accounting"]),
                generator=ClientOrderIdGenerator(**initial["id_generator"]),
                fees=FeeSchedule(**{name: Decimal(value) for name, value in configuration["fee_schedule"].items()}))


def _cycle_inputs(start, batch, feedback, symbol):
    local_feedback = feedback_time(start, feedback)
    _require(batch["risk"]["decision"]["symbol"] == symbol, "Risk symbol mismatch")
    commands = [(start["cycle_id"], start["decision_processed_at_ms"], value) for value in batch["commands"]]
    responses = [replace(codec.response(value), processed_at_ms=local_feedback) for value in feedback["execution_responses"]]
    return commands, responses, {(start["cycle_id"], start["decision_processed_at_ms"])}


def _restore_state_v3(state, genesis, history, config, session_id, checkpoint_id, covered_sequence):
    """Full v3 replay from GENESIS: every cycle's audit segment, then its closed delta.

    Independent of any acceleration owner. Each RETIRE/REOPEN is checked against
    the projected owners at its own checkpoint boundary; the final owners must
    reproduce the stored v3 witness (working set, audit, closed and fill chains).
    """
    _require(set(state) == {"audit", "closed", "chains", "owners_sha256", "closed_segments"}, "invalid owner state schema")
    segments = state["closed_segments"]
    _require(len(segments) == len(history), "v3 checkpoint segments do not cover the history")
    owners = _fresh_owners(genesis)
    store, audit, guard, generator = owners["store"], owners["audit"], owners["guard"], owners["generator"]
    fills, accounting, fees = owners["fills"], owners["accounting"], owners["fees"]
    for start, _, feedback in history:
        guard.accept(start["decision_processed_at_ms"])
        guard.accept(feedback_time(start, feedback))
    registry = {response.fill_id: response for response in _fill_registry(history, session_id)}
    retired, closed_records, fill_chain, fill_count = {}, [], v3.EMPTY_CHAIN, 0
    with localcontext(codec.arithmetic_context(genesis["configuration"]["decimal_context"])):
        for (start, batch, feedback), (entries, records) in zip(history, segments):
            commands, responses, action_times = _cycle_inputs(start, batch, feedback, accounting.symbol)
            touched, new_fills = set(), []
            def observe(entry, applied):
                touched.update(_touched_ids(entry))
                if applied is not None and getattr(applied, "applied_fill", None) is not None:
                    new_fills.append(applied.applied_fill.fill_id)
            fills, accounting = _project_audit(entries, store, audit, generator, fills, accounting, fees,
                                               commands, responses, action_times, on_entry=observe)
            try:
                v3.apply_closed_records(store, retired, records, touched)
                for fill_id in new_fills:
                    fill_chain = v3.chain(fill_chain, v3.FILLS_DOMAIN, v3.fill_record(fill_id))
            except v3.CheckpointV3Error as error:
                raise RecoveryStateError(str(error)) from error
            fill_count += len(new_fills)
            closed_records += records
    expected_session = dict(genesis["initial_state"]["risk_session"], latch=history[-1][1]["risk"]["decision"]["next_latch"])
    risk_session = codec.session(expected_session, config)
    _require(codec.session_payload(risk_session) == expected_session, "Risk latch or original baseline mismatch")
    _require(set(registry) == set(fills) and fill_count == len(fills), "fill registry and OMS dedup disagree")
    full = _state(store, audit, accounting, fills, risk_session, generator, guard)  # full owner invariants
    working = set(store.orders_by_client_id) - set(retired)
    orders, index = v3.working_set_view(store, working)
    witness = v3.owners_witness(orders=orders, exchange_index=index, accounting=full["accounting"],
        risk_session=full["risk_session"], id_generator=full["id_generator"], last_local_ms=full["last_local_ms"],
        audit=(len(state["audit"]), v3.chain_all(v3.EMPTY_CHAIN, v3.AUDIT_DOMAIN, state["audit"])),
        closed=(len(closed_records), v3.chain_all(v3.EMPTY_CHAIN, v3.CLOSED_DOMAIN, closed_records)),
        fills=(fill_count, fill_chain))
    _require(codec.digest(witness) == state["owners_sha256"], "snapshot owners/indices/accounting/IDs/clock disagree with frozen projection")
    return RestoredOwners(session_id, checkpoint_id, covered_sequence, store, audit, accounting, fills,
                          tuple(registry[key] for key in sorted(registry)), risk_session, generator, guard,
                          PlaceArrivalPolicy(genesis["configuration"].get("place_arrival_policy",
                                                                           PlaceArrivalPolicy.HISTORICAL_REST.value)))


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
    bounded = _bounded_prefix(journal)
    if type(payload_version) is not int or payload_version not in (1, 2, 3, 4) or (
            checkpoints and checkpoints[-1][1]["version"] != payload_version) or (
            (payload_version in (3, 4)) != (bounded is not None)) or (payload_version == 4) != journal.indexed:
        raise JournalCompatibilityError("unknown or mixed checkpoint payload versions")
    _require(genesis["configuration"].get("checkpoint_version", payload_version) == payload_version,
             "checkpoint version differs from GENESIS")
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
    if bounded is not None:
        # v3 (G2): the bounded owners advance by this cycle only; same bindings above.
        _require(bounded.state is not None, "bounded checkpoint requires its verified owners")
        last = bounded.last
        _require(bounded.state.physical == (payload_version == 4), "v4 requires physically bounded owners")
        state = bounded.state.checkpoint_state(history[-1], dict(order_store=order_store, audit_trail=audit_trail,
            accounting_state=accounting_state, processed_fill_ids=processed_fill_ids, risk_session=risk_session,
            id_generator=id_generator, local_time_guard=local_time_guard), feedback_sequence=last.sequence)
        return journal.append(session_id=verified_genesis.session_id, record_id=checkpoint_id,
            event_type="RECOVERY_STATE_CHECKPOINT", correlation_id=start["cycle_id"], payload=dict(version=payload_version,
                session_id=verified_genesis.session_id, checkpoint_id=checkpoint_id, covered_sequence=last.sequence,
                last_completed_cycle_id=start["cycle_id"], configuration_fingerprint=genesis["configuration_fingerprint"],
                covered_prefix_sha256=bounded.history["prefix"].digest(), state=state, state_sha256=codec.digest(state)))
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
                              record.record_id, payload["covered_sequence"], compact=_compact_mode(payload["version"]))
    except RecoveryStateError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as error:
        raise RecoveryStateError("invalid restoration evidence") from error
