"""Supervised Paper trial runner for public MEXC ETH/USDT. EXECUTION-DISABLED unless consented.

<dedicated runtime>\\python.exe -E -s -B -m research.run_mexc_supervised_paper --live --plan <json> --output <outside repo>
    Execution-disabled: the same composition up to the native preflight; no START, route or Paper advance.
... --execution paper-simulated --consent <json>
    SIMULATED Paper execution only, after a separate consent bound to this exact plan and runtime.
    The consent is spent (durable one-shot receipt in the consent registry) before any
    directory, network or Paper effect; a consumed consent, or a copy of it, is refused.

Sequence (one Clock qualification Q0, no renewal while ACTIVE):
runtime attestation -> Q0 -> metadata -> feed bootstrap/features -> Market Readiness
WITHOUT any session (fresh-enough lastTrade, book inside the venue band, Q0 margin;
bounded wait) -> owner init (GENESIS declares window and venue; the owned frontier is
fixed here) -> one bounded synchronous backlog conversion -> native preflight in the
same iteration (Health/venue/Q0/forecast from the OWNED frontier, single attempt) ->
absolute calendar from that D -> arming barrier before the first START -> cycles ->
sticky window closure and native drain -> halt -> feed shutdown -> one independent
closure observation -> evidence verification.
No private client, credential, order endpoint, second book/reducer/deduplicator or
execution engine exists in this path. PaperExchange is the only venue.

Multi-epoch (opt-in plan key `multi_epoch`, approved 2026-10-17; never in a frozen safety profile):
Q0 is epoch 0 of a renewable Clock. Between completed cycles, when the margin requires it, one
bounded campaign against the PUBLIC MEXC time endpoint (the same one Q0 uses; no private client)
selects a candidate, which the owner installs through its durable barrier (D-MEC). With
`evidence_segments` the frames and evidence are written as sealed segments (D-LR-10); with
`provisional_verification` a separate process verifies each sealed segment while the session runs.
Without the key the runner is unchanged: one Q0, no HTTP while ACTIVE.
"""
import argparse
import asyncio
from collections import Counter, deque
from contextlib import closing
import sqlite3
import subprocess
import sys
from dataclasses import asdict, fields, replace
from decimal import Decimal
import json
from pathlib import Path
import time
from uuid import uuid4

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.causal_clock import TimedProfile
from integration.integration_files.epoch_clock import EpochTimedProfile, ExchangeEpoch, SessionLocalClock
from integration.integration_files.epoch_renewal import ClockCampaign, EpochRenewalError, EpochRenewalMonitor, RenewalLimits
from integration.integration_files.decision_schedule import DecisionSchedule, NS_PER_MS
from integration.integration_files.market_event_adapter import MarketEventAdapter
from integration.integration_files.public_clock import acquire_clock, check_live_clock, closure_check
from integration.integration_files.risk_session_state import start_risk_session
from integration.integration_files.shadow_consumer import build_shadow_market, drain_frames, percentiles
from market_data.market_files.book_integrity import BookValidity
from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from market_data.market_files.mexc_feed_evidence import MexcFrameBuffer, sample_receive_clock
from market_data.market_files.mexc_stream_supervisor import MexcStreamSupervisor
from market_data.market_files.trade_id_store import TradeIdStore
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from paper_execution.paper_files.paper_models import PlaceArrivalPolicy
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from recovery.recovery_files.health_evidence import TimedHealthPolicy
from recovery.recovery_files.consent_registry import ConsentRegistryError, reserve_consent
from recovery.recovery_files.durable_journal import fetch_record, read_only_journal_uri
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.runtime_attestation import attest_runtime
from recovery.recovery_files.execution_evidence import DIAGNOSTICS_SCHEMA, DIAGNOSTICS_SCHEMA_V3
from recovery.recovery_files.supervised_trial import (MarketReadiness, ReadinessPolicy, SupervisedTrial, TrialContractError,
                                                      TrialTiming, canonical_sha256, require_public_only, verify_consent)
from recovery.recovery_files.trial_contract import LastTradeTracker, OpeningWindow, VenueContract
from recovery.recovery_files.trial_evidence import TrialEvidence, verify_trial_evidence
from recovery.recovery_files.epoch_journal import ASSUMPTIONS, LIMITS, campaign_sha256
from recovery.recovery_files.epoch_trial import EpochSupervisedTrial, EpochTrialEvidence, SegmentedEpochTrialEvidence
from recovery.recovery_files.evidence_segments import (EvidenceSegmentError, EvidenceSegments, SegmentedFrames,
                                                       validate_segment_policy)
from research.public_rest import PublicRESTRecorder
from common.instrument import ETH_USDT, Instrument, InstrumentError
from recovery.recovery_files import state_codec
from research.run_mexc_recovery_shadow import json_scalar, risk_config
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskLatch

PLAN_SCHEMA = "STARK_SUPERVISED_PAPER_PLAN_V1"
PLAN_KEYS = {"schema", "symbol", "trial", "clock", "bootstrap_seconds", "poll_ms", "http_timeout_ms", "max_frames",
             "max_bytes", "trade_retention_limit", "max_pending_events", "evidence_max_bytes", "max_rest_requests",
             "max_rest_bytes", "venue_last_trade_max_age_ms", "completeness_ref", "health_policy", "owner_inputs",
             "risk_config", "readiness"}
# A4 (opt-in): the driver's trade-ID ledger on disk. Absent = today's in-RAM ledger, byte for byte.
OPTIONAL_PLAN_KEYS = {"trade_id_store", "multi_epoch"}
# Orchestrated plans (opt-in, separate schema): one explicit instrument, the persistent Recovery domain and
# the verified predecessor's Accounting. Plans of PLAN_SCHEMA stay ETH/USDT-only and are validated as before.
ORCHESTRATED_PLAN_SCHEMA = "STARK_ORCHESTRATED_PAPER_PLAN_V1"
ORCHESTRATION_KEYS = {"instrument", "recovery_root", "initial_accounting", "decision_id", "stop_file", "domain_id"}
ORCHESTRATION_OPTIONAL = {"succession_contract"}
# Release gates of the integrated multi-symbol consent (C) and succession contract (A1/B1): wired end to end and
# qualified offline; False keeps every public activation refused before any effect. Setting either to True is the
# operator's explicit release decision after crash tests, mutations, regressions and real-feed qualification.
ORCHESTRATED_CONSENT_RELEASED = False
SUCCESSION_CONTRACT_RELEASED = False
ACCOUNTING_KEYS = {"symbol", "base_quantity", "quote_quantity", "average_cost", "realized_pnl", "fees_paid_quote"}
MULTI_EPOCH_KEYS = {"clock_policy_limits", "renewal", "exchange_width_limit_ms"}
MULTI_EPOCH_OPTIONAL = {"evidence_segments", "segment_budget_bytes", "provisional_verification", "journal_dictionary"}
TRADE_ID_STORE_BOUNDS = (("max_rows", 1, 50_000_000), ("max_bytes", 1 << 20, 8 << 30), ("cache_kib", 64, 65536))
# Outside the repository and outside every trial directory; never created implicitly.
DEFAULT_CONSENT_REGISTRY = Path(__file__).resolve().parents[2] / "stark_consent_registry"


def validate_paper_plan(plan):
    """Strict, explicit plan; trial timing must equal the Risk deadlines and the session profile."""
    orchestrated = type(plan) is dict and plan.get("schema") == ORCHESTRATED_PLAN_SCHEMA
    if (type(plan) is not dict
            or set(plan) - OPTIONAL_PLAN_KEYS != PLAN_KEYS | ({"orchestration"} if orchestrated else set())
            or plan["schema"] != (ORCHESTRATED_PLAN_SCHEMA if orchestrated else PLAN_SCHEMA)
            or (not orchestrated and plan["symbol"] != "ETH/USDT")):
        raise TrialContractError("complete explicit supervised Paper plan required")
    if orchestrated:
        validate_orchestration(plan)
    if "trade_id_store" in plan:
        store = plan["trade_id_store"]
        if type(store) is not dict or set(store) != {name for name, _, _ in TRADE_ID_STORE_BOUNDS}:
            raise TrialContractError("explicit trade_id_store limits required")
        for name, low, high in TRADE_ID_STORE_BOUNDS:
            if type(store[name]) is not int or not low <= store[name] <= high:
                raise TrialContractError("invalid trade_id_store bound: " + name)
        if "safety_profile" in plan["owner_inputs"]:
            # Frozen safety profiles stay byte-identical: none of them declares the on-disk ledger.
            raise TrialContractError("a frozen safety profile does not admit trade_id_store")
    timing = TrialTiming(**plan["trial"])
    if "multi_epoch" in plan:
        validate_multi_epoch(plan, timing)
    clock = plan["clock"]
    if set(clock) != {"samples", "timeout_seconds", "campaign_seconds", "quantization_ms", "server_event_skew_ms",
                      "drift_ppm", "local_drift_ppm", "wall_tolerance_ns"}:
        raise TrialContractError("explicit Clock declaration required")
    for key, low, high in (("bootstrap_seconds", 10, 300), ("poll_ms", 5, 100), ("http_timeout_ms", 1000, 20000),
                           ("max_frames", 1, 200000), ("max_bytes", 1024, 256 * 1024 * 1024),
                           ("trade_retention_limit", 1, 10000), ("max_pending_events", 1, 100000),
                           ("evidence_max_bytes", 1 << 16, 64 << 20), ("max_rest_requests", 8, 64),
                           ("max_rest_bytes", 1024, 8 << 20), ("venue_last_trade_max_age_ms", 1, 60000)):
        if type(plan[key]) is not int or not low <= plan[key] <= high:
            raise TrialContractError("invalid supervised Paper bound: " + key)
    if plan["max_rest_requests"] < clock["samples"] + 4:
        raise TrialContractError("REST capacity must cover Q0, metadata, bootstrap and closure")
    config = risk_config(plan["risk_config"])
    PlaceArrivalPolicy(plan["owner_inputs"].get("place_arrival_policy", PlaceArrivalPolicy.HISTORICAL_REST.value))
    if type(plan["owner_inputs"].get("incremental_recovery", False)) is not bool:
        raise TrialContractError("incremental_recovery must be bool")
    checkpoint = plan["owner_inputs"].get("checkpoint_version", 2)
    if type(checkpoint) is not int or checkpoint not in (2, 3, 4) or (
            checkpoint in (3, 4) and not plan["owner_inputs"].get("incremental_recovery", False)):
        raise TrialContractError("checkpoint_version must be 2, or 3/4 with incremental_recovery")
    # Long-run (opt-in): diagnostics V3; checkpoint v4 keeps no full Paper history, so it requires V3.
    diagnostics = plan["owner_inputs"].get("execution_diagnostics", "V2")
    if diagnostics not in ("V2", "V3") or (checkpoint == 4 and diagnostics != "V3"):
        raise TrialContractError("execution_diagnostics must be V2 or V3; checkpoint v4 requires V3")
    # D-LR-9 (opt-in): independent verification advanced between cycles, so the halt replays only a tail.
    progressive = plan["owner_inputs"].get("progressive_verification", False)
    if type(progressive) is not bool or (progressive and checkpoint != 4):
        raise TrialContractError("progressive_verification must be bool and requires checkpoint v4")
    if "safety_profile" in plan["owner_inputs"]:
        from research.ER05_FWD01_ENGINEERING_CONSOLIDATION.safety import validate_profile
        validate_profile(plan)
    if (config.pending_new_timeout.limit, config.cancel_pending_timeout.limit) != (
            timing.pending_new_timeout_ms, timing.cancel_pending_timeout_ms):
        raise TrialContractError("Risk deadlines must equal the declared trial timing")
    TimedHealthPolicy(**plan["health_policy"])
    readiness = ReadinessPolicy(**plan["readiness"])
    if readiness.max_last_trade_age_ms > plan["venue_last_trade_max_age_ms"]:
        raise TrialContractError("readiness lastTrade age cannot be looser than the venue gate")
    if readiness.max_wait_ms > plan["bootstrap_seconds"] * 1000:
        raise TrialContractError("readiness wait must fit inside the declared bootstrap budget")
    if timing.preflight_attempts != 1:
        raise TrialContractError("readiness-gated arming allows exactly one native preflight")
    return timing


def validate_orchestration(plan):
    """One explicit instrument; the persistent domain; the initial Accounting exactly as declared by the plan.

    Recovery re-verifies at GENESIS that this Accounting equals the verified predecessor's final one
    (or that the domain is empty): a plan cannot invent balances. Frozen profiles are not admitted.
    """
    value = plan["orchestration"]
    if type(value) is not dict or not ORCHESTRATION_KEYS <= set(value) <= ORCHESTRATION_KEYS | ORCHESTRATION_OPTIONAL:
        raise TrialContractError("explicit orchestration declaration required")
    if "succession_contract" in value:
        from recovery.recovery_files.succession_contract import SuccessionContractError, validate_contract
        try:
            validate_contract(value["succession_contract"])
        except SuccessionContractError as error:
            raise TrialContractError(str(error)) from error
    try:
        instrument = Instrument.from_payload(value["instrument"])
    except InstrumentError as error:
        raise TrialContractError("invalid orchestrated instrument: " + str(error)) from error
    if plan["symbol"] != instrument.symbol or "safety_profile" in plan["owner_inputs"] or "multi_epoch" not in plan:
        raise TrialContractError("orchestrated plans name their instrument, admit no frozen profile and are multi-epoch")
    accounting = value["initial_accounting"]
    if type(accounting) is not dict or set(accounting) != ACCOUNTING_KEYS or accounting["symbol"] != instrument.symbol:
        raise TrialContractError("explicit initial Accounting of the planned instrument required")
    try:
        state = state_codec.accounting(accounting)
    except (TypeError, ValueError, ArithmeticError) as error:
        raise TrialContractError("invalid initial Accounting") from error
    values = plan["owner_inputs"]
    if (not all(Decimal(v).is_finite() for v in (accounting["base_quantity"], accounting["quote_quantity"],
                                                    accounting["realized_pnl"], accounting["fees_paid_quote"]))
            or state.base_quantity < 0 or state.quote_quantity < 0 or state.fees_paid_quote < 0
            or (state.base_quantity == 0) != (state.average_cost is None)
            or Decimal(str(values["base_quantity"])) != state.base_quantity
            or Decimal(str(values["quote_quantity"])) != state.quote_quantity):
        raise TrialContractError("initial Accounting must be finite, consistent and equal the owner inputs")
    for name in ("recovery_root", "stop_file"):
        if type(value[name]) is not str or not Path(value[name]).is_absolute():
            raise TrialContractError(name + " must be an absolute path")
    for name in ("decision_id", "domain_id"):
        if type(value[name]) is not str or not value[name]:
            raise TrialContractError(name + " required")
    return instrument


def plan_instrument(plan):
    orchestration = plan.get("orchestration")
    return ETH_USDT if orchestration is None else Instrument.from_payload(orchestration["instrument"])


def validate_multi_epoch(plan, timing):
    """The opt-in multi-epoch declaration: explicit limits, the long-run v4/V3 owners, never a frozen profile."""
    value, inputs = plan["multi_epoch"], plan["owner_inputs"]
    if type(value) is not dict or not MULTI_EPOCH_KEYS <= set(value) <= MULTI_EPOCH_KEYS | MULTI_EPOCH_OPTIONAL:
        raise TrialContractError("explicit multi_epoch declaration required")
    if "safety_profile" in inputs:
        raise TrialContractError("a frozen safety profile does not admit multi_epoch")
    if (inputs.get("checkpoint_version") != 4 or inputs.get("incremental_recovery") is not True
            or inputs.get("execution_diagnostics") != "V3"):
        raise TrialContractError("multi_epoch requires checkpoint v4, incremental recovery and diagnostics V3")
    limits = value["clock_policy_limits"]
    if type(limits) is not dict or set(limits) != set(LIMITS) or any(type(v) is not int or v < 1 for v in limits.values()):
        raise TrialContractError("explicit Clock policy limits required")
    if limits["cadence_ms"] != timing.cadence_ms or limits["max_total_cycles"] < timing.max_trial_cycles:
        raise TrialContractError("Clock policy cadence and capacity must cover the declared trial")
    try:
        renewal = RenewalLimits(**value["renewal"])
    except (TypeError, EpochRenewalError) as error:
        raise TrialContractError("invalid renewal limits: " + str(error)) from error
    if renewal.samples != plan["clock"]["samples"]:
        raise TrialContractError("a renewal campaign uses the same fixed attempt count as Q0")
    width = value["exchange_width_limit_ms"]
    if type(width) is not int or not 1 <= width <= 60_000:
        raise TrialContractError("invalid exchange width limit")
    if "evidence_segments" in value:
        try:
            validate_segment_policy(value["evidence_segments"])
        except EvidenceSegmentError as error:
            raise TrialContractError(str(error)) from error
    budget = value.get("segment_budget_bytes")
    if budget is not None and (type(budget) is not int or budget < (1 << 20) or "evidence_segments" not in value):
        raise TrialContractError("a segment budget is at least 1 MiB and requires evidence segments")
    provisional = value.get("provisional_verification", False)
    if type(provisional) is not bool or (provisional and "evidence_segments" not in value):
        raise TrialContractError("provisional verification is bool and requires evidence segments")
    if "journal_dictionary" in value:  # journal container 7: a dictionary shipped with the code, by digest
        from recovery.recovery_files.journal_codec import JournalCodecError, dictionary_file
        try:
            dictionary_file(value["journal_dictionary"])
        except (OSError, TypeError, JournalCodecError) as error:
            raise TrialContractError("journal_dictionary must name a shipped dictionary") from error
    return value


def multi_epoch_q0_floor_ms(multi, timing):
    """Q0 a multi-epoch session needs at readiness, and keeps while execution-disabled observes.

    The renewal monitor's DRAIN threshold (first renewal procedure, reaction and stop reserve) plus the
    trial's Q0 safety margin, not the whole trial: later epochs come from renewals, and the owned segment
    forecast at preflight stays authoritative.
    """
    limits = RenewalLimits(**multi["renewal"])
    return limits.procedure_ms + limits.reaction_ms + limits.stop_reserve_ms + timing.q0_safety_margin_ms


def disabled_q0_window_complete(q, now_monotonic_ns, floor_ms):
    """Execution-disabled multi-epoch: no completed cycle, hence no renewal. Observation ends cleanly while
    Q0 still holds the floor (renewal procedure, stop reserve and safety margin), never on Q0 expiry."""
    return (q.expires_monotonic_ns - now_monotonic_ns) // NS_PER_MS < floor_ms


class LiveRenewer:
    """Between completed cycles: margin, one bounded PUBLIC-time campaign, the owner's durable barrier.

    The campaign is nonblocking (one probe task at a time, harvested by poll); the selected candidate
    is installed only by trial.renew (the owner's barrier). DRAIN closes the openings instead of rescuing.
    Every failure is terminal for the session (the owner quarantines it), never a fallback.
    """

    def __init__(self, owner, trial, fetch_time, limits, exchange_width_limit_ms, sampler=sample_receive_clock):
        self.owner, self.trial, self.fetch, self.limits, self.width, self.sampler = (
            owner, trial, fetch_time, limits, exchange_width_limit_ms, sampler)
        self.monitor = EpochRenewalMonitor(owner.clock_view)
        self.campaign, self.results, self.draining = None, [], False

    async def step(self, market_of):
        if self.draining or self.trial.stop_reason:
            return
        try:
            observed = self.sampler()
            self.monitor.observe(observed)
            status = self.monitor.assess(observed, self.limits, exchange_width_limit_ms=self.width,
                remaining_campaign_ms=None if self.campaign is None else
                max(0, (self.campaign.deadline - observed.monotonic_after_ns) // NS_PER_MS))
            if status["action"] == "DRAIN":
                if self.campaign is not None:
                    raise EpochRenewalError("campaign no longer fits the reserved margin")
                self.owner.request_clock_drain()
                self.trial.evidence.append("CLOCK_DRAIN", dict(reason=status["reason"]))
                self.draining = True
                return
            if self.campaign is None and status["action"] == "ACQUIRE_CANDIDATE":
                self.campaign = ClockCampaign(fetch_time=self.fetch, clock_sampler=self.sampler,
                    view=self.owner.clock_view, limits=self.limits, qualification_ref="MEXC_PUBLIC_TIME_RENEWAL")
                self.campaign.start(observed)
            if self.campaign is None or self.campaign.poll() != "READY":
                return
            candidate, campaign = self.campaign.take()
            closure = await self.campaign.independent_closure()
            started = time.monotonic_ns()
            result = self.trial.renew(market=market_of(), candidate=candidate, campaign=campaign, closure=closure)
            self.monitor.adopt_view(self.owner.clock_view)
            self.results.append(dict(epoch=result["epoch_index"], prepare_ms=result["prepare_ms"],
                commit_to_complete_ms=result["commit_to_complete_ms"], barrier_ms=(time.monotonic_ns() - started) / 1e6,
                carried_orders=result["carried_orders"], carried_events=result["carried_public_events"]))
            await self.close()
        except BaseException as error:
            await self.close()
            if self.owner.state is RecoveryState.RUNNING:
                self.owner.fail_clock_renewal(f"{type(error).__name__}: {error}")
            self.trial.stop_reason = "CLOCK_RENEWAL_FAILED"
            self.trial.evidence.append("RENEWAL_FAILED", dict(error=f"{type(error).__name__}: {error}"))

    async def close(self):
        campaign, self.campaign = self.campaign, None
        if campaign is not None:
            await campaign.close()


def initialize_paper_owner(owner, root, market, source, qualification, plan, timing, venue, session_start,
                           q0_campaign=None):
    values = plan["owner_inputs"]
    constraints = InstrumentConstraints(**values["instrument_constraints"])
    execution = ExecutionConstraints(constraints, **values["execution_constraints"])
    if "orchestration" in plan:  # the verified predecessor's final Accounting (Recovery re-checks at GENESIS)
        account = state_codec.accounting(plan["orchestration"]["initial_accounting"])
    else:
        account = AccountingState("ETH/USDT", Decimal(values["base_quantity"]), Decimal(values["quote_quantity"]), None,
                                  Decimal(0), Decimal(0))
    risk = start_risk_session(account, market, risk_config(plan["risk_config"]), RiskLatch(LatchPhase.NORMAL, None, (), None))
    multi = plan.get("multi_epoch")
    if multi is None:
        profile = TimedProfile(qualification=qualification, clock_sampler=sample_receive_clock,
            publication_delay_ms=timing.publication_delay_ms, routing_budget_ms=timing.routing_budget_ms,
            feedback_budget_ms=timing.feedback_budget_ms, max_step_ms=timing.max_step_ms,
            expiry_margin_ms=timing.expiry_margin_ms, completeness_ref=plan["completeness_ref"])
    else:
        # Q0 becomes epoch 0 of the session Clock; A0 is Q0's anchor, the horizon the declared session duration.
        policy = {name: getattr(qualification, name) for name in ASSUMPTIONS} | dict(multi["clock_policy_limits"])
        horizon = qualification.anchor.monotonic_before_ns + policy["max_session_duration_ms"] * NS_PER_MS
        local = SessionLocalClock(qualification.anchor, qualification.wall_monotonic_tolerance_ns,
                                  qualification.local_drift_ppm, horizon)
        profile = EpochTimedProfile(local=local, q0=ExchangeEpoch(0, qualification, campaign_sha256(q0_campaign), None),
            policy=policy, clock_sampler=sample_receive_clock, publication_delay_ms=timing.publication_delay_ms,
            routing_budget_ms=timing.routing_budget_ms, feedback_budget_ms=timing.feedback_budget_ms,
            max_step_ms=timing.max_step_ms, expiry_margin_ms=timing.expiry_margin_ms,
            completeness_ref=plan["completeness_ref"])
    observed = sample_receive_clock()
    initial = qualification.exchange_interval(observed.monotonic_before_ns)[0] - timing.publication_delay_ms
    window = OpeningWindow(timing.opening_cycles, qualification.local_ms(session_start) + timing.opening_deadline_ms)
    return owner.initialize_fresh_session(session_root=root, market_state=market, initial_exchange_ms=initial,
        accounting_state=account, risk_session=risk, risk_control=ControlInputs(False),
        fee_schedule=FeeSchedule(**{k: Decimal(v) for k, v in values["fee_schedule"].items()}),
        quote_config=QuoteConfig(**values["quote_config"]), instrument_constraints=constraints,
        execution_constraints=execution, inventory_config=InventoryConfig(**values["inventory_config"]),
        latency_config=PaperLatencyConfig(**values["latency_config"]), timed_profile=profile,
        market_data_source=source, health_policy=TimedHealthPolicy(**plan["health_policy"]),
        opening_window=window, venue=venue,
        place_arrival_policy=PlaceArrivalPolicy(values.get("place_arrival_policy", PlaceArrivalPolicy.HISTORICAL_REST.value)),
        incremental_recovery=values.get("incremental_recovery", False),
        checkpoint_version=values.get("checkpoint_version", 2),
        **({} if multi is None or "evidence_segments" not in multi else
           dict(evidence_segments=multi["evidence_segments"])),
        **({} if multi is None or "journal_dictionary" not in multi else
           dict(journal_dictionary=multi["journal_dictionary"])),
        **({} if "succession_contract" not in plan.get("orchestration", {}) else
           dict(succession_contract=plan["orchestration"]["succession_contract"]))), execution


def authorize_execution(consent, *, plan_sha256, runtime_manifest_sha256, registry, output, now_wall_ms, plan=None):
    """Execution-disabled needs no consent and never touches the registry.

    Otherwise: verify the consent, then spend it durably. The receipt exists before
    this returns; any later failure leaves the consent consumed (no retry, no reset).
    """
    if consent is None:
        return False
    from recovery.recovery_files.orchestrated_consent import SCHEMA as ORCHESTRATED_CONSENT, verify_orchestrated_consent
    if type(consent) is dict and consent.get("schema") == ORCHESTRATED_CONSENT:
        # STARK_ORCHESTRATED_CONSENT_V1: one plan, instrument, domain and runtime; spent in the same one-shot registry.
        if not ORCHESTRATED_CONSENT_RELEASED:
            raise TrialContractError("ORCHESTRATED_CONSENT_NOT_RELEASED")
        if type(plan) is not dict or "orchestration" not in plan or canonical_sha256(plan) != plan_sha256:
            raise TrialContractError("CONSENT_REQUIRES_THE_EXACT_ORCHESTRATED_PLAN")
        verified = verify_orchestrated_consent(consent, plan=plan, domain_id=plan["orchestration"]["domain_id"],
                                               runtime_manifest_sha256=runtime_manifest_sha256, now_wall_ms=now_wall_ms)
    else:
        verified = verify_consent(consent, plan_sha256=plan_sha256, runtime_manifest_sha256=runtime_manifest_sha256,
                                  now_wall_ms=now_wall_ms)
    registry, output = Path(registry).resolve(), Path(output).resolve()
    repo = Path(__file__).resolve().parents[1]
    if registry == repo or repo in registry.parents or registry == output or output in registry.parents:
        raise ConsentRegistryError("CONSENT_REGISTRY_MUST_BE_OUTSIDE_REPOSITORY_AND_TRIAL")
    return dict(verified, consent_receipt=reserve_consent(registry, verified, plan_sha256=plan_sha256,
        runtime_manifest_sha256=runtime_manifest_sha256, output=output, now_wall_ms=now_wall_ms))


async def run_supervised_paper(output, plan, *, consent=None, consent_registry=DEFAULT_CONSENT_REGISTRY):
    timing = validate_paper_plan(plan)
    attestation = attest_runtime()  # fail-closed before any directory, journal or network
    plan_sha256 = canonical_sha256(plan)
    directory = Path(output).resolve()
    repo = Path(__file__).resolve().parents[1]
    if directory == repo or repo in directory.parents:
        raise TrialContractError("trial output must stay outside the repository")
    if directory.exists():
        raise TrialContractError("trial output already exists")  # before a consent could be spent
    instrument, orchestration = plan_instrument(plan), plan.get("orchestration")
    if (consent is not None and instrument != ETH_USDT
            and not (type(consent) is dict and consent.get("schema") == "STARK_ORCHESTRATED_CONSENT_V1")):
        # The released consent statement names ETH/USDT: it can never authorize another instrument.
        raise TrialContractError("CONSENT_CONTRACT_NAMES_ETH_USDT_ONLY")
    if orchestration is not None and "succession_contract" in orchestration and not SUCCESSION_CONTRACT_RELEASED:
        raise TrialContractError("SUCCESSION_CONTRACT_NOT_RELEASED")  # before any consent, directory or network
    execution = authorize_execution(consent, plan_sha256=plan_sha256, runtime_manifest_sha256=attestation["manifest_sha256"],
        registry=consent_registry, output=directory, now_wall_ms=time.time_ns() // NS_PER_MS, plan=plan)
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "plan.json").write_text(json.dumps(plan, indent=1, sort_keys=True, allow_nan=False))
    (directory / "runtime_attestation.json").write_text(json.dumps(attestation, indent=1, sort_keys=True))
    result = dict(plan_sha256=plan_sha256, execution=execution or "DISABLED", runtime=attestation["runtime"],
                  stop_reason=None, counts=Counter(), paper_qualified=False)
    metrics = {k: [] for k in ("receipt_to_consumer_ms", "receive_to_available_ms", "publication_minus_receive_wall_ms",
                               "loop_block_ms", "lateness_ms", "verification_ms")}
    supervisor = MexcStreamSupervisor((instrument.symbol,), startup_timeout_seconds=min(20, plan["bootstrap_seconds"]),
                                      exchange_factory=lambda shared: source)
    source = trial = adapter = q = None
    owner, tracker = RecoveryCoordinator(), LastTradeTracker()
    multi = plan.get("multi_epoch")
    segments = None if multi is None else multi.get("evidence_segments")
    # D-LR-10: per-segment capacity (the writer fails closed); the plan's single-file caps apply otherwise.
    frames_file = (directory / "frames.ndjson").open("xb") if segments is None else SegmentedFrames(directory, segments)
    frame_caps = dict(max_frames=plan["max_frames"], max_bytes=plan["max_bytes"]) if segments is None else \
        dict(max_frames=2 ** 62, max_bytes=2 ** 62)
    renewer = segmenter = provisional = genesis = closure_view = None
    drain_requested = False

    def view():
        """The Clock of the next decision: Q0, or the owned active epoch (multi-epoch)."""
        current = owner.clock_view if multi is not None and owner.state is RecoveryState.RUNNING else None
        return current or q
    buffer, progress = deque(), dict(frames=0, bytes=0)
    count = written = 0
    trade_store = None
    try:
        source_id, ledger = uuid4().hex, dict(max_trade_ids=plan["trade_retention_limit"])
        if "trade_id_store" in plan:
            # Created fresh and exclusive in the trial directory, on this thread, before the driver; it is a
            # diagnostic artifact of the session, not evidence. Its limits replace the in-RAM ledger caps.
            limits = plan["trade_id_store"]
            trade_store = TradeIdStore.create(directory / "trade_ids.sqlite", max_rows=limits["max_rows"],
                max_bytes=limits["max_bytes"], cache_kib=limits["cache_kib"],
                binding=dict(source_id=source_id, provenance="CCXT_SHARED_CLIENT", transport_generation=1))
            ledger = dict(max_trade_ids=limits["max_rows"], max_trade_id_bytes=limits["max_bytes"], trade_id_store=trade_store)
        source = MexcCausalDriver(dict(newUpdates=True, enableRateLimit=True, timeout=plan["http_timeout_ms"]),
            supervisor=supervisor.book_supervisor, frame_buffer=MexcFrameBuffer(source_id, provenance="CCXT_SHARED_CLIENT",
                max_frames=512, max_bytes=8 * 1024 * 1024, wall_monotonic_tolerance_ns=plan["clock"]["wall_tolerance_ns"]),
            **({} if orchestration is None else dict(instrument=instrument)), **ledger)  # legacy: unchanged kwargs
        require_public_only(source)
        recorder = PublicRESTRecorder(source, directory / "public_rest.ndjson", max_requests=plan["max_rest_requests"],
                                      max_bytes=plan["max_rest_bytes"])
        started = time.monotonic_ns()
        # Multi-epoch: Q0 covers the bootstrap and one epoch lifetime; renewals cover the rest of the session.
        horizon_ms = plan["bootstrap_seconds"] * 1000 + (timing.required_q0_ms(0) if multi is None
                                                         else multi["renewal"]["epoch_lifetime_ms"])
        c = plan["clock"]
        q, selection = await acquire_clock(source.fetch_time, samples=c["samples"], timeout_seconds=c["timeout_seconds"],
            campaign_seconds=c["campaign_seconds"], expires_monotonic_ns=started + horizon_ms * NS_PER_MS,
            assumptions=dict(quantization_ms=c["quantization_ms"], server_event_skew_ms=c["server_event_skew_ms"],
                drift_ppm=c["drift_ppm"], wall_monotonic_tolerance_ns=c["wall_tolerance_ns"],
                qualification_ref="D14B7_Q0_SINGLE_TRIAL_QUALIFICATION"), output=directory / "clock_samples.ndjson")
        q = replace(q, local_drift_ppm=c["local_drift_ppm"])
        result["q0"] = dict(selection={k: v for k, v in selection.items() if k != "rows"}, qualification=asdict(q),
                            horizon_ms=horizon_ms)
        async with asyncio.timeout(c["timeout_seconds"]):
            source.set_markets(await source.fetch_spot_markets({"symbol": instrument.market_id}))
        market_meta = source.market(instrument.symbol)
        (directory / "market_metadata.json").write_text(json.dumps(market_meta, indent=1, allow_nan=False))
        values = plan["owner_inputs"]
        if (market_meta.get("active") is not True or market_meta["precision"]["price"] != values["instrument_constraints"]["tick_size"]
                or market_meta["precision"]["amount"] != values["execution_constraints"]["amount_step"]):
            raise TrialContractError("REFRESHED_VENUE_DIFFERS_FROM_PLAN")
        if orchestration is not None:
            try:
                refreshed = Instrument.from_market(market_meta)
            except InstrumentError:
                refreshed = None
            if refreshed != instrument:
                raise TrialContractError("REFRESHED_VENUE_DIFFERS_FROM_PLAN")
        market_json = json.dumps(market_meta, sort_keys=True, allow_nan=False)
        venue = VenueContract(market_json, plan["venue_last_trade_max_age_ms"], tracker, instrument)
        first_epoch_ms = None if multi is None else multi_epoch_q0_floor_ms(multi, timing)
        readiness = MarketReadiness(policy=ReadinessPolicy(**plan["readiness"]), timing=timing, qualification=q,
                                    market_json=market_json, venue_max_age_ms=plan["venue_last_trade_max_age_ms"],
                                    required_q0_ms=first_epoch_ms, instrument=instrument)
        result["readiness"] = dict(evaluations=0, not_ready=Counter())
        await supervisor.start()
        stream = supervisor.streams[instrument.symbol]
        stream["raw_state"]["trade_retention_limit"] = plan["trade_retention_limit"]
        bootstrap_deadline = started + plan["bootstrap_seconds"] * 1_000_000_000
        state, schedule, stop = "BOOTSTRAP", None, None
        while stop is None:
            loop_start = time.monotonic_ns()
            check_live_clock(view(), sample_receive_clock())  # local only (multi-epoch: renewal campaigns only)
            if source.failure or source.frame_buffer.failure:
                raise TrialContractError("FEED_FAULT: " + str(source.failure or source.frame_buffer.failure))
            status = supervisor.book_supervisor.books[instrument.symbol]
            if status.state in (BookValidity.INVALID, BookValidity.FAIL_STOP):
                raise TrialContractError("BOOK_INVALID: " + str(status.invalidation_reason))
            if adapter is None:
                batch, count, written = drain_frames(source, frames_file, count=count, written_bytes=written,
                    metrics=metrics, progress=progress, **frame_caps)
                if len(buffer) + len(batch) > plan["max_frames"]:
                    raise TrialContractError("CONVERSION_BACKLOG_CAPACITY_EXCEEDED")
                buffer.extend(batch)
                readiness.observe_frames(batch)  # same original frames, diagnostic tracker only
            stream["trade_events"].clear()  # originals retained in frames.ndjson
            if state == "BOOTSTRAP":
                if loop_start > bootstrap_deadline:
                    stop = "BOOTSTRAP_TIMEOUT"
                elif status.state is BookValidity.ACTIVE:
                    market, _, missing = build_shadow_market(source, stream["raw_state"], q)
                    if not missing:
                        ready = readiness.evaluate(sample_receive_clock(), market)
                        result["readiness"]["evaluations"] = ready["evaluations"]
                        if not ready["ready"]:
                            result["readiness"]["not_ready"][ready["venue"] or "Q0_INSUFFICIENT"] += 1
                            result["readiness"]["last"] = ready
                            if ready["expired"]:
                                stop = "NOT_READY_WITHIN_BOUND" if ready["q0"]["sufficient"] else "Q0_INSUFFICIENT_FOR_READINESS"
                        else:
                            # Genesis only now: the owned frontier starts at this instant, not at feature readiness.
                            result["readiness"]["ready"] = ready
                            session_start = sample_receive_clock()
                            snapshot, execution_constraints = initialize_paper_owner(owner, directory / "recovery" if orchestration is None
                                else Path(orchestration["recovery_root"]), market,
                                source, q, plan, timing, venue, session_start, q0_campaign=dict(rows=selection["rows"],
                                    anchor=selection["anchor"], selected_index=selection["selected_index"]))
                            if multi is not None:
                                # The externally retained GENESIS (and Risk config) for the evidence verifiers.
                                with closing(sqlite3.connect(read_only_journal_uri(snapshot.journal_path), uri=True)) as connection:
                                    genesis = fetch_record(connection, 1)
                                (directory / "genesis.json").write_text(json.dumps(asdict(genesis)), encoding="utf-8")
                                (directory / "risk_config.json").write_text(json.dumps(plan["risk_config"]), encoding="utf-8")
                            adapter = MarketEventAdapter(source, execution_constraints=execution_constraints,
                                start_frontier_ms=snapshot.paper_time_ms, session_start=session_start,
                                max_pending_events=plan["max_pending_events"], last_trades=tracker)
                            if multi is None:
                                evidence = TrialEvidence(directory / "trial_evidence.ndjson", max_bytes=plan["evidence_max_bytes"])
                            elif segments is None:
                                evidence = EpochTrialEvidence(directory / "trial_evidence.ndjson",
                                                              max_bytes=plan["evidence_max_bytes"], owner=owner)
                            else:
                                evidence = SegmentedEpochTrialEvidence(directory, owner=owner, policy=segments)
                            trial = (SupervisedTrial if multi is None else EpochSupervisedTrial)(owner=owner, adapter=adapter,
                                tracker=tracker, venue=venue, timing=timing,
                                qualification=q if multi is None else owner.clock_view, evidence=evidence,
                                clock=sample_receive_clock, execution_enabled=execution,
                                header=dict(plan_sha256=plan_sha256, runtime=attestation, q0=result["q0"],
                                            session_start=asdict(session_start), private_client=False, readiness=ready),
                                latency=PaperLatencyConfig(**plan["owner_inputs"]["latency_config"]),
                                diagnostics=DIAGNOSTICS_SCHEMA_V3 if plan["owner_inputs"].get("execution_diagnostics") == "V3"
                                else DIAGNOSTICS_SCHEMA)
                            if multi is not None:
                                renewer = LiveRenewer(owner, trial, source.fetch_time, RenewalLimits(**multi["renewal"]),
                                                      multi["exchange_width_limit_ms"])
                                if segments is not None:
                                    segmenter = EvidenceSegments(directory, segments, frames_file, evidence)
                                if multi.get("provisional_verification"):
                                    provisional = subprocess.Popen([sys.executable, "-E", "-s", "-B", "-m",
                                        "recovery.recovery_files.segment_verifier", "--directory", str(directory),
                                        "--journal", str(snapshot.journal_path), "--genesis", str(directory / "genesis.json"),
                                        "--risk-config", str(directory / "risk_config.json"),
                                        "--stop-file", str(directory / "PROVISIONAL_STOP")],
                                        stdout=(directory / "provisional.log").open("w"), stderr=subprocess.STDOUT,
                                        cwd=Path(__file__).resolve().parents[1])
                            # One bounded synchronous conversion, then the single native preflight, no yield between.
                            if trial.convert_backlog(tuple(buffer), bound_ms=plan["readiness"]["conversion_bound_ms"]):
                                buffer.clear()
                                _, count, written = adapter.drain(frames_file, count=count, written_bytes=written,
                                    metrics=metrics, progress=progress, **frame_caps)
                                stream["trade_events"].clear()
                                market, _, missing = build_shadow_market(source, stream["raw_state"], view())
                                if missing:
                                    stop = "FEATURES_INCOMPLETE_AT_ARMING"
                                else:
                                    trial.preflight(market, backlog_frames=0, schedule=dict(phase="ARMING"))
                                    if execution and not trial.armed:
                                        stop = trial.stop_reason or "PREFLIGHT_NOT_SATISFIED"
                                    schedule = DecisionSchedule(origin_ns=trial.arming_decision.monotonic_before_ns,
                                        cadence_ms=timing.cadence_ms, mode="ABSOLUTE", min_spacing_ms=timing.min_spacing_ms)
                                    state = "ACTIVE"
                            else:
                                stop = trial.stop_reason
            elif time.monotonic_ns() >= schedule.due_ns:
                slot = schedule.start(time.monotonic_ns())
                metrics["lateness_ms"].append(slot["lateness_ns"] / 1e6)
                _, count, written = adapter.drain(frames_file, count=count, written_bytes=written,
                    metrics=metrics, progress=progress, **frame_caps)
                stream["trade_events"].clear()
                market, _, missing = build_shadow_market(source, stream["raw_state"], view())
                slot = {k: v for k, v in slot.items()} | dict(missing_features=list(missing))
                if missing:
                    result["counts"]["FEATURES_INCOMPLETE"] += 1
                elif not execution:
                    result["counts"]["SHADOW_" + trial.observe(market, schedule=slot)] += 1
                    if result["counts"]["SHADOW_OBSERVED"] + result["counts"]["SHADOW_HEALTH_VETO"] >= timing.max_trial_cycles:
                        stop = "DISABLED_HORIZON_COMPLETE"
                    elif multi is not None and disabled_q0_window_complete(q, time.monotonic_ns(), first_epoch_ms):
                        stop = "DISABLED_Q0_WINDOW_COMPLETE"
                    elif orchestration is not None and Path(orchestration["stop_file"]).exists():
                        stop = "OPERATOR_STOP"
                else:
                    stop = None if trial.cycle(market, schedule=slot) in ("CONTINUE", "SKIPPED") else trial.stop_reason
                    if stop is None and renewer is not None:
                        # Between cycles: renewal first (a barrier follows the checkpoint), then a seal, then the budget.
                        await renewer.step(lambda: build_shadow_market(source, stream["raw_state"], view())[0])
                        stop = trial.stop_reason
                    if stop is None and segmenter is not None:
                        local = owner.clock_view.local_ms(sample_receive_clock())
                        if segmenter.due(local):
                            segmenter.seal(owner, local)
                        budget = multi.get("segment_budget_bytes")
                        if (budget is not None and not drain_requested and segmenter.budget_exceeded(local,
                                declared_end_ms=segmenter.started_ms + timing.max_trial_cycles * timing.cadence_ms,
                                budget_bytes=budget)):
                            owner.request_clock_drain()
                            evidence.append("DISK_BUDGET_DRAIN", dict(budget_bytes=budget, written=segmenter.written_bytes()))
                            drain_requested = True
                    if (stop is None and orchestration is not None and not drain_requested
                            and Path(orchestration["stop_file"]).exists()):
                        # Cooperative operator stop: the owned drain (openings close, effects settle, then halt).
                        owner.request_clock_drain()
                        result["operator_stop_drain"] = True
                        drain_requested = True
                    if stop is None and values.get("progressive_verification"):
                        # D-LR-9: in the slack before the next slot, never inside a cycle.
                        verified = owner.advance_verification()
                        metrics["verification_ms"].append(verified["elapsed_ms"])
                schedule.next_due(time.monotonic_ns())
            block = (time.monotonic_ns() - loop_start) / 1e6
            metrics["loop_block_ms"].append(block)
            if block > timing.loop_guard_ms:
                result["counts"]["LOOP_GUARD_EXCEEDED"] += 1  # diagnostic; native deadlines stay authoritative
            frames_file.flush()
            wake = schedule.due_ns if schedule is not None else time.monotonic_ns() + plan["poll_ms"] * NS_PER_MS
            await asyncio.sleep(max(0, min(wake, time.monotonic_ns() + plan["poll_ms"] * NS_PER_MS) - time.monotonic_ns()) / 1e9)
        result["stop_reason"] = stop
    except BaseException as error:
        result.update(stop_reason="FAULT", error=f"{type(error).__name__}: {error}")
        if adapter is not None and adapter.outstanding is not None:
            adapter.abandon(error)
    finally:
        closure_view = view()
        if renewer is not None:
            try:
                await renewer.close()
            except BaseException as error:
                result["renewal_close_error"] = f"{type(error).__name__}: {error}"
            result["renewals"] = renewer.results
        if trial is not None:
            try:
                result["trial"] = trial.finish(result["stop_reason"])
            except BaseException as error:
                result["finish_error"] = f"{type(error).__name__}: {error}"
        elif owner.state is RecoveryState.RUNNING:
            try:
                owner.halt()
            except BaseException as error:
                result["halt_error"] = f"{type(error).__name__}: {error}"
        result["recovery_state"] = owner.state.value
        if q is not None and source is not None:
            # After halt (the ACTIVE window is over) and before the feed closes the shared client.
            q_closure = closure_view or q  # multi-epoch: the last installed epoch
            before = sample_receive_clock()
            remaining = (q_closure.expires_monotonic_ns - before.monotonic_after_ns) // NS_PER_MS
            if remaining > timing.closure_ms:
                try:  # one independent observation, never a renewal or a retroactive correction
                    async with asyncio.timeout(timing.closure_ms / 1000):
                        server = await source.fetch_time()
                    result["closure"] = closure_check(q_closure, before, sample_receive_clock(), server)
                except BaseException as error:
                    result["closure"] = dict(status="CLOSURE_FAILED", error=f"{type(error).__name__}: {error}")
            else:
                result["closure"] = dict(status="CLOSURE_NOT_WITHIN_Q0", remaining_ms=remaining)
            result["q0_remaining_at_closure_ms"] = remaining
        try:
            await supervisor.close()
        except BaseException as error:
            result["supervisor_close_error"] = f"{type(error).__name__}: {error}"
        if source is not None and source not in supervisor.contexts:
            try:
                await source.close()
            except BaseException as error:
                result["driver_close_error"] = f"{type(error).__name__}: {error}"
        frames_file.close()
        if provisional is not None:
            (directory / "PROVISIONAL_STOP").write_text("stop", encoding="utf-8")
            try:
                result["provisional_exit"] = provisional.wait(timeout=600)
            except BaseException as error:
                provisional.kill()
                result["provisional_exit"] = f"{type(error).__name__}: {error}"
        if segmenter is not None:
            result["segments"] = dict(policy=segments, sealed=segmenter.sealed, written_bytes=segmenter.written_bytes(),
                                      drain_requested=drain_requested)
        if trade_store is not None:
            if not trade_store.closed:  # the driver was never built or never closed: close without claiming a count
                try:
                    trade_store.close()
                except BaseException as error:
                    result["trade_id_store_close_error"] = f"{type(error).__name__}: {error}"
            metrics_of = source.metrics if source is not None else {}
            result["trade_id_store"] = dict(file="trade_ids.sqlite", ids_stored=metrics_of.get("trade_ids_stored", 0),
                rows=metrics_of.get("trade_id_store_rows"), file_bytes=metrics_of.get("trade_id_store_file_bytes"),
                driver_failure=getattr(source, "failure", None))
        snapshot = owner.session_snapshot
        if snapshot is not None and multi is not None and genesis is not None:
            # Multi-epoch: the bounded streaming verifier over the single file or the sealed segments.
            from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
            evidence_paths = ([directory / "trial_evidence.ndjson"] if segments is None
                              else sorted(directory.glob("evidence-*.ndjson")))
            frames_paths = [directory / "frames.ndjson"] if segments is None else sorted(directory.glob("frames-*.ndjson"))
            result["evidence_final_sha256"] = trial.evidence.previous if trial is not None else None
            result["evidence_verification"] = verify_epoch_trial_evidence_streaming(evidence_paths, snapshot.journal_path,
                verified_config=risk_config(plan["risk_config"]), verified_genesis=genesis,
                expected_final_sha256=result["evidence_final_sha256"], frames_paths=frames_paths)
        elif snapshot is not None and (directory / "trial_evidence.ndjson").exists():
            result["evidence_final_sha256"] = trial.evidence.previous if trial is not None else None
            result["evidence_verification"] = verify_trial_evidence(directory / "trial_evidence.ndjson", snapshot.journal_path,
                                                                    expected_final_sha256=result["evidence_final_sha256"])
        result["counts"] = dict(result["counts"])
        if isinstance(result.get("readiness"), dict):
            result["readiness"]["not_ready"] = dict(result["readiness"]["not_ready"])
        result["metrics"] = {k: percentiles(v) for k, v in metrics.items()}
        result["adapter"] = adapter.counts if adapter is not None else None
        (directory / "summary.json").write_text(json.dumps(result, indent=1, allow_nan=False, default=json_scalar))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--execution", choices=("disabled", "paper-simulated"), default="disabled")
    parser.add_argument("--consent")
    args = parser.parse_args()
    if not args.live:
        parser.error("public acquisition requires explicit --live")
    if (args.execution == "paper-simulated") != (args.consent is not None):
        parser.error("simulated execution requires --consent, and --consent requires --execution paper-simulated")
    consent = json.loads(Path(args.consent).read_text(encoding="utf-8")) if args.consent else None
    result = asyncio.run(run_supervised_paper(args.output, json.loads(Path(args.plan).read_text()), consent=consent))
    print(json.dumps({k: result.get(k) for k in ("execution", "stop_reason", "error", "recovery_state")}, indent=1,
                     default=json_scalar))
    return 0 if result.get("stop_reason") in ("DRAINED", "DISABLED_HORIZON_COMPLETE", "DISABLED_Q0_WINDOW_COMPLETE",
                                              "OPERATOR_STOP") else 1


if __name__ == "__main__":
    raise SystemExit(main())
