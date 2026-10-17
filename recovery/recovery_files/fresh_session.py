"""Owned, journalled fresh Paper sessions; no restoration or same-session resume."""

from contextlib import closing
import copy
from dataclasses import asdict, dataclass, replace
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from time import perf_counter_ns
from threading import get_ident
from uuid import uuid4

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.causal_clock import CycleClock, TimedMarketEvent, TimedProfile
from integration.integration_files.epoch_clock import (
    EpochCycleClock, EpochQualification, EpochTimedProfile, ExchangeEpoch, SessionLocalClock, epoch_id as derive_epoch_id,
    observation_payload)
from integration.integration_files.timing_envelope import _timing_envelope
from integration.integration_files.paper_closed_loop import (PaperClosedLoopStepResult, _run_paper_closed_loop_step,
                                                             run_paper_closed_loop_step)
from integration.integration_files.paper_simulation_runner import PaperSimulationStep, validate_simulation_plan
from integration.integration_files.risk_inputs_builder import build_risk_inputs, require_timed_health_config
from integration.integration_files.risk_gate import RiskOmsCycleResult
from integration.integration_files.venue_preflight import check_candidate
from integration.integration_files.risk_market_inputs import build_market_inputs
from integration.integration_files.risk_session_state import RiskSessionState, start_risk_session, validate_risk_mode
from market_data.market_files.mexc_feed_evidence import ReceiveClock, clock_anomalies
from oms.oms_files.action_planner import CommandType
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import DesiredOrderSet, ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig, create_paper_exchange
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, PaperEventType, PlaceArrivalPolicy
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig
from recovery.recovery_files.durable_journal import (read_only_journal_uri, DurableJournal, JournalRecord, _canonical_payload,
                                                     fetch_record, schema_version)
from recovery.recovery_files.journal_index import INDEXED_SCHEMA_VERSIONS, trade_key
from recovery.recovery_files.journal_seal import journal_seal
from recovery.recovery_files.epoch_journal import (
    TRANSITION, EpochJournalError, campaign_sha256, carry_orders, genesis_clock, manifest_digest, policy_sha256,
    validate_policy)
from recovery.recovery_files.evidence_segments import SEGMENT_SEALED, validate_segment_policy
from recovery.recovery_files import journal_codec
from recovery.recovery_files.feedback_batch_journal import make_journal_before_apply_feedback
from recovery.recovery_files.history_inspection import inspect_recovery_history, inspect_verified_prefix
from recovery.recovery_files.paper_reconciliation import ComparisonStatus, reconcile_paper_state, verified_pending_cancels
from recovery.recovery_files.prepared_batch_journal import make_journal_before_route, _risk
from recovery.recovery_files.session_ownership import SessionLease
from recovery.recovery_files.trial_contract import OpeningWindow, VenueContract, trial_payload
from recovery.recovery_files.succession_contract import (INVENTORY_HALT_FILE, INVENTORY_OUTCOME,
    SuccessionContractError, link_refusal, validate_contract)
from recovery.recovery_files.session_lineage import LINEAGE_FILE, SessionLineageError, verify_lineage, register_session
from recovery.recovery_files.state_bridge import (begin_recovery_cycle, record_session_genesis, record_state_checkpoint, _state,
                                                  _verified_history, cycle_identity_check, _genesis, RecoveryStateError)
from recovery.recovery_files.streaming_replay import StreamingVerifier, replay_journal
from recovery.recovery_files import checkpoint_v3 as v3
from recovery.recovery_files.bounded_state import BoundedOwners
from recovery.recovery_files import state_codec as codec
from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import HealthInputs, HealthState, LatchPhase, RiskAction, RiskDecision, SignalStatus, UnavailablePolicy
from recovery.recovery_files.health_evidence import TimedHealthPolicy, clock_health, stream_health, signal, compose_health
from market_data.market_files.mexc_causal_driver import MexcCausalDriver


class FreshSessionError(RuntimeError):
    """Fresh-session preconditions or coherent supervision cannot be established."""


@dataclass(frozen=True)
class SessionSnapshot:
    """Read-only observations; uncertain snapshots are not coherent restore state."""
    session_id: str
    journal_path: str
    completed_cycles: int
    state_json: str
    paper_orders: tuple
    execution_responses: tuple
    paper_time_ms: int
    paper_failed: bool
    execution_evidence_complete: bool
    last_checkpoint: JournalRecord | None
    quarantine_reason: str | None
    # PaperExchange's native diagnostic list, read-only: never fills, state or journal.
    unmodeled_fill_opportunities: tuple = ()


@dataclass(frozen=True)
class SessionProgress:
    """G2: the cheap subset of SessionSnapshot a cycle loop needs (no owner serialization)."""
    session_id: str
    journal_path: str
    completed_cycles: int
    paper_time_ms: int


@dataclass(frozen=True)
class TimedCycleResult:
    """Completed Clock-owned cycle. deferred_events return to the caller unowned:
    they were not scheduled and must be offered again, never backdated.
    opening describes the declared trial contract at D (None without one)."""
    step: PaperClosedLoopStepResult
    deferred_events: tuple
    opening: dict | None = None


@dataclass(frozen=True)
class TimedCycleSkipped:
    """No cycle started: no journal record, mutation or Paper advance happened.

    NO_ADVANCE: the conditional completeness cutoff cannot move the frontier yet.
    QUALIFICATION_EXPIRING: the Clock qualification cannot cover another cycle;
    the caller should halt cleanly. HEALTH_VETO: native Risk vetoed a flat,
    coherently reconciled session without execution effects. Its latch is
    unchanged. All offered events are returned unchanged for every skip.
    """
    reason: str
    deferred_events: tuple


@dataclass(frozen=True)
class ShadowObservation:
    """Diagnostics only: no execution authorization, checkpoint or frontier."""
    status: str
    decision: ReceiveClock
    reconciled_at: ReceiveClock
    health: HealthInputs | None
    risk_decision: RiskDecision | None
    market_json: str
    reconciliation_ns: int
    health_ns: int
    elapsed_ns: int


NS_PER_MS = 1_000_000


def _require(condition, message):
    if not condition:
        raise FreshSessionError(message)


def _save_new(path, payload):
    """Exclusive, synced control file; uncertainty never replaces old evidence."""
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(_canonical_payload(payload))
        output.flush()
        os.fsync(output.fileno())


def _health_config(config, *, timed=False):
    if timed:
        try:
            require_timed_health_config(config)
        except ValueError as error:
            raise FreshSessionError(str(error)) from error
        return
    # PAPER_V1 explicitly records unwired sources. A critical policy cannot
    # operate on these inputs; a RECORD_ONLY setting is never a health OK.
    for name in ("stream_failure", "reconciliation_mismatch", "exchange_clock_anomaly"):
        rule = getattr(config, name)
        _require(not rule.enabled or rule.unavailable_policy is UnavailablePolicy.RECORD_ONLY,
                 f"critical health source {name} is NOT_WIRED")


def _market_preflight(market, now, config, *, live=False, local_now=None, exchange_upper=None):
    """Offline: one shared simulation clock. live: local and exchange domains stay distinct.

    The snapshot cannot be after the local decision observation, and the ticker
    exchange time cannot exceed the Clock's upper bound; neither is compared
    with the (lagging) Paper frontier. Omitted bounds are checked per cycle.
    """
    if not live:
        _require(type(market.local_timestamp_ms) is int and market.local_timestamp_ms == now,
                 "fresh offline snapshot must use the owned current simulation time")
        _require(type(market.ticker_timestamp_ms) is int and 0 <= market.ticker_timestamp_ms <= now,
                 "ticker exchange time is outside the offline clock contract")
    if local_now is not None:
        _require(type(market.local_timestamp_ms) is int and 0 <= market.local_timestamp_ms <= local_now,
                 "market snapshot is after the local decision observation")
    if exchange_upper is not None:
        _require(type(market.ticker_timestamp_ms) is int and 0 <= market.ticker_timestamp_ms <= exchange_upper,
                 "ticker exchange time is after the Clock upper bound")
    readings = build_market_inputs(market)
    _require(readings.book_valid.status is SignalStatus.AVAILABLE and readings.book_valid.value,
             "market book is not usable")
    for name in ("ticker", "depth", "volatility", "trades"):
        reading = getattr(readings, "trade_age_ms" if name == "trades" else name + "_age_ms")
        rule = getattr(config, "stale_" + name)
        _require(not rule.enabled or rule.unavailable_policy is UnavailablePolicy.RECORD_ONLY
                 or reading.status is SignalStatus.AVAILABLE, f"critical {name} observation is unavailable")


def _verify_previous(root, config, initial_accounting, fee_schedule, succession_contract=None):
    """Only explicitly clean, flat, NORMAL prior sessions may precede a fresh one.

    No clean certificate after crash => deny, even if the journal ends in a CP.
    Certificates are control files produced here under the domain lease, not
    caller DTOs; trusted persistent domain/filesystem provenance is required.
    Opt-in (succession_contract.py): a CLEAN_WITH_INVENTORY predecessor (certificate v5) and the
    flat USDT rebind are admitted only for a successor whose own contract declares them; every
    historical link is judged by the contract its successor's GENESIS declared.
    """
    verified = {}
    for directory in root.iterdir():
        if directory.name in (".ownership.lock", LINEAGE_FILE):
            continue
        _require(directory.is_dir() and not directory.is_symlink() and directory.name.startswith("session-"),
                 "unrecognized entry in Paper session domain")
        clean, inventory = directory / "clean_halt.json", directory / INVENTORY_HALT_FILE
        _require(clean.is_file() != inventory.is_file() and not (directory / "quarantine.json").exists(),
                 "previous session is quarantined or unresolved; new session refused")
        certificate = clean if clean.is_file() else inventory
        data = json.loads(certificate.read_text(encoding="utf-8"))
        _require(type(data) is dict and type(data.get("version")) is int
                 and data["version"] in ((1, 2, 3, 4) if certificate == clean else (5,))
                 and set(data) == ({"version", "session_id", "genesis", "last_record"}
                     | ({"lineage_sha256"} if data["version"] >= 2 else set())
                     | ({"seal", "final_witness"} if data["version"] >= 3 else set())
                     | ({"last_checkpoint", "clock", "barrier_complete"} if data["version"] in (4, 5) else set())
                     | ({"outcome", "inventory_witness"} if data["version"] == 5 else set())),
                 "invalid clean-halt certificate")
        _require(data["version"] != 5 or data["outcome"] == INVENTORY_OUTCOME, "invalid inventory halt outcome")
        genesis, last = JournalRecord(**data["genesis"]), JournalRecord(**data["last_record"])
        _require(data["session_id"] == genesis.session_id and directory.name == "session-" + genesis.session_id,
                 "previous session identity differs")
        path = directory / "journal.sqlite3"
        payload = json.loads(genesis.payload_json)
        with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
            indexed = schema_version(connection) in INDEXED_SCHEMA_VERSIONS
            sealed = checkpoint_record = None
            # Container 4 is the multi-epoch Clock and only certificate 4 certifies it, and vice versa.
            _require((schema_version(connection) in (4, 7)) == (data["version"] in (4, 5)),
                     "clean-halt certificate and journal container versions differ")
            if indexed:  # v4: never materialize the history; ends and replay are streamed
                final = connection.execute("SELECT MAX(sequence) FROM journal_records").fetchone()[0]
                ends = (fetch_record(connection, 1), fetch_record(connection, final)) if final else ()
                single = final == 1
                if data["version"] in (3, 4, 5):
                    sealed = journal_seal(connection)  # D-LR-8: bytes only, no transition is re-executed
                if data["version"] in (4, 5):
                    reference = JournalRecord(**data["last_checkpoint"])
                    checkpoint_record = fetch_record(connection, reference.sequence)
                    _require(checkpoint_record == reference, "last execution checkpoint differs from the certificate")
            else:
                rows = DurableJournal._read_checked(connection)
                ends, single = ((rows[0], rows[-1]) if rows else ()), len(rows) == 1
        _require(bool(ends) and ends[0] == genesis and ends[1] == last, "previous journal changed after clean halt")
        _require(data["version"] < 3 or (indexed and not single), "a sealed clean halt requires a v4 journal with cycles")
        if indexed:
            _genesis((genesis,), genesis, config)  # same RiskConfig/fingerprint checks as the full inspection
            if data["version"] in (4, 5):
                _require(last == checkpoint_record
                         or (_seal_tail(last, checkpoint_record) and data["barrier_complete"] is None)
                         or _barrier_completed(last, checkpoint_record, data["barrier_complete"], json.loads(genesis.payload_json)["configuration"]),
                         "a final barrier without its verified completion proof is not clean")
            if data["version"] in (3, 4, 5):
                # D-LR-8: the halt replayed this exact journal; the seal binds its bytes and the
                # witness binds the final owners to the last checkpoint (offline: full replay).
                record = last if data["version"] == 3 else checkpoint_record
                checkpoint, witness = json.loads(record.payload_json), data["final_witness"]
                _require(sealed == data["seal"] and sealed["records"] == last.sequence
                         and record.event_type == "RECOVERY_STATE_CHECKPOINT" and checkpoint.get("version") == 4
                         and type(witness) is dict and codec.digest(witness) == checkpoint["state"]["owners_sha256"],
                         "sealed predecessor differs from its clean-halt certificate")
                working = witness["working_set"]
                owners = dict(orders=working["orders"], risk_session=working["risk_session"],
                              accounting=working["accounting"])
            elif single:
                owners = payload["initial_state"]
            else:
                replay = replay_journal(path, config, verified_genesis=genesis)
                owners = dict(orders=[dict(status=order.status.value) for order in replay.order_store.orders_by_client_id.values()],
                              risk_session=codec.session_payload(replay.risk_session),
                              accounting=codec.accounting_payload(replay.accounting_state))
        else:
            inspection = inspect_recovery_history(path, config, verified_genesis=genesis)
            _require(not inspection.tail_records, "previous session has an unresolved tail")
            owners = (payload["initial_state"] if single else inspection.candidate.read_snapshot()["owners"])
        contract = payload["configuration"].get("succession_contract")
        carried = (data["version"] == 5 and contract is not None and contract["inventory_carry"]
                   and codec.accounting(owners["accounting"]).base_quantity > 0
                   and data["inventory_witness"]["accounting"] == owners["accounting"])
        _require(not any(value["status"] not in ("FILLED", "CANCELLED", "REJECTED") for value in owners["orders"])
                 and owners["risk_session"]["latch"]["phase"] == "NORMAL"
                 and (codec.accounting(owners["accounting"]).base_quantity == 0 if data["version"] != 5 else carried),
                 "prior exposure or HARD_STOP is unresolved")
        _require(payload["configuration"]["fee_schedule"] == dict(
            maker_rate=str(fee_schedule.maker_rate), taker_rate=str(fee_schedule.taker_rate)),
            "prior clean fee configuration differs")
        initial = payload["initial_state"]["accounting"]
        codec.accounting(initial)  # validate complete native Accounting, not only quote balance
        verified[genesis.session_id] = dict(genesis=genesis, version=data["version"],
            lineage_sha256=data.get("lineage_sha256"), initial_accounting=initial, final_accounting=owners["accounting"],
            outcome=INVENTORY_OUTCOME if data["version"] == 5 else "CLEAN", contract=contract)
    try:
        links, expected_bytes = verify_lineage(root, verified)
    except SessionLineageError as error:
        raise FreshSessionError(str(error)) from error
    previous = None
    for link in links:
        current = verified[link["session_id"]]
        _require(previous is None or link_refusal(previous["final_accounting"], previous["outcome"],
                                                  current["initial_accounting"], current["contract"]) is None,
                 "historical accounting succession differs")
        previous = current
    refusal = None if previous is None else link_refusal(previous["final_accounting"], previous["outcome"],
                                                         codec.accounting_payload(initial_accounting), succession_contract)
    if previous is None and succession_contract is not None and initial_accounting.base_quantity != 0:
        refusal = "a first session starts flat: carried inventory needs a certified predecessor"
    _require(refusal is None, str(refusal))
    return links, expected_bytes


def inspect_successor(root, config, initial_accounting, fee_schedule, succession_contract=None):
    """Read-only: would a fresh session with this initial Accounting be admitted after the domain's history?

    The same predecessor verification initialize runs under the lease (no lease, no write, no
    authorization here): planners ask Recovery itself instead of re-implementing its rules.
    GENESIS re-runs it under the domain lease; this answer never authorizes anything.
    """
    return _verify_previous(Path(root), config, initial_accounting, fee_schedule, succession_contract)


def halt_certificate(directory):
    """The one terminal certificate of a halted session: clean_halt.json, or the opt-in inventory_halt.json."""
    directory = Path(directory)
    clean, inventory = directory / "clean_halt.json", directory / INVENTORY_HALT_FILE
    _require(clean.is_file() != inventory.is_file(), "exactly one halt certificate is required")
    return json.loads((clean if clean.is_file() else inventory).read_text(encoding="utf-8"))


def _seal_tail(last, checkpoint):
    """D-LR-10: the one evidence-segment seal right after the last checkpoint (no barrier, no proof)."""
    return last.event_type == SEGMENT_SEALED and last.sequence == checkpoint.sequence + 1


def _barrier_completed(last, checkpoint, proof, configuration):
    """Certificate 4 ending on a barrier: the record right after the checkpoint, completed within its deadline."""
    if last.event_type != TRANSITION or last.sequence != checkpoint.sequence + 1 or type(proof) is not dict:
        return False
    boundary = json.loads(last.payload_json)["boundary"]
    complete = proof.get("complete")
    try:
        local = SessionLocalClock.from_descriptor(configuration['local_clock'])
        ready = ReceiveClock(**boundary['ready'])
        observed = ReceiveClock(**complete)
        if (local.local_anomalies(local.anchor, observed) or local.local_anomalies(ready, observed)):
            return False
    except (ValueError, TypeError, KeyError):
        return False
    return (set(proof) == {"sequence", "transition_id", "complete"} and proof["sequence"] == last.sequence
            and proof["transition_id"] == last.record_id and type(complete) is dict
            and complete.get("monotonic_before_ns", -1) >= boundary["ready"]["monotonic_after_ns"]
            and complete.get("monotonic_after_ns", 2**63) <= boundary["commit_deadline_monotonic_ns"])


def verify_halted_session_offline(directory, config):
    """D-LR-8: the offline verification a sealed (version 3) clean halt still requires.

    Re-executes every transition from GENESIS (streaming replay) and requires the
    certificate's seal and final witness to be exactly what that replay produces.
    Required before a sealed session is declared economically valid.
    """
    directory = Path(directory)
    data = halt_certificate(directory)
    _require(type(data) is dict and data.get("version") in (3, 4, 5), "not a sealed clean halt")
    genesis = JournalRecord(**data["genesis"])
    try:
        replay = replay_journal(directory / "journal.sqlite3", config, verified_genesis=genesis)
    except RecoveryStateError as error:
        raise FreshSessionError("offline replay of the sealed session failed: " + str(error)) from error
    if replay.control_tail and replay.control_tail[-1].event_type == SEGMENT_SEALED:
        _require(data["version"] in (4, 5) and data.get("barrier_complete") is None
                 and _seal_tail(replay.control_tail[-1], replay.checkpoint_record), "sealed control tail is not a segment seal")
    elif replay.control_tail:
        _require(data["version"] in (4, 5) and _barrier_completed(replay.control_tail[-1], replay.checkpoint_record,
                 data.get("barrier_complete"), json.loads(genesis.payload_json)["configuration"]), "sealed control tail lacks a valid barrier completion")
    last_checkpoint = data["last_checkpoint"] if data["version"] in (4, 5) else data["last_record"]
    _require(data["version"] != 5 or (codec.accounting_payload(replay.accounting_state)
                                      == data["inventory_witness"]["accounting"]),
             "offline replay differs from the inventory witness")
    _require(data["version"] == 3 or (replay.clock == data["clock"] and (replay.control_tail[-1] if replay.control_tail
             else replay.checkpoint_record) == JournalRecord(**data["last_record"])),
             "offline Clock chain differs from the sealed clean halt")
    _require(replay.checkpoint_record == JournalRecord(**last_checkpoint) and replay.seal == data["seal"]
             and codec.digest(data["final_witness"]) == replay.witness_sha256,
             "offline replay differs from the sealed clean halt")
    return replay


class _FreshPaperSession:
    """Private owner graph. Journal, Paper, store, audit, IDs and guard are never exported."""

    def __init__(self, *, session_root, market_state, initial_exchange_ms, accounting_state,
                 risk_session, risk_control, fee_schedule, quote_config, instrument_constraints,
                 execution_constraints, inventory_config, latency_config,
                 volatility_config=None, sizing_config=None, timed_profile=None, market_data_source=None, health_policy=None,
                 opening_window=None, venue=None, place_arrival_policy=PlaceArrivalPolicy.HISTORICAL_REST,
                 incremental_recovery=False, checkpoint_version=2, evidence_segments=None, journal_dictionary=None,
                 succession_contract=None):
        self.lease = self.journal = self.directory = None
        self.succession_contract = None  # opt-in inventory carry / flat USDT rebind (succession_contract.py)
        self.evidence_segments = False  # D-LR-10: GENESIS declares a segment policy (opt-in, multi-epoch only)
        self.multi_epoch, self.barrier_proof = False, None
        self.last_cycle_completion = None
        self.opening_window, self.venue, self.openings_closed = None, None, False
        self.timed_profile = None
        self.market_data_source, self.health_policy = market_data_source, health_policy
        self.quarantine_reason = None
        self.completed_cycles = 0
        self.last_checkpoint = None
        self.stage = "INITIALIZATION"
        self.paper = None
        self._verifier = None  # D-LR-9: progressive independent verification (v4, opt-in by the caller)
        try:
            _require(type(place_arrival_policy) is PlaceArrivalPolicy, "explicit PlaceArrivalPolicy required")
            _require(type(incremental_recovery) is bool, "incremental_recovery must be bool")
            # v3 bounded checkpoints (G2) are an explicit opt-in on the incremental path only.
            _require(type(checkpoint_version) is int and checkpoint_version in (2, 3, 4)
                     and (checkpoint_version == 2 or incremental_recovery),
                     "checkpoint_version must be 2, or 3/4 with incremental_recovery")
            self.checkpoint_version = checkpoint_version
            _require(type(initial_exchange_ms) is int and initial_exchange_ms >= 0, "invalid initial exchange time")
            market = replace(market_state)
            validate_risk_mode(risk_session, risk_control)
            risk_control.__post_init__()
            for value, kind in ((accounting_state, AccountingState), (risk_session, RiskSessionState),
                    (fee_schedule, FeeSchedule), (quote_config, QuoteConfig), (instrument_constraints, InstrumentConstraints),
                    (execution_constraints, ExecutionConstraints), (inventory_config, InventoryConfig),
                    (latency_config, PaperLatencyConfig), (volatility_config, VolatilityConfig), (sizing_config, SizingConfig)):
                _require(isinstance(value, kind) or (value is None and kind in (VolatilityConfig, SizingConfig)),
                         f"explicit {kind.__name__} is required")
                if value is not None:
                    value.__post_init__()
            risk_session.risk_config.__post_init__()
            risk_session.latch.__post_init__()
            _require(risk_session.latch.phase is LatchPhase.NORMAL
                     and risk_session.latch.last_evaluated_at_ms is None, "initial RiskLatch must be explicit fresh NORMAL")
            _require(risk_session == start_risk_session(accounting_state, market, risk_session.risk_config,
                                                       risk_session.latch), "initial Risk baseline is inconsistent")
            _require(risk_session.baseline_equity_quote.status is SignalStatus.AVAILABLE, "initial equity is unavailable")
            _require(instrument_constraints == execution_constraints.quote_constraints, "constraint provenance differs")
            _health_config(risk_session.risk_config, timed=timed_profile is not None)
            _require(market_data_source is None or type(market_data_source) is MexcCausalDriver,
                     "explicit native MEXC causal source required")
            _require(health_policy is None or type(health_policy) is TimedHealthPolicy,
                     "explicit TimedHealthPolicy required")
            _require(timed_profile is None or type(timed_profile) in (TimedProfile, EpochTimedProfile),
                     "explicit TimedProfile is required")
            # STARK_MULTI_EPOCH_CLOCK_V1 (opt-in): one local time A0, renewable exchange epochs, checkpoint v4 only.
            self.multi_epoch = type(timed_profile) is EpochTimedProfile
            if self.multi_epoch:
                # The caller may retain the profile; its mutable policy must not alter a running session.
                owned_policy = copy.deepcopy(timed_profile.policy)
                timing = dict(publication_delay_ms=timed_profile.publication_delay_ms,
                    routing_budget_ms=timed_profile.routing_budget_ms, feedback_budget_ms=timed_profile.feedback_budget_ms,
                    max_step_ms=timed_profile.max_step_ms, latency=asdict(latency_config))
                # Runtime-owned immutable values join the Clock root before GENESIS.
                owned_policy['timing'] = timing
                timed_profile = replace(timed_profile, policy=owned_policy)
                _require(checkpoint_version == 4 and incremental_recovery,
                         "the multi-epoch Clock requires checkpoint v4 with incremental recovery")
                try:
                    validate_policy(timed_profile.policy, timed_profile.q0.qualification)
                except EpochJournalError as error:
                    raise FreshSessionError(str(error)) from error
            _require(evidence_segments is None or self.multi_epoch, "evidence segments require the multi-epoch Clock")
            # PROTOTYPE (opt-in): container 7, payloads compressed with the shipped dictionary of this digest.
            _require(journal_dictionary is None or (self.multi_epoch and type(journal_dictionary) is str),
                     "a journal dictionary (by digest) requires the multi-epoch Clock")
            codec_dictionary = None if journal_dictionary is None else journal_codec.dictionary_file(journal_dictionary)
            if evidence_segments is not None:
                evidence_segments = dict(validate_segment_policy(copy.deepcopy(evidence_segments)))
            if succession_contract is not None:
                _require(self.multi_epoch, "a succession contract requires the multi-epoch Clock")
                try:
                    succession_contract = dict(validate_contract(copy.deepcopy(succession_contract)))
                except SuccessionContractError as error:
                    raise FreshSessionError(str(error)) from error
            self.succession_contract = succession_contract
            _require(opening_window is None or type(opening_window) is OpeningWindow, "explicit OpeningWindow required")
            _require(venue is None or (type(venue) is VenueContract and timed_profile is not None),
                     "a venue contract requires a Clock-owned session")
            if opening_window is not None:
                opening_window.__post_init__()
            if venue is not None:
                venue.__post_init__()
                venue.require_execution_constraints(execution_constraints)
            self.opening_window, self.venue = opening_window, venue
            self.trial = trial_payload(opening_window, venue)
            if timed_profile is None:
                _market_preflight(market, initial_exchange_ms, risk_session.risk_config)
            else:
                # Same bounds as every cycle: the baseline snapshot and the initial frontier cannot lie
                # in the future of one original Clock observation, nor beyond the completeness cutoff.
                observed = timed_profile.clock_sampler()
                _require(type(observed) is ReceiveClock, "original Clock observation required")
                observed.__post_init__()
                qualification = (timed_profile.provisional_view() if self.multi_epoch else timed_profile.qualification)
                # Fail closed on a wall/monotonic incoherence or regression against the fixed anchor,
                # exactly as every CycleClock does for its decision observation.
                _require(not qualification.local_anomalies(qualification.anchor, observed),
                         "initial Clock regression or wall/monotonic disagreement")
                lower, _ = qualification.exchange_interval(observed.monotonic_before_ns)
                _require(initial_exchange_ms <= lower - timed_profile.publication_delay_ms,
                         "initial frontier is beyond the conditional completeness cutoff")
                _market_preflight(market, initial_exchange_ms, risk_session.risk_config, live=True,
                    local_now=qualification.local_ms(observed),
                    exchange_upper=qualification.exchange_interval(observed.monotonic_after_ns)[1])
            self.timed_profile = timed_profile
            # Timed initialization only bootstraps owners: no Health decision exists
            # before a current, genesis-bound reconciliation and its availability.
            self.initial_risk_decision = None
            if timed_profile is None:
                initial_inputs = build_risk_inputs(symbol=accounting_state.symbol, evaluated_at_ms=initial_exchange_ms,
                    market_state=market, accounting_state=accounting_state, active_orders=(), reject_timestamps_ms=(),
                    audit_entries=(), desired_orders=DesiredOrderSet(accounting_state.symbol, ()), latch=risk_session.latch,
                    control=risk_control, baseline_realized_pnl=risk_session.baseline_realized_pnl,
                    baseline_equity_quote=risk_session.baseline_equity_quote)
                self.initial_risk_decision = evaluate_risk(initial_inputs, risk_session.risk_config)
                _require(self.initial_risk_decision.action < RiskAction.VETO_NEW_ORDERS
                         and self.initial_risk_decision.next_latch.phase is LatchPhase.NORMAL,
                         "initial Risk evaluation does not authorize fresh operation")
            self.fixed = dict(fee_schedule=fee_schedule, quote_config=quote_config,
                instrument_constraints=instrument_constraints, execution_constraints=execution_constraints,
                inventory_config=inventory_config, latency_config=latency_config,
                volatility_config=volatility_config, sizing_config=sizing_config)
            self.accounting, self.risk, self.fills = accounting_state, risk_session, frozenset()
            self.lease = SessionLease(session_root)
            links, lineage_bytes = _verify_previous(self.lease.root, risk_session.risk_config, accounting_state, fee_schedule,
                                                    succession_contract)
            self.session_id = uuid4().hex
            directory = self.lease.root / ("session-" + self.session_id)
            directory.mkdir()  # exclusive registration; no identity retry/reuse
            self.directory = directory  # never quarantine somebody else's collision
            self.path = self.directory / "journal.sqlite3"
            _require(not self.path.exists(), "fresh journal path already exists")
            self.store, self.audit, self.ids, self.guard = OrderStore(), AuditTrail(), ClientOrderIdGenerator(self.session_id), LocalTimeGuard()
            self.paper = create_paper_exchange(SimulatedClock(initial_exchange_ms), EventQueue(),
                {accounting_state.symbol: execution_constraints}, self.session_id,
                **({} if place_arrival_policy is PlaceArrivalPolicy.HISTORICAL_REST
                   else dict(place_arrival_policy=place_arrival_policy)))
            _require(self.paper.execution_session_id == self.session_id and not self.paper.failed
                     and self.paper.orders_snapshot() == () and self.paper.execution_responses_snapshot() == ()
                     and self.paper.execution_evidence_complete and self.paper.current_time_ms == initial_exchange_ms
                     and self.paper.event_queue.peek_next() is None, "Paper is not a coherent fresh instance")
            self.initial_time = initial_exchange_ms
            # v4 (long-run): indexed journal schema 3, physically bounded owners.
            self.journal = DurableJournal(self.path, indexed=checkpoint_version == 4, epoch_container=self.multi_epoch,
                                          codec_dictionary=codec_dictionary)
            self.genesis = record_session_genesis(self.journal, session_id=self.session_id, genesis_id="genesis",
                fee_schedule=fee_schedule, trial=self.trial, place_arrival_policy=place_arrival_policy,
                checkpoint_version=checkpoint_version, **self.owners(),
                **(dict(clock=genesis_clock(self.session_id, timed_profile.local, timed_profile.q0, timed_profile.policy))
                   if self.multi_epoch else {}),
                **(dict(evidence_segments=evidence_segments) if evidence_segments is not None else {}),
                **(dict(succession_contract=succession_contract) if succession_contract is not None else {}))
            self.evidence_segments = evidence_segments is not None
            _require(json.loads(self.genesis.payload_json)["configuration"].get("trial") == self.trial,
                     "declared trial contract differs from GENESIS")
            with closing(sqlite3.connect(read_only_journal_uri(self.path), uri=True)) as connection:
                _require(DurableJournal._read_checked(connection) == (self.genesis,), "genesis COMMIT is not confirmed")
            if checkpoint_version in (3, 4):
                self.journal.enable_bounded_prefix()
                self.journal._verified_prefix.state = BoundedOwners(self.genesis, json.loads(self.genesis.payload_json),
                    risk_session.risk_config, journal=self.journal if checkpoint_version == 4 else None)
                if checkpoint_version == 4:
                    self.journal._verified_prefix.history["cycle_unique"] = cycle_identity_check(self.journal.index_lookup)
                    if self.multi_epoch:  # seed the bounded Clock cursor from the verified GENESIS v2
                        _verified_history(self.journal, self.genesis, risk_session.risk_config, allow_incomplete=True)
                    self.paper.bound_trade_ids(self._trade_durable)  # D-LR-6: trade ID history on disk
            elif incremental_recovery:
                self.journal.enable_verified_prefix()
            self.lease.require_owned()
            self.lineage_link = register_session(self.lease.root, links, lineage_bytes, self.genesis)
            self.require_operational()
        except BaseException:
            self.quarantine("INITIALIZATION_FAILED")
            raise

    def owners(self):
        return dict(order_store=self.store, audit_trail=self.audit, accounting_state=self.accounting,
            processed_fill_ids=self.fills, risk_session=self.risk, id_generator=self.ids, local_time_guard=self.guard)

    def require_operational(self):
        self.lease.require_owned()
        _require(self.journal is not None and self.quarantine_reason is None, "session is not operative")
        _require(not self.paper.failed and self.paper.execution_evidence_complete, "Paper is failed or evidence is incomplete")
        _require(self.paper.execution_session_id == self.session_id and self.ids.prefix == self.session_id
                 and self.genesis.session_id == self.session_id, "runtime session binding differs")
        _require(self.risk.latch.phase is LatchPhase.NORMAL, "HARD_STOP cannot authorize another cycle")
        _health_config(self.risk.risk_config, timed=self.timed_profile is not None)

    def execute(self, *, market_state, risk_control, decision_processed_at_ms,
                feedback_processed_at_ms, target_exchange_ms, market_events=()):
        self.stage = "PREFLIGHT"
        self.require_operational()
        _require(self.timed_profile is None, "offline cycles cannot run on a Clock-owned session")
        validate_risk_mode(self.risk, risk_control)
        risk_control.__post_init__()
        now = self.paper.current_time_ms
        market = replace(market_state)
        _require(market.symbol == self.accounting.symbol, "market symbol differs from owned accounting")
        _market_preflight(market, now, self.risk.risk_config)
        _require(decision_processed_at_ms == now and feedback_processed_at_ms == target_exchange_ms,
                 "fresh offline cycle must use the declared shared simulation clock")
        cycle_id, intent_id, feedback_id = self._cycle_ids()
        step = PaperSimulationStep(market, market_events, cycle_id, decision_processed_at_ms,
                                  feedback_processed_at_ms, target_exchange_ms, risk_control)
        validate_simulation_plan((step,), now, self.guard.last_local_ms)
        opening, _ = self._opening_status(decision_processed_at_ms)
        return self._cycle(market, risk_control, market_events, now, (cycle_id, intent_id, feedback_id),
            decision_processed_at_ms, start=dict(feedback_processed_at_ms=feedback_processed_at_ms),
            feedback_binding=dict(feedback_processed_at_ms=feedback_processed_at_ms),
            loop=dict(feedback_processed_at_ms=feedback_processed_at_ms, target_exchange_ms=target_exchange_ms),
            clock=None, openings=opening is None or opening["allowed"])

    def execute_timed(self, *, market_state, risk_control, market_events=()):
        return self._timed_preflight(market_state=market_state, risk_control=risk_control,
                                     market_events=market_events, shadow=False)

    def observe_shadow(self, *, market_state, risk_control):
        # Structural ban: even nonzero quote budgets cannot enter execution.
        self.require_operational()
        _require(type(self.market_data_source) is MexcCausalDriver and get_ident() == self.market_data_source._health_thread,
                 "Shadow requires the native feed publisher thread")
        _require(self.completed_cycles == 0 and (self.accounting.base_quantity == 0 or self._carried_genesis())
                 and not self.store.active_orders(self.accounting.symbol)
                 and self.paper.orders_snapshot() == () and self.paper.execution_responses_snapshot() == ()
                 and self.paper.event_queue.peek_next() is None, "Shadow requires effect-free genesis owners")
        return self._timed_preflight(market_state=market_state, risk_control=risk_control,
                                     market_events=(), shadow=True)

    def _carried_genesis(self):
        """Opt-in inventory carry: the GENESIS base itself is not an effect (owners still equal GENESIS)."""
        return (self.succession_contract is not None and self.succession_contract["inventory_carry"]
                and codec.accounting_payload(self.accounting)
                == json.loads(self.genesis.payload_json)["initial_state"]["accounting"])

    def _inventory_halt_admissible(self):
        """CLEAN_WITH_INVENTORY: base is the only open fact. Paper is checked here, before any quarantine."""
        return (self.succession_contract is not None and self.succession_contract["inventory_carry"]
                and self.multi_epoch and self.checkpoint_version == 4 and self.completed_cycles > 0
                and self.accounting.base_quantity > 0 and self.risk.latch.phase is LatchPhase.NORMAL
                and not self.paper.failed and self.paper.execution_evidence_complete)

    def _timed_preflight(self, *, market_state, risk_control, market_events, shadow):
        """One Clock-owned cycle. The session samples D, derives the frontier target,
        classifies events and owns the CycleClock; the caller supplies no times."""
        started = perf_counter_ns()
        self.stage = "PREFLIGHT"
        self.require_operational()
        profile = self.timed_profile
        _require(profile is not None, "Clock-owned cycles require a TimedProfile")
        validate_risk_mode(self.risk, risk_control)
        risk_control.__post_init__()
        _require(type(market_events) is tuple and all(type(item) is TimedMarketEvent for item in market_events),
                 "timed market events must be a tuple of TimedMarketEvent")
        market = replace(market_state)
        _require(market.symbol == self.accounting.symbol, "market symbol differs from owned accounting")
        _require(all(item.event.symbol == market.symbol for item in market_events), "market event symbol differs")
        qualification = self._qualification()
        # Complete the actual owned comparison first. Its observation is acquired
        # afterwards, before D; never stamp a previous MATCH with a new cycle time.
        reconciliation_started = perf_counter_ns()
        reconciliation = self._reconciliation_health()
        reconciliation_ns = perf_counter_ns() - reconciliation_started
        reconciled_at = profile.clock_sampler()
        decision = profile.clock_sampler()
        _require(type(decision) is ReceiveClock, "original Clock observation required")
        decision.__post_init__()
        health_ns = 0
        def observation(status, health=None, denied=None):
            self.stage = "IDLE"
            return ShadowObservation(status, decision, reconciled_at, health, denied,
                json.dumps(asdict(market), allow_nan=False, sort_keys=True),
                reconciliation_ns, health_ns, perf_counter_ns() - started)
        if shadow:
            _require(not qualification.local_anomalies(qualification.anchor, decision), "Shadow decision Clock is incoherent")
            _require(market.local_timestamp_ms <= qualification.local_ms(decision), "Shadow snapshot is after D")
        if (decision.monotonic_after_ns + (profile.feedback_budget_ms + profile.expiry_margin_ms) * NS_PER_MS
                > qualification.expires_monotonic_ns):
            skipped = self._clock_skip_or_stop("QUALIFICATION_EXPIRING", market, risk_control, decision, market_events)
            return observation(skipped.reason) if shadow else skipped
        previous = self.paper.current_time_ms
        lower, _ = qualification.exchange_interval(decision.monotonic_before_ns)
        target = min(lower - profile.publication_delay_ms, previous + profile.max_step_ms)
        if target <= previous:
            skipped = self._clock_skip_or_stop("NO_ADVANCE", market, risk_control, decision, market_events)
            return observation(skipped.reason) if shadow else skipped
        if self.multi_epoch:
            self._certify_events(market_events)
        clock = (EpochCycleClock if self.multi_epoch else CycleClock)(
            qualification=qualification, decision=decision, previous_frontier_ms=previous,
            target_frontier_ms=target, publication_delay_ms=profile.publication_delay_ms,
            completeness_ref=profile.completeness_ref, routing_budget_ms=profile.routing_budget_ms,
            feedback_deadline_monotonic_ns=decision.monotonic_before_ns + profile.feedback_budget_ms * NS_PER_MS,
            base_latency=self.fixed["latency_config"], clock_sampler=profile.clock_sampler)
        decision_ms = clock.decision_local_ms
        _market_preflight(market, previous, self.risk.risk_config, live=True, local_now=decision_ms,
                          exchange_upper=qualification.exchange_interval(decision.monotonic_after_ns)[1])
        # Refresh only the *evaluation cutoff*, not any source timestamp.
        # Native Risk ages must include time since the supplied snapshot, rather
        # than appearing fresh forever when an old MarketState is offered again.
        market = replace(market, local_timestamp_ms=decision_ms)
        admitted, deferred = [], []
        for item in market_events:
            outcome = clock.require_paper_event(item.event.exchange_timestamp_ms, item.received, item.available)
            if outcome == "DEFER":
                # Inside the closing frontier an unavailable event would be silently omitted from this
                # cycle's prefix and become LATE next time: the completeness assumption is violated.
                _require(item.event.exchange_timestamp_ms > target,
                         "event inside the closing frontier is not available at the cutoff")
                deferred.append(item)
            else:
                admitted.append(item.event)
        health_started = perf_counter_ns()
        health = compose_health(
            stream_health(self.market_data_source, market, qualification, decision, self.health_policy),
            reconciliation, reconciled_at, clock_health(qualification, decision, self.health_policy),
            qualification, decision)
        health_ns = perf_counter_ns() - health_started
        pending_cancels = False
        if any(value.state is not HealthState.OK for value in
               (health.stream_health, health.reconciliation, health.exchange_clock_skew)) or (shadow and risk_control.manual_kill_switch):
            # Pure native Risk evaluation, only on a failed Health preflight.
            # No START, scheduling, OMS, IDs, routing or Paper advance follows,
            # except a restricted cycle observing verified pending CANCELs.
            inputs = build_risk_inputs(symbol=self.accounting.symbol, evaluated_at_ms=decision_ms,
                market_state=market, accounting_state=self.accounting,
                active_orders=tuple(self.store.active_orders(self.accounting.symbol)), reject_timestamps_ms=(),
                audit_entries=self._risk_audit(), desired_orders=DesiredOrderSet(self.accounting.symbol, ()),
                latch=self.risk.latch, control=risk_control, baseline_realized_pnl=self.risk.baseline_realized_pnl,
                baseline_equity_quote=self.risk.baseline_equity_quote, health_inputs=health)
            denied = evaluate_risk(inputs, self.risk.risk_config)
            _require(denied.action >= RiskAction.VETO_NEW_ORDERS, "timed Health gate did not fail closed")
            if self._can_skip_health_veto(health, denied):
                return observation("HEALTH_VETO", health, denied) if shadow else self._skipped("HEALTH_VETO", market_events)
            pending_cancels = not shadow and self._can_observe_pending_cancels(health, denied)
            if not pending_cancels:
                self.risk = replace(self.risk, latch=denied.next_latch)
                error = FreshSessionError("timed Health denied: " + ",".join(denied.reason_codes))
                error.risk_inputs, error.risk_decision = inputs, denied
                raise error
        if shadow:
            # The same native preflight ends here, before QuoteEngine, OMS,
            # START, scheduling, route, feedback or Paper advance.
            return observation("OBSERVED", health)
        opening, reference = self._opening_status(decision_ms, decision=decision, market=market)
        cycle_id, intent_id, feedback_id = self._cycle_ids()
        step = self._cycle(market, risk_control, tuple(admitted), previous, (cycle_id, intent_id, feedback_id),
            decision_ms, start=dict(clock_evidence=dict(clock.start_evidence(), **(dict(
                clock_chain=self._cursor().chain, barrier=self.barrier_proof) if self.multi_epoch else {}))),
            feedback_binding=dict(feedback_clock=clock),
            loop=dict(feedback_processed_at_ms=None, target_exchange_ms=target, feedback_clock=clock, health_inputs=health),
            clock=clock, cancel_only=pending_cancels, openings=opening is None or opening["allowed"],
            venue_reference=reference)
        return TimedCycleResult(step, tuple(deferred), opening)

    # -- STARK_MULTI_EPOCH_CLOCK_V1 ------------------------------------------------------------------
    def _cursor(self):
        """The bounded Clock cursor the verified journal prefix maintains (the authority, read-only here)."""
        return self.journal._verified_prefix.history["clock"]

    def _qualification(self):
        """The Clock view of the next cycle: the legacy Q0, or the active epoch over A0 (multi-epoch)."""
        return self._cursor().view if self.multi_epoch else self.timed_profile.qualification

    def _prefix_ends_at_checkpoint(self, last):
        """Last durable record is the execution checkpoint, or (multi-epoch) the one verified barrier after it."""
        if last == self.last_checkpoint:
            return True
        return (self.multi_epoch and last is not None and self.last_checkpoint is not None
                and last.event_type in (TRANSITION, SEGMENT_SEALED) and last.sequence == self.last_checkpoint.sequence + 1)

    def _certify_events(self, market_events):
        """D-MEC-5: receipt and availability bound to the epoch installed at each observation; the receipt
        upper bound uses the RECEIPT epoch, never the current one. Ambiguity or violation is terminal."""
        from recovery.recovery_files.execution_evidence import inputs_digest
        cursor = self._cursor()
        proof = None if self.barrier_proof is None else self.barrier_proof["complete"]
        certified = []
        for item in market_events:
            try:
                index, identifier = cursor.epoch_at(item.received, pending_complete=proof)
                available = cursor.epoch_at(item.available, pending_complete=proof)
                upper = cursor.descriptor(index, identifier).exchange_interval(item.received.monotonic_after_ns)[1]
                cursor.descriptor(*available).exchange_interval(item.available.monotonic_after_ns)
            except (EpochJournalError, ValueError) as error:
                raise FreshSessionError("market event epoch binding: " + str(error)) from error
            _require(item.event.exchange_timestamp_ms <= upper, "EVENT_TIMESTAMP_AFTER_RECEIPT_EPOCH_UPPER")
            certified.append(dict(exchange_timestamp_ms=item.event.exchange_timestamp_ms, kind=type(item.event).__name__,
                symbol=item.event.symbol, received=observation_payload(item.received),
                available=observation_payload(item.available), receipt_epoch=[index, identifier],
                availability_epoch=list(available), receipt_upper_ms=upper, input_sha256=inputs_digest((item,)),
                provenance=None if item.provenance is None else asdict(item.provenance)))
        return certified

    def _carry_orders(self):
        """Working-set OMS orders still active at the barrier (the replay recomputes the same view)."""
        return carry_orders(self.store, self.accounting.symbol)

    def _carry_paper_events(self):
        return [dict(scheduled_at_ms=event.scheduled_at_ms, event_type=event.event_type.value,
                     client_order_id=event.client_order_id, sequence_id=event.sequence_id)
                for event in self.paper.event_queue.pending_events()]

    def renew_clock_epoch(self, *, market_state, risk_control, candidate, campaign, closure, pending_public_events=()):
        """D-MEC-3/4: install exchange epoch k+1 through ONE durable barrier between completed cycles.

        Order: current reconciliation, its availability, a fresh observation for Health
        and a PURE native Risk evaluation (owners untouched); then the carry manifest,
        the next segment's forecast from the real frontier, the overlap observation,
        barrier_ready and the commit deadline; the record is validated on a copy of the
        replay cursor BEFORE the COMMIT. The COMMIT is the only linearization point; the
        committed record is re-verified by the journal replay and barrier_complete must
        fall within the deadline. Every failure is terminal for the caller (no retry,
        no return to Qk after the COMMIT). The first START of the epoch carries the proof.
        """
        started = perf_counter_ns()
        self.require_operational()
        _require(self.multi_epoch and self.timed_profile is not None, "epoch renewal requires a multi-epoch session")
        _require(self.stage == "IDLE" and self.completed_cycles >= 1, "a barrier runs only between completed cycles")
        validate_risk_mode(self.risk, risk_control)
        risk_control.__post_init__()
        _require(type(campaign) is dict and type(closure) is dict
                 and set(closure) == {"before", "after", "server_time_ms"}, "explicit campaign and closure observations")
        profile, cursor = self.timed_profile, self._cursor()
        _require(cursor.pending_barrier is None and self.barrier_proof is None,
                 "a barrier requires a completed cycle of the previous epoch")
        market = replace(market_state)
        _require(market.symbol == self.accounting.symbol, "market symbol differs from owned accounting")
        reconciliation = self._reconciliation_health()
        reconciled_at = profile.clock_sampler()
        check = profile.clock_sampler()
        _require(type(check) is ReceiveClock and type(reconciled_at) is ReceiveClock, "original Clock observation required")
        view = cursor.view
        at_ms = view.local_ms(check)
        def validate_at(observed):
            cutoff = view.local_ms(observed)
            health = compose_health(stream_health(self.market_data_source, market, view, observed, self.health_policy),
                reconciliation, reconciled_at, clock_health(view, observed, self.health_policy), view, observed)
            inputs = build_risk_inputs(symbol=self.accounting.symbol, evaluated_at_ms=cutoff,
                market_state=replace(market, local_timestamp_ms=cutoff), accounting_state=self.accounting,
                active_orders=tuple(self.store.active_orders(self.accounting.symbol)), reject_timestamps_ms=(),
                audit_entries=self._risk_audit(), desired_orders=DesiredOrderSet(self.accounting.symbol, ()),
                latch=self.risk.latch, control=risk_control, baseline_realized_pnl=self.risk.baseline_realized_pnl,
                baseline_equity_quote=self.risk.baseline_equity_quote, health_inputs=health)
            decision = evaluate_risk(inputs, self.risk.risk_config)
            ordinary = (all(value.state is HealthState.OK for value in (health.stream_health, health.reconciliation,
                                                                         health.exchange_clock_skew))
                        and decision.action < RiskAction.VETO_NEW_ORDERS)
            if not (self.risk.latch.phase is LatchPhase.NORMAL and decision.next_latch.phase is LatchPhase.NORMAL
                    and (ordinary or self._can_observe_pending_cancels(health, decision))):
                if decision.action is RiskAction.HARD_STOP:
                    self.risk = replace(self.risk, latch=decision.next_latch)
                error = FreshSessionError("barrier Health/Risk does not admit a transition: " + ",".join(decision.reason_codes))
                error.risk_inputs, error.risk_decision = inputs, decision
                raise error
            return health, decision, inputs
        health, decision, inputs = validate_at(check)
        # Successor and campaign binding; carry; forecast of the next segment from the real frontier.
        policy = profile.policy
        successor = ExchangeEpoch(cursor.active.index + 1, candidate, campaign_sha256(campaign), cursor.active_id)
        successor_id = derive_epoch_id(self.session_id, cursor.root, successor)
        successor_view = EpochQualification(cursor.local, successor, successor_id)
        orders, paper_events = self._carry_orders(), self._carry_paper_events()
        public_events = self._certify_events(tuple(pending_public_events))
        forecast = self._segment_forecast(successor_view, check)
        overlap_at = profile.clock_sampler()
        own = successor.qualification
        prefix = self.journal._verified_prefix
        last = prefix.last
        # D-LR-10: an evidence-segment seal also follows the checkpoint; a barrier never shares its boundary.
        _require(last == self.last_checkpoint, "a transition must immediately follow an execution checkpoint")
        last_payload = json.loads(last.payload_json)
        transition_id = f"{self.session_id}:epoch:{successor.index}"
        ready = profile.clock_sampler()
        # The forecast/manifest work counts: re-evaluate at ready and retain pending deadlines through COMMIT.
        health, decision, inputs = validate_at(ready)
        reserve = policy["stop_reserve_ms"] * NS_PER_MS
        _require(successor_view.expires_monotonic_ns - ready.monotonic_after_ns >= reserve,
                 "barrier refused before COMMIT: successor cannot hold the stop reserve after the commit deadline")
        deadline = min(view.expires_monotonic_ns - reserve, successor_view.expires_monotonic_ns - reserve,
                       cursor.local.anchor.monotonic_before_ns + policy["max_session_duration_ms"] * NS_PER_MS - reserve,
                       cursor.last_decision.monotonic_before_ns + policy["cadence_ms"] * NS_PER_MS,
                       ready.monotonic_before_ns + policy["commit_budget_ms"] * NS_PER_MS)
        for rule, age in ((self.risk.risk_config.pending_new_timeout, inputs.orders.oldest_pending_new_age_ms),
                          (self.risk.risk_config.cancel_pending_timeout, inputs.orders.oldest_cancel_pending_age_ms)):
            if rule.enabled and rule.limit is not None and age.status is SignalStatus.AVAILABLE and age.value is not None:
                last_local = inputs.evaluated_at_ms - age.value + rule.limit
                last_ns = (cursor.local.anchor.monotonic_before_ns + (last_local + 1) * NS_PER_MS
                           - cursor.local.anchor.wall_ns - 1)
                deadline = min(deadline, last_ns)
        _require(deadline >= ready.monotonic_after_ns, "no time left for the barrier COMMIT")
        before, after = closure["before"], closure["after"]
        payload = dict(version=1, session_id=self.session_id, transition_id=transition_id,
            genesis_sha256=hashlib.sha256(self.genesis.payload_json.encode("utf-8")).hexdigest(),
            clock_root=cursor.root, index=successor.index, previous_epoch_id=cursor.active_id,
            previous_chain=cursor.chain, successor=successor.descriptor(), successor_epoch_id=successor_id,
            prefix=dict(last_sequence=last.sequence, last_record_id=last.record_id,
                last_record_sha256=hashlib.sha256(last.payload_json.encode("utf-8")).hexdigest(),
                covered_prefix_sha256=prefix.history["prefix"].digest(), last_checkpoint_sequence=last.sequence,
                last_checkpoint_id=last.record_id, owners_sha256=last_payload["state"]["owners_sha256"],
                last_completed_cycle_id=last_payload["last_completed_cycle_id"]),
            boundary=dict(ready=observation_payload(ready), commit_deadline_monotonic_ns=deadline,
                paper_frontier_ms=self.paper.current_time_ms,
                previous_completion=observation_payload(self.last_cycle_completion),
                reconciled_at=observation_payload(reconciled_at),
                overlap=dict(observation=observation_payload(overlap_at),
                    previous_interval_ms=list(view.exchange_interval(overlap_at.monotonic_after_ns)),
                    successor_interval_ms=list(successor_view.exchange_interval(overlap_at.monotonic_after_ns)),
                    previous_local_ms=cursor.local.local_ms(overlap_at), successor_local_ms=own.local_ms(overlap_at)),
                closure=dict(before=observation_payload(before), after=observation_payload(after),
                    server_time_ms=closure["server_time_ms"],
                    previous_interval_ms=[view.exchange_interval(before.monotonic_before_ns)[0],
                                          view.exchange_interval(after.monotonic_after_ns)[1]],
                    successor_interval_ms=[successor_view.exchange_interval(before.monotonic_before_ns)[0],
                                           successor_view.exchange_interval(after.monotonic_after_ns)[1]]),
                health=dict(stream=[health.stream_health.state.value, health.stream_health.cause],
                            reconciliation=[health.reconciliation.state.value, health.reconciliation.cause],
                            clock=[health.exchange_clock_skew.state.value, health.exchange_clock_skew.cause]),
                risk=dict(action=decision.action.name, reasons=list(decision.reason_codes),
                          latch_before=self.risk.latch.phase.value, latch_after=decision.next_latch.phase.value)),
            carry=dict(orders=orders, paper_events=paper_events, public_events=public_events,
                       digest=manifest_digest(orders, paper_events, public_events)),
            envelope=dict(policy_sha256=policy_sha256(policy), stop_reserve_ms=policy["stop_reserve_ms"],
                          segment_forecast=forecast),
            campaign=campaign)
        provisional = JournalRecord(prefix.count + 1, self.session_id, transition_id, TRANSITION, transition_id,
                                    _canonical_payload(payload), 1)
        try:
            copy.deepcopy(cursor).on_transition(provisional, payload, previous_record=last, previous_payload=last_payload,
                prefix_digest=prefix.history["prefix"].digest(), genesis_record=self.genesis)
        except EpochJournalError as error:
            raise FreshSessionError("barrier refused before COMMIT: " + str(error)) from error
        _require(forecast["sufficient"], "next segment forecast does not fit the immutable Risk deadlines")
        prepared_ns = perf_counter_ns()
        self.stage = "BARRIER"
        self.lease.require_owned()
        record = self.journal.append(session_id=self.session_id, record_id=transition_id, event_type=TRANSITION,
                                     correlation_id=transition_id, payload=payload)  # the only linearization point
        # From here the persisted authority is Qk+1: any failure is terminal, never a return to Qk.
        _verified_history(self.journal, self.genesis, self.risk.risk_config, allow_incomplete=True)
        _require(self._cursor().active_id == successor_id and self._cursor().pending_barrier is not None,
                 "committed barrier was not installed by the verified replay")
        complete = profile.clock_sampler()
        _require(type(complete) is ReceiveClock and complete.monotonic_before_ns >= ready.monotonic_after_ns
                 and complete.monotonic_after_ns <= deadline and not cursor.local.local_anomalies(ready, complete),
                 "barrier completion is late or incoherent")
        self.barrier_proof = dict(sequence=record.sequence, transition_id=transition_id,
                                  complete=observation_payload(complete))
        self.stage = "IDLE"
        return dict(record=record, epoch_index=successor.index, epoch_id=successor_id, ready=ready, complete=complete,
                    commit_deadline_monotonic_ns=deadline, carried_orders=len(orders), carried_paper_events=len(paper_events),
                    carried_public_events=len(public_events), forecast=forecast,
                    prepare_ms=(prepared_ns - started) / 1e6, commit_to_complete_ms=(complete.monotonic_after_ns
                                                                                    - ready.monotonic_before_ns) / 1e6)

    def evidence_seal_ready(self):
        """D-LR-10: a segment seal may be appended now (between cycles, right after a checkpoint, no barrier)."""
        prefix = None if self.journal is None else self.journal._verified_prefix
        return (self.evidence_segments and self.quarantine_reason is None and self.stage == "IDLE"
                and self.completed_cycles >= 1 and self.barrier_proof is None and prefix is not None
                and self.last_checkpoint is not None and prefix.last == self.last_checkpoint
                and self.risk.latch.phase is LatchPhase.NORMAL)

    def prepare_evidence_seal(self, *, frames, evidence):
        """The EVIDENCE_SEGMENT_SEALED payload for two closed segment files, validated on a copy of the cursor.

        Nothing is written; the caller writes the manifest and then commits this exact payload.
        """
        self.require_operational()
        _require(self.evidence_seal_ready(), "a seal runs only between cycles, right after a checkpoint, without a barrier")
        segments = self._cursor().segments
        prefix = self.journal._verified_prefix
        payload = segments.payload(checkpoint_record=prefix.last, frames=frames, evidence=evidence)
        provisional = JournalRecord(prefix.count + 1, self.session_id, payload["seal_id"], SEGMENT_SEALED,
                                    payload["seal_id"], _canonical_payload(payload), 1)
        try:
            copy.deepcopy(segments).on_seal(provisional, payload, previous_record=prefix.last)
        except ValueError as error:
            raise FreshSessionError("segment seal refused before COMMIT: " + str(error)) from error
        return payload

    def commit_evidence_seal(self, payload):
        """Append the prepared seal (the only linearization point) and re-verify it through the journal replay."""
        self.require_operational()
        _require(self.evidence_seal_ready(), "the prefix changed since the seal was prepared")
        segments, prefix = self._cursor().segments, self.journal._verified_prefix
        index = segments.index
        _require(type(payload) is dict and payload.get("index") == index
                 and payload == segments.payload(checkpoint_record=prefix.last, frames=payload["frames"],
                                                 evidence=payload["evidence"]), "seal payload differs from its preparation")
        self.stage = "SEAL"
        self.lease.require_owned()
        record = self.journal.append(session_id=self.session_id, record_id=payload["seal_id"], event_type=SEGMENT_SEALED,
                                     correlation_id=payload["seal_id"], payload=payload)
        _verified_history(self.journal, self.genesis, self.risk.risk_config, allow_incomplete=True)
        _require(self._cursor().segments.index == index + 1, "committed seal was not installed by the verified replay")
        self.stage = "IDLE"
        return record

    def _segment_forecast(self, successor_view, start, *, first_decision_delay_ms=None):
        """Next segment from the REAL owned frontier under the successor: pending deadlines must fit Risk."""
        profile, policy = self.timed_profile, self.timed_profile.policy
        latency = self.fixed["latency_config"]
        cycles = min(policy["segment_cycles"], policy["max_total_cycles"] - self._cursor().cycles)
        _require(cycles > 0, "no cycle capacity remains for a new epoch")
        last = self._cursor().last_decision
        first_ns = (start.monotonic_after_ns + (policy["cadence_ms"] if first_decision_delay_ms is None else first_decision_delay_ms) * NS_PER_MS
                    if last is None else last.monotonic_before_ns + policy["cadence_ms"] * NS_PER_MS)
        try:
            envelope = _timing_envelope(successor_view, start=start, publication_delay_ms=profile.publication_delay_ms,
                routing_budget_ms=profile.routing_budget_ms, feedback_budget_ms=profile.feedback_budget_ms,
                max_step_ms=profile.max_step_ms, cadence_ms=policy["cadence_ms"], cycles=cycles,
                latency=latency, margin_ms=policy["cadence_ms"] + profile.feedback_budget_ms, initial_frontier_ms=self.paper.current_time_ms,
                limit=100_000, clock_type=EpochCycleClock,
                first_decision_monotonic_ns=first_ns)
        except ValueError as error:
            return dict(sufficient=False, reason="FORECAST_INVALID: " + str(error))
        config = self.risk.risk_config
        pending_new, cancel_pending = envelope["pending_new_deadline_candidate_ms"], envelope["cancel_pending_deadline_candidate_ms"]
        first = envelope["rows"][0]
        sufficient = bool(pending_new is not None and cancel_pending is not None
            and pending_new <= config.pending_new_timeout.limit and cancel_pending <= config.cancel_pending_timeout.limit
            and first["target_frontier_ms"] > first["previous_frontier_ms"])
        from integration.integration_files.risk_order_inputs import _pending_new_age, _cancel_pending_age
        rows, checks = envelope["rows"], []
        pending_events = self.paper.event_queue.pending_events()
        for order in self.store.active_orders(self.accounting.symbol):
            for pending, kind, rule, age_of in (
                (order.status.value == "PENDING_NEW", "ORDER_ACK", config.pending_new_timeout,
                 lambda at: _pending_new_age((order,), at)),
                (order.cancel_pending, "CANCEL_EFFECTIVE", config.cancel_pending_timeout,
                 lambda at: _cancel_pending_age(self.accounting.symbol, (order,), self._risk_audit(), at))):
                if not pending:
                    continue
                effects = [e.scheduled_at_ms for e in pending_events
                           if e.client_order_id == order.client_order_id and e.event_type.value == kind]
                row = next((r for r in rows if effects and r["target_frontier_ms"] >= max(effects)), None)
                age = None if row is None else age_of(row["decision_local_ms"])
                fits = bool(rule.enabled and rule.limit is not None and age is not None
                            and age.status is SignalStatus.AVAILABLE and age.value is not None and age.value <= rule.limit)
                checks.append(dict(client_order_id=order.client_order_id, effect=kind, fits=fits,
                                   observed_cycle=None if row is None else row["cycle"],
                                   age_ms=None if age is None or age.status is not SignalStatus.AVAILABLE else age.value))
        last_deadline = rows[-1]["decision_monotonic_ns"] + profile.feedback_budget_ms * NS_PER_MS
        total_limit = self._cursor().local.anchor.monotonic_before_ns + policy["max_session_duration_ms"] * NS_PER_MS
        reserve_fits = last_deadline + policy["stop_reserve_ms"] * NS_PER_MS <= min(successor_view.expires_monotonic_ns, total_limit)
        return dict(sufficient=sufficient and reserve_fits and all(c["fits"] for c in checks),
                    cycles=cycles, frontier_ms=self.paper.current_time_ms,
                    first_target_ms=first["target_frontier_ms"], first_decision_monotonic_ns=first["decision_monotonic_ns"],
                    pending_new_candidate_ms=pending_new,
                    cancel_pending_candidate_ms=cancel_pending, pending_effects=checks, reserve_fits=reserve_fits,
                    last_feedback_deadline_monotonic_ns=last_deadline)

    def _opening_status(self, decision_ms, *, decision=None, market=None):
        """Declared trial contract at D; None without one. Window closure is sticky.

        Only feeds the frozen loop: a closed window or an unusable venue reference
        means zero-target quotes and no PLACE. Risk and Health are neither
        consulted nor altered here. Evaluated after every skip check, before START.
        """
        if self.opening_window is None and self.venue is None and not self.multi_epoch:
            return None, None  # multi-epoch sessions always report the stop-reserve status
        window = self.opening_window
        if window is not None and not self.openings_closed and (
                self.completed_cycles >= window.max_opening_cycles
                or (window.close_at_local_ms is not None and decision_ms >= window.close_at_local_ms)):
            self.openings_closed = True
        if self.multi_epoch and not self.openings_closed and decision is not None:
            # D-MEC-6: without the stop reserve under the ACTIVE epoch, close sticky and drain under it;
            # never count on a future renewal. The same holds for the finite session capacity: the
            # remaining duration must hold the reserve and the remaining cycles one drain segment.
            policy, cursor = self.timed_profile.policy, self._cursor()
            reserve = (policy["stop_reserve_ms"] + self.timed_profile.feedback_budget_ms) * NS_PER_MS
            elapsed = decision.monotonic_after_ns - cursor.local.anchor.monotonic_before_ns
            if (self._qualification().expires_monotonic_ns - decision.monotonic_after_ns < reserve
                    or policy["max_session_duration_ms"] * NS_PER_MS - elapsed < reserve
                    or policy["max_total_cycles"] - cursor.cycles <= policy["drain_cycles"]):
                self.openings_closed = True
        status, reference = dict(window_closed=self.openings_closed, venue_reason=None, last_trade=None), None
        if self.venue is not None and not self.openings_closed:
            reference = self.venue.last_trades.reference(decision)
            upper = self._qualification().exchange_interval(decision.monotonic_after_ns)[1]
            status["venue_reason"] = self.venue.opening_precondition(reference, exchange_upper_ms=upper,
                best_bid=market.best_bid, best_ask=market.best_ask)
            if reference is not None:
                status["last_trade"] = dict(prices=[str(value) for value in reference.prices],
                    exchange_timestamp_ms=reference.exchange_timestamp_ms, trade_ids=list(reference.trade_ids),
                    age_upper_ms=upper - reference.exchange_timestamp_ms, candidates=reference.candidates)
        status["allowed"] = not status["window_closed"] and status["venue_reason"] is None
        return status, reference if status["allowed"] else None

    def _clock_skip_or_stop(self, reason, market, control, decision, market_events):
        """A Clock skip cannot ignore manual control or authorize execution.

        Exchange qualification may expire while the original local observation
        remains coherent. Only that local domain can stamp this pure denial;
        missing/incoherent time propagates to terminal Recovery quarantine.
        """
        if not control.manual_kill_switch:
            return self._skipped(reason, market_events)
        qualification = self._qualification()
        _require(not qualification.local_anomalies(qualification.anchor, decision), "manual stop Clock observation is incoherent")
        at = qualification.local_ms(decision)
        _require(all(value is None or at >= value for value in
                     (self.risk.latch.last_evaluated_at_ms, self.guard.last_local_ms)),
                 "manual stop local Clock regressed")
        _require(market.local_timestamp_ms <= at, "manual stop snapshot is after the local observation")
        unavailable = signal(HealthState.UNAVAILABLE, "CLOCK_SKIP_" + reason)
        inputs = build_risk_inputs(symbol=self.accounting.symbol, evaluated_at_ms=at,
            market_state=replace(market, local_timestamp_ms=at), accounting_state=self.accounting,
            active_orders=tuple(self.store.active_orders(self.accounting.symbol)), reject_timestamps_ms=(),
            audit_entries=self._risk_audit(), desired_orders=DesiredOrderSet(self.accounting.symbol, ()),
            latch=self.risk.latch, control=control, baseline_realized_pnl=self.risk.baseline_realized_pnl,
            baseline_equity_quote=self.risk.baseline_equity_quote,
            health_inputs=HealthInputs(unavailable, unavailable, unavailable))
        denied = evaluate_risk(inputs, self.risk.risk_config)
        _require(denied.action is RiskAction.HARD_STOP and "MANUAL_KILL_SWITCH" in denied.next_latch.trigger_codes,
                 "manual stop did not preserve native HARD_STOP")
        self.risk = replace(self.risk, latch=denied.next_latch)
        error = FreshSessionError("manual stop during Clock skip: " + reason)
        error.risk_inputs, error.risk_decision = inputs, denied
        raise error

    def _can_skip_health_veto(self, health, denied):
        """Only the exclusive owner can attest an effect-free, NORMAL skip.

        A source's terminal fault or broken temporal/provenance/snapshot binding cannot
        become a retryable Health veto. Reconciliation must already be OK at D.
        Retained orders/responses also deny this conservative empty-state path.
        """
        source = self.market_data_source
        return (denied.action is RiskAction.VETO_NEW_ORDERS
            and self.risk.latch.phase is LatchPhase.NORMAL and denied.next_latch.phase is LatchPhase.NORMAL
            and health.reconciliation.state is HealthState.OK
            and health.exchange_clock_skew.cause != "CLOCK_OBSERVATION_INCOHERENT"
            and health.stream_health.cause not in ("FEED_BINDING_DIFFERS", "FEED_CLOCK_INCOHERENT",
                                                  "MARKET_BOOK_OBSERVATION_DIFFERS")
            and (source is None or not (source.failure or source.frame_buffer.failure or source._intentional_close))
            and not self._evicted()  # v4: an empty store after eviction is not an empty history
            and not self.store.orders_by_client_id and not self.store.client_id_by_exchange_id
            and self.accounting.base_quantity == 0 and not self.fills
            and self.paper.orders_snapshot() == () and self.paper.execution_responses_snapshot() == ()
            and self.paper.event_queue.peek_next() is None
            and self.paper.execution_evidence_complete and not self.paper.failed)

    def _can_observe_pending_cancels(self, health, denied):
        """Restricted continuity: advance only to observe Paper-scheduled CANCEL outcomes.

        Reconciliation stays UNAVAILABLE (never MATCH/OK) and native Risk must itself
        veto new orders with a NORMAL latch. Feed and Clock must be OK. The declared
        native cancel deadline must be enabled and not exceeded; an expired, unaged
        or otherwise unresolved pending is denied exactly as before.
        """
        source, rule = self.market_data_source, self.risk.risk_config.cancel_pending_timeout
        return (health.reconciliation.state is HealthState.UNAVAILABLE
            and health.reconciliation.cause == "RECONCILIATION_CANCEL_PENDING"
            and health.stream_health.state is HealthState.OK and health.exchange_clock_skew.state is HealthState.OK
            and denied.action is RiskAction.VETO_NEW_ORDERS
            and self.risk.latch.phase is LatchPhase.NORMAL and denied.next_latch.phase is LatchPhase.NORMAL
            and rule.enabled and rule.limit is not None
            and not {"CANCEL_PENDING_TIMEOUT", "CANCEL_PENDING_AGE_UNAVAILABLE"} & set(denied.reason_codes)
            and source is not None and not (source.failure or source.frame_buffer.failure or source._intentional_close))

    def _reconciliation_health(self):
        """Fresh attestation or a new native comparison, never a cached MATCH.

        Genesis-only histories remain UNRESOLVED to the historical reconciler;
        the fresh case proves the *current empty owner graph* independently.
        """
        if self.checkpoint_version in (3, 4):
            return self._bounded_reconciliation_health()
        rows = self.journal.verified_records()
        state = _state(self.store, self.audit, self.accounting, self.fills, self.risk, self.ids, self.guard)
        if self.completed_cycles == 0:
            coherent = (rows == (self.genesis,) and self.paper.orders_snapshot() == ()
                and self.paper.execution_responses_snapshot() == () and self.paper.execution_evidence_complete
                and not self.paper.failed and self.paper.current_time_ms == self.initial_time
                and self.paper.event_queue.peek_next() is None
                and json.loads(self.genesis.payload_json)["initial_state"] == state)
            return signal(HealthState.OK if coherent else HealthState.BAD, "FRESH_OWNERS_VERIFIED" if coherent else "FRESH_OWNERS_DIFFER")
        inspection = (inspect_recovery_history(self.path, self.risk.risk_config, verified_genesis=self.genesis)
            if self.journal._verified_prefix is None else inspect_verified_prefix(
                self.journal, self.risk.risk_config, verified_genesis=self.genesis))
        if (inspection.candidate is None or inspection.tail_records or not rows or rows[-1] != self.last_checkpoint):
            return signal(HealthState.UNAVAILABLE, "RECONCILIATION_UNRESOLVED")
        if inspection.candidate.read_snapshot()["owners"] != state:
            return signal(HealthState.BAD, "CURRENT_OWNERS_DIFFER")
        report = reconcile_paper_state(inspection, self.paper)
        if report.session_id != self.session_id or report.paper_execution_session_id != self.session_id:
            return signal(HealthState.BAD, "RECONCILIATION_SESSION_DIFFERS")
        if report.global_status is ComparisonStatus.MATCH:
            return signal(HealthState.OK, "CURRENT_RECONCILIATION_MATCH")
        if verified_pending_cancels(report):
            # Expected, Paper-scheduled CANCEL outcome: still unresolved, never OK.
            return signal(HealthState.UNAVAILABLE, "RECONCILIATION_CANCEL_PENDING")
        return signal(HealthState.BAD if report.global_status is ComparisonStatus.MISMATCH else HealthState.UNAVAILABLE,
                      "RECONCILIATION_" + report.global_status.value)

    def _bounded_reconciliation_health(self):
        """v3 (G2): the same verdicts from the bounded owners, compared afresh every call.

        Live owners are compared with the projection on everything that can have
        changed, and Paper with the projection on every unsettled or changed order,
        using the original comparison functions; see recovery_files.bounded_state.
        """
        prefix = self.journal._verified_prefix
        if self.completed_cycles == 0:
            prefix.check()
            state = _state(self.store, self.audit, self.accounting, self.fills, self.risk, self.ids, self.guard)
            coherent = (prefix.count == 1 and prefix.last == self.genesis and self.paper.orders_snapshot() == ()
                and self.paper.execution_responses_snapshot() == () and self.paper.execution_evidence_complete
                and not self.paper.failed and self.paper.current_time_ms == self.initial_time
                and self.paper.event_queue.peek_next() is None
                and json.loads(self.genesis.payload_json)["initial_state"] == state)
            return signal(HealthState.OK if coherent else HealthState.BAD, "FRESH_OWNERS_VERIFIED" if coherent else "FRESH_OWNERS_DIFFER")
        records, (_, _, checkpoints, stage) = _verified_history(self.journal, self.genesis, self.risk.risk_config,
                                                                allow_incomplete=True)
        if not checkpoints or stage != "START" or not self._prefix_ends_at_checkpoint(prefix.last):
            return signal(HealthState.UNAVAILABLE, "RECONCILIATION_UNRESOLVED")
        owners = prefix.state
        if not owners.verify_live(self.owners()):
            return signal(HealthState.BAD, "CURRENT_OWNERS_DIFFER")
        status, pending, paper_session = owners.reconcile(self.paper, self.last_checkpoint, self.last_checkpoint.sequence - 1)
        if paper_session != self.session_id:
            return signal(HealthState.BAD, "RECONCILIATION_SESSION_DIFFERS")
        if status is ComparisonStatus.MATCH:
            return signal(HealthState.OK, "CURRENT_RECONCILIATION_MATCH")
        if pending:
            return signal(HealthState.UNAVAILABLE, "RECONCILIATION_CANCEL_PENDING")
        return signal(HealthState.BAD if status is ComparisonStatus.MISMATCH else HealthState.UNAVAILABLE,
                      "RECONCILIATION_" + status.value)

    def _skipped(self, reason, market_events):
        # Nothing was journaled, scheduled, routed or mutated: the verified-operational session is idle,
        # not "PREFLIGHT" (that value stays reserved for a cycle that failed while preflighting).
        self.stage = "IDLE"
        return TimedCycleSkipped(reason, market_events)

    def _cycle_ids(self):
        cycle_id = f"{self.session_id}:cycle:{self.completed_cycles}"
        return cycle_id, cycle_id + ":intent", cycle_id + ":feedback"

    def _cycle(self, market, risk_control, market_events, now, ids, decision_ms, *, start, feedback_binding,
               loop, clock, cancel_only=False, openings=True, venue_reference=None):
        cycle_id, intent_id, feedback_id = ids
        # No scheduling, guard.accept, OMS or ID mutation before this COMMIT.
        self.stage = "START"
        begin_recovery_cycle(self.journal, self.risk.risk_config, verified_genesis=self.genesis,
            start_record_id=cycle_id + ":start", cycle_id=cycle_id, intent_record_id=intent_id,
            feedback_record_id=feedback_id, decision_processed_at_ms=decision_ms, **start)
        if self.multi_epoch:
            self.barrier_proof = None  # consumed by this START, which proved the barrier
        self.require_operational()
        self.stage = "EXECUTION"
        journal_before_route = make_journal_before_route(self.journal, session_id=self.session_id,
            batch_id=intent_id, decision_id=cycle_id, decision_processed_at_ms=decision_ms)
        observed_decision = None
        def before_route(prepared_commands, risk_result):
            nonlocal observed_decision
            # Retain only the original decision bound to this owned batch. Its
            # latch must survive even an ambiguous PREPARED COMMIT or feedback fault.
            if (type(risk_result) is RiskOmsCycleResult and risk_result.decision_id == cycle_id
                    and prepared_commands is risk_result.oms_result.prepared_commands
                    and type(risk_result.risk_decision) is RiskDecision
                    and risk_result.risk_decision.symbol == self.accounting.symbol
                    and risk_result.risk_decision.evaluated_at_ms == decision_ms):
                risk_result.risk_decision.__post_init__()
                observed_decision = risk_result.risk_decision
            # Pending-cancel continuity: before PREPARED/route, only a native veto and CANCELs.
            _require(not cancel_only or (observed_decision is not None
                     and observed_decision.action >= RiskAction.VETO_NEW_ORDERS
                     and all(value.command.command_type is CommandType.CANCEL for value in prepared_commands)),
                     "pending-cancel continuity cannot route new orders")
            # Declared trial contract: after START, before PREPARED/route; CANCELs are never checked.
            for value in prepared_commands:
                if value.command.command_type is CommandType.PLACE:
                    _require(openings, "opening window or venue reference forbids PLACE")
                    if self.venue is not None:
                        desired = value.command.desired_order
                        for last in venue_reference.prices:
                            verdict = check_candidate(desired.symbol, desired.side, desired.price, desired.quantity,
                                                      self.venue.market, last_price=last, instrument=self.venue.instrument)
                            _require(verdict["allowed"], "venue rejects PLACE: " + ",".join(verdict["reasons"]))
            return journal_before_route(prepared_commands, risk_result)
        before_feedback = make_journal_before_apply_feedback(self.journal, session_id=self.session_id,
            feedback_batch_id=feedback_id, observing_cycle_id=cycle_id, **feedback_binding)
        for event in market_events:
            kind, field = ((PaperEventType.MARKET_TRADE, "trade") if isinstance(event, AggressiveTradeEvent)
                           else (PaperEventType.BOOK_UPDATE, "book_update") if isinstance(event, BookLevelUpdate)
                           else (PaperEventType.TOP_OF_BOOK_UPDATE, "top_of_book"))
            self.paper.event_queue.schedule(event.exchange_timestamp_ms, kind, None, now, **{field:event})
        fixed = self.fixed if clock is None else dict(self.fixed, latency_config=clock.effective_latency)
        # v4: the guarded closed-loop body with the internal rehydration step (public signature unchanged).
        step = (partial(_run_paper_closed_loop_step, projected_inventory_guard=True, rehydrate_owners=self._rehydrate,
                        clock_type=EpochCycleClock if self.multi_epoch else CycleClock)
                if self.checkpoint_version == 4 else run_paper_closed_loop_step)
        if not openings:
            # Native QuoteEngine with zero side budgets: no levels, so OMS plans CANCELs only.
            fixed = dict(fixed, quote_config=replace(fixed["quote_config"], bid_target_notional=0.,
                                                     ask_target_notional=0.))
        try:
            result = step(market_state=market, risk_control=risk_control,
                paper_exchange=self.paper, decision_id=cycle_id, decision_processed_at_ms=decision_ms, **loop,
                before_route=before_route, before_apply_feedback=before_feedback, **self.owners(), **fixed)
            # All three frozen result snapshots are carried BEFORE the checkpoint.
            self.accounting, self.fills, self.risk = (result.feedback_result.accounting_state,
                result.feedback_result.processed_fill_ids, result.next_risk_session)
            self.stage = "CHECKPOINT"
            self.lease.require_owned()
            self.last_checkpoint = record_state_checkpoint(self.journal, self.risk.risk_config,
                verified_genesis=self.genesis, checkpoint_id=cycle_id + ":checkpoint",
                completed_step=result, payload_version=self.checkpoint_version, **self.owners())
            if self.checkpoint_version == 4:
                # After the durable COMMIT: retired orders leave RAM everywhere (journal keeps them).
                self.fills = self.fills - self.journal._verified_prefix.state.evict_retired(self.owners(), self.paper)
            if clock is not None:
                self.last_cycle_completion = clock.check_completion()  # after durable carry/checkpoint, before publication
            self.completed_cycles += 1
            self.stage = "IDLE"
            return result
        except BaseException as error:
            decision = observed_decision or getattr(error, "risk_decision", None)
            if type(decision) is RiskDecision:
                decision.__post_init__()
                if decision.action is RiskAction.HARD_STOP:
                    self.risk = replace(self.risk, latch=decision.next_latch)
                error.risk_decision = decision
            raise

    def _rehydrate(self, advance_result):
        """v4: after the feedback COMMIT, reinstate retired orders these responses refer to.

        The same COMMIT made the processed trade IDs durable: Paper forgets them (D-LR-6).
        """
        prefix = self.journal._verified_prefix
        rehydrated = prefix.state.rehydrate(self.owners(), advance_result.execution_responses, prefix.count)
        self.paper.settle_trade_ids(advance_result.processed_events)
        return rehydrated

    def _trade_durable(self, symbol, trade_id):
        """v4 (D-LR-6): a trade ID is durable once its feedback record is journaled."""
        return self.journal.index_lookup("TRADE", trade_key(symbol, trade_id)) is not None

    def _evicted(self):
        """v4: some order left RAM, so an empty store no longer means an empty history."""
        return (self.checkpoint_version == 4 and self.journal is not None and self.journal._verified_prefix is not None
                and self.journal._verified_prefix.state.evictions > 0)

    def _bounded(self):
        """v4 once history actually left RAM (audit or Paper ledgers cut, or an order evicted)."""
        paper = self.paper
        return self._evicted() or (self.checkpoint_version == 4 and (self.audit._lr_base > 0 or paper is not None and (
            paper._lr_response_base or paper._lr_maker_base or paper._lr_unmodeled_base)))

    def _risk_audit(self):
        """G2 D1 subset (identical RiskInputs): latest CANCEL entries of cancel-pending orders, else the full audit."""
        active = self.store.active_orders(self.accounting.symbol)
        entries = self.audit.latest_cancel_entries(self.accounting.symbol,
                                                   tuple(order.client_order_id for order in active if order.cancel_pending))
        return tuple(self.audit.entries()) if entries is None else entries

    def _working_state(self):
        """v4 snapshot state once orders were retired: the live working set as the v3 witness shows it,
        plus resident orders, never the full history (which only the journal holds)."""
        prefix = self.journal._verified_prefix
        owners = prefix.state
        orders, index = v3.working_set_view(self.store, owners.working)
        return dict(schema="STARK_SESSION_SNAPSHOT_V4_WORKING_SET", working_set=dict(orders=orders, exchange_index=index),
            resident_orders=sorted(self.store.orders_by_client_id), accounting=codec.accounting_payload(self.accounting),
            processed_fill_ids=sorted(self.fills), risk_session=codec.session_payload(self.risk),
            id_generator=dict(prefix=self.ids.prefix, next_sequence=self.ids.next_sequence),
            last_local_ms=self.guard.last_local_ms, audit=dict(count=self.audit.entry_count(), chain=owners.audit_chain),
            closed=dict(count=owners.closed[0], chain=owners.closed[1]), fills=dict(count=owners.fill_count, chain=owners.fill_chain),
            evictions=owners.evictions)

    def snapshot(self):
        if self._bounded():
            return SessionSnapshot(self.session_id, str(self.path), self.completed_cycles,
                _canonical_payload(self._working_state()), self.paper.orders_snapshot(),
                self.paper.retained_execution_responses(), self.paper.current_time_ms, self.paper.failed,
                self.paper.execution_evidence_complete, self.last_checkpoint, self.quarantine_reason,
                self.paper.retained_unmodeled())
        state = _state(self.store, self.audit, self.accounting, self.fills, self.risk, self.ids, self.guard)
        return SessionSnapshot(self.session_id, str(self.path), self.completed_cycles, _canonical_payload(state),
            self.paper.orders_snapshot(), self.paper.execution_responses_snapshot(), self.paper.current_time_ms,
            self.paper.failed, self.paper.execution_evidence_complete, self.last_checkpoint, self.quarantine_reason,
            self.paper.unmodeled_fill_opportunities())

    def advance_verification(self, max_records=None):
        """D-LR-9: advance the independent streaming verification between cycles (v4 only).

        The same replay the halt performs, done progressively: its own read-only
        connection and owners, the committed bytes only, every transition re-executed
        once from GENESIS. Never inside a cycle. A verification failure is terminal
        (the caller quarantines). Without any call the halt replays everything, as before.
        """
        started = perf_counter_ns()
        self.require_operational()
        _require(self.checkpoint_version == 4 and self.stage in ("IDLE", "INITIALIZATION"),
                 "progressive verification runs on a v4 session between cycles only")
        _require(max_records is None or (type(max_records) is int and max_records > 0), "invalid verification step")
        if self._verifier is None:
            self._verifier = StreamingVerifier(self.path, self.risk.risk_config, verified_genesis=self.genesis)
        processed = self._verifier.advance(max_records)
        return dict(records=processed, verified_records=self._verifier.records,
                    verified_checkpoints=self._verifier.cycles - 1, elapsed_ms=(perf_counter_ns() - started) / 1e6)

    def _halt_v4(self):
        """v4 clean halt: independent streaming replay, live owners equal to it, bounded reconciliation MATCH.

        Retired orders were compared with Paper (all checks MATCH, both terminal, no
        pending event) when they settled; the CLOSED chain binds them and the replay
        re-verifies every RETIRE. The full-history comparison of v3 is not repeated.
        D-LR-9: after progressive verification only the unverified tail is replayed; the
        whole file is then re-read (schema, SQLite integrity, every row) and must be
        byte-identical to what the verifier replayed, so no verified record changed since.
        """
        verifier, self._verifier = self._verifier, None
        if verifier is None:
            replay = replay_journal(self.path, self.risk.risk_config, verified_genesis=self.genesis)
        else:
            try:
                verifier.advance()
                replay = verifier.finish()
            finally:
                verifier.close()
            with closing(sqlite3.connect(read_only_journal_uri(self.path), uri=True)) as connection:
                _require(journal_seal(connection) == replay.seal,
                         "journal bytes changed after progressive verification")
        self._halt_replay = replay
        live = {key: v3._order(order) for key, order in self.store.orders_by_client_id.items()}
        replayed = {key: v3._order(order) for key, order in replay.order_store.orders_by_client_id.items()}
        # Multi-epoch: a verified barrier after the last checkpoint is a control tail, certifiable only with
        # its post-COMMIT completion proof (D-MEC-7); no fictitious cycle is run to end on a checkpoint.
        _require(not replay.control_tail or (self.multi_epoch and self.barrier_proof is not None
                 and replay.control_tail[-1].sequence == self.barrier_proof["sequence"])
                 or (self.evidence_segments and len(replay.control_tail) == 1 and self.barrier_proof is None
                     and _seal_tail(replay.control_tail[-1], replay.checkpoint_record)),
                 "a final barrier without its completion proof cannot be certified")
        _require(not replay.tail_records and replay.checkpoint_record == self.last_checkpoint
                 and replay.witness_sha256 == self.journal._verified_prefix.state.witness_sha256
                 and live == replayed and dict(self.store.client_id_by_exchange_id) == dict(replay.order_store.client_id_by_exchange_id)
                 and codec.accounting_payload(self.accounting) == codec.accounting_payload(replay.accounting_state)
                 and codec.session_payload(self.risk) == codec.session_payload(replay.risk_session)
                 and self.fills == replay.processed_fill_ids and self.audit.entry_count() == replay.audit_trail.entry_count()
                 and (self.ids.prefix, self.ids.next_sequence) == (replay.id_generator.prefix, replay.id_generator.next_sequence)
                 and self.guard.last_local_ms == replay.local_time_guard.last_local_ms
                 and self._bounded_reconciliation_health().state is HealthState.OK, "final evidence is not coherently covered")
        return self.last_checkpoint

    def halt(self):
        """Certify only a clean, flat, NORMAL session; otherwise quarantine it."""
        try:
            self.require_operational()
            v4 = self.checkpoint_version == 4 and self.completed_cycles > 0 and (self._bounded() or self.multi_epoch)
            rows = None if v4 else self.journal.read_records()
            inventory = self.accounting.base_quantity != 0
            _require(not self.store.active_orders(self.accounting.symbol)
                     and (not inventory or self._inventory_halt_admissible())
                     and self.paper.event_queue.peek_next() is None, "active exposure cannot be silently abandoned")
            if v4:
                rows = (self._halt_v4(),)
            elif self.completed_cycles == 0:
                _require(rows == (self.genesis,) and self.paper.orders_snapshot() == ()
                         and self.paper.execution_responses_snapshot() == () and self.paper.current_time_ms == self.initial_time
                         and json.loads(self.genesis.payload_json)["initial_state"] == json.loads(self.snapshot().state_json),
                         "initial session changed before clean halt")
            else:
                inspection = inspect_recovery_history(self.path, self.risk.risk_config, verified_genesis=self.genesis)
                _require(not inspection.tail_records and rows[-1] == self.last_checkpoint
                         and inspection.candidate.read_snapshot()["owners"] == json.loads(self.snapshot().state_json)
                         and reconcile_paper_state(inspection, self.paper).global_status is ComparisonStatus.MATCH,
                         "final evidence is not coherently covered")
            certificate = dict(version=2, session_id=self.session_id, genesis=asdict(self.genesis),
                               last_record=asdict(rows[-1]), lineage_sha256=codec.digest(self.lineage_link))
            if v4:
                # D-LR-8: seal the bytes this halt replayed; successors verify them, not the transitions.
                replay = self._halt_replay
                last = replay.control_tail[-1] if replay.control_tail else rows[-1]
                _require(replay.seal is not None and replay.seal["records"] == last.sequence
                         and codec.digest(replay.witness) == replay.witness_sha256, "halt seal does not cover the journal")
                certificate.update(version=3, seal=replay.seal, final_witness=replay.witness)
                if self.multi_epoch:
                    # Certificate 4 (D-MEC-7): last record and last execution checkpoint are distinct facts;
                    # seal V2 covers every record and index row, including every barrier.
                    certificate.update(version=4, last_record=asdict(last), last_checkpoint=asdict(rows[-1]),
                        clock=replay.clock, barrier_complete=self.barrier_proof if replay.control_tail
                        and replay.control_tail[-1].event_type == TRANSITION else None)
            if inventory:  # a distinct terminal outcome, never CLEAN: base, cost and cash are certified, not settled
                certificate.update(version=5, outcome=INVENTORY_OUTCOME, inventory_witness=dict(
                    accounting=codec.accounting_payload(self.accounting), latch=self.risk.latch.phase.value,
                    paper_failed=self.paper.failed, contract=self.succession_contract))
            _save_new(self.directory / (INVENTORY_HALT_FILE if inventory else "clean_halt.json"), certificate)
            return INVENTORY_OUTCOME if inventory else "CLEAN"
        except BaseException:
            self.quarantine("HALT_NOT_CLEAN")
            raise
        finally:
            self._close()

    def quarantine(self, reason, *, risk_decision: RiskDecision | None = None, manual_stop_requested=False):
        """Best effort explicit outcome; a missing/partial marker also denies a new start.

        Preserve the original failure identity. Never delete evidence or invent
        accounting/response outcomes. Cleanup errors cannot turn uncertainty clean.
        Optional native Risk diagnostics extend only this control marker;
        the journal records, schema and recovery authority stay unchanged.
        """
        self.quarantine_reason = reason
        if self.paper is not None:
            self.paper.invalidate_run()
        try:
            if self.directory is not None and not (self.directory / "quarantine.json").exists():
                marker = dict(version=1, session_id=self.session_id, stage=self.stage, reason=reason)
                if type(risk_decision) is RiskDecision:
                    risk_decision.__post_init__()
                    marker["risk_decision"] = _risk(risk_decision)
                if manual_stop_requested:
                    marker["manual_stop_requested"] = True
                try:
                    # Diagnostic observation only: includes retained/undelivered
                    # responses and owner balances, never restore or clean authority.
                    marker["session_snapshot"] = json.loads(json.dumps(asdict(self.snapshot()), allow_nan=False))
                    marker["paper_events_pending"] = self.paper.event_queue.peek_next() is not None
                except Exception as error:
                    marker["snapshot_unavailable"] = type(error).__name__
                _save_new(self.directory / "quarantine.json", marker)
        except BaseException:
            pass  # An unfinished session directory remains default-deny.
        finally:
            self._close()

    def _close(self):
        # Cleanup must preserve the original error/interrupt. An uncertain or
        # missing clean certificate denies subsequent initialization.
        verifier, self._verifier = getattr(self, "_verifier", None), None
        for owner in (verifier, self.journal, self.lease):
            if owner is not None:
                try:
                    owner.close()
                except BaseException:
                    pass
