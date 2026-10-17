"""Supervised Paper trial engine: composition of native owners only, execution-disabled by default.

One serial feed-thread caller drives it, with no yield between snapshot copy and
the owned call. The engine never creates a book, reducer, deduplicator, Clock
authority, execution path or Risk rule: RecoveryCoordinator owns the session,
CycleClock the timing, Risk the vetoes, OMS/PaperExchange the simulated orders.
Simulated execution requires a separate, explicit consent bound to the exact
plan and runtime; no consent can reach a real order: PaperExchange is the only
venue in the owned session and a credentialed exchange client is refused.
TrialEvidence rows are diagnostic; the DurableJournal stays authoritative.
Execution diagnostics copy what PaperExchange itself reported (unmodeled fill
opportunities, end-of-cycle queue knowledge); they never fill, mutate or retry.
"""
from contextlib import closing
from dataclasses import asdict, dataclass, fields
from decimal import Decimal
import hashlib
import json
import sqlite3
from time import perf_counter_ns

from integration.integration_files.timing_envelope import opening_plan, timing_envelope
from integration.integration_files.venue_preflight import check_candidate
from oms.oms_files.action_planner import CommandType
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from recovery.recovery_files.durable_journal import decoded_records, read_only_journal_uri
from recovery.recovery_files.execution_evidence import (
    DIAGNOSTICS_SCHEMA, DIAGNOSTICS_SCHEMA_V3, DIAGNOSTICS_SCHEMAS, OrdersDigestCache, inputs_digest, orders_chain_start,
    orders_chain_step, orders_delta)
from recovery.recovery_files.fresh_session import TimedCycleResult
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.trial_contract import LastTradeTracker, VenueContract
from common.instrument import ETH_USDT
from risk.risk_files.risk_models import ControlInputs

NS_PER_MS = 1_000_000
CONSENT_STATEMENT = ("I explicitly authorize exactly one supervised STARK trial with SIMULATED Paper execution "
                     "on public MEXC ETH/USDT market data. No real order, no private endpoint, no credentials.")
CONSENT_KEYS = {"statement", "execution", "plan_sha256", "runtime_manifest_sha256", "not_after_wall_ms", "operator"}
MAX_UNMODELED_PER_CYCLE = 64  # beyond this, count and volume only: the row stays bounded
MAX_ORDERS_PER_CYCLE = 16
LEVEL_AGE_NOT_EXPOSED = "NOT_EXPOSED_BY_PAPER_EXCHANGE"  # needs an additive Paper interface (D1.4B-10 report)
ACTIVE_ORDER_STATUSES = ("PENDING_ARRIVAL", "RESTING", "CANCEL_PENDING")
CREDENTIAL_ATTRIBUTES = ("apiKey", "secret", "password", "uid", "privateKey", "walletAddress", "token", "login", "twofa")


class TrialContractError(ValueError):
    """The trial cannot start or continue under its declared contract."""


@dataclass(frozen=True)
class TrialTiming:
    """Declared trial timing; every value is an explicit, evidence-derived candidate."""
    cadence_ms: int
    max_step_ms: int
    min_spacing_ms: int
    publication_delay_ms: int
    routing_budget_ms: int
    feedback_budget_ms: int
    expiry_margin_ms: int
    opening_cycles: int
    opening_deadline_ms: int
    max_trial_cycles: int
    pending_new_timeout_ms: int
    cancel_pending_timeout_ms: int
    loop_guard_ms: int
    shutdown_ms: int
    closure_ms: int
    q0_safety_margin_ms: int
    preflight_attempts: int

    def __post_init__(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise TrialContractError("explicit nonnegative integer required: " + field.name)
        if not (0 < self.routing_budget_ms <= self.feedback_budget_ms < self.cadence_ms):
            raise TrialContractError("budgets must satisfy 0 < Broute <= Bfeedback < cadence")
        if self.max_step_ms < self.cadence_ms:
            raise TrialContractError("max_step below cadence cannot recover frontier lag")
        if not 0 < self.min_spacing_ms <= self.cadence_ms or not 0 < self.opening_cycles < self.max_trial_cycles:
            raise TrialContractError("spacing and opening/drain bounds must be explicit and finite")
        if self.preflight_attempts < 1:
            raise TrialContractError("at least one preflight attempt required")

    def required_q0_ms(self, completed_cycles=0):
        """Remaining Q0 validity needed to finish window, drain, shutdown and closure with margin."""
        return ((self.max_trial_cycles - completed_cycles) * self.cadence_ms + self.feedback_budget_ms
                + self.expiry_margin_ms + self.shutdown_ms + self.closure_ms + self.q0_safety_margin_ms)


def canonical_sha256(value):
    return hashlib.sha256(json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify_consent(consent, *, plan_sha256, runtime_manifest_sha256, now_wall_ms):
    """A separate explicit authorization for SIMULATED execution only; any mismatch refuses."""
    if type(consent) is not dict or set(consent) != CONSENT_KEYS:
        raise TrialContractError("CONSENT_FORMAT_INVALID")
    if consent["statement"] != CONSENT_STATEMENT or consent["execution"] != "PAPER_SIMULATED_ONLY":
        raise TrialContractError("CONSENT_STATEMENT_DIFFERS")
    if consent["plan_sha256"] != plan_sha256:
        raise TrialContractError("CONSENT_PLAN_DIFFERS")
    if consent["runtime_manifest_sha256"] != runtime_manifest_sha256:
        raise TrialContractError("CONSENT_RUNTIME_DIFFERS")
    if type(consent["not_after_wall_ms"]) is not int or now_wall_ms > consent["not_after_wall_ms"]:
        raise TrialContractError("CONSENT_EXPIRED")
    if type(consent["operator"]) is not str or not consent["operator"].strip():
        raise TrialContractError("CONSENT_OPERATOR_MISSING")
    return dict(consent_sha256=canonical_sha256(consent), operator=consent["operator"], execution="PAPER_SIMULATED_ONLY",
                not_after_wall_ms=consent["not_after_wall_ms"])


def require_public_only(source):
    """Refuse any credentialed client: the trial path has no private trading capability."""
    present = [name for name in CREDENTIAL_ATTRIBUTES if getattr(source, name, None)]
    if present:
        raise TrialContractError("PRIVATE_CREDENTIALS_PRESENT: " + ",".join(present))
    return True


def q0_margin(qualification, observation, timing, completed_cycles=0):
    remaining = (qualification.expires_monotonic_ns - observation.monotonic_after_ns) // NS_PER_MS
    required = timing.required_q0_ms(completed_cycles)
    return dict(remaining_ms=remaining, required_ms=required, sufficient=remaining >= required)


def _clock(value):
    return dict(wall_ns=value.wall_ns, monotonic_before_ns=value.monotonic_before_ns,
                monotonic_after_ns=value.monotonic_after_ns)


@dataclass(frozen=True)
class ReadinessPolicy:
    """Market Readiness before any session: stricter-or-equal lastTrade age, bounded wait and conversion."""
    max_last_trade_age_ms: int
    max_wait_ms: int
    conversion_bound_ms: int

    def __post_init__(self):
        for field in fields(self):
            if type(getattr(self, field.name)) is not int or getattr(self, field.name) < 1:
                raise TrialContractError("explicit positive readiness bound required: " + field.name)


class MarketReadiness:
    """Session-free readiness on original frames. Diagnostic only: no session, journal, frontier or order.

    Its tracker is fed by the same accepted trades, with their original availability,
    as the session's adapter will be; the session's own venue gate stays the authority
    at every D. Readiness never substitutes for the native preflight.
    """

    def __init__(self, *, policy, timing, qualification, market_json, venue_max_age_ms, required_q0_ms=None,
                 instrument=ETH_USDT):
        """required_q0_ms (multi-epoch only): Q0 must cover the first renewal procedure and the stop reserve,
        not the whole trial; later epochs come from renewals. None: the whole trial, as before."""
        if type(policy) is not ReadinessPolicy or type(timing) is not TrialTiming:
            raise TrialContractError("explicit ReadinessPolicy and TrialTiming required")
        if required_q0_ms is not None and (type(required_q0_ms) is not int or required_q0_ms < 1):
            raise TrialContractError("explicit positive Q0 requirement required")
        self.required_q0_ms = required_q0_ms
        if policy.max_last_trade_age_ms > venue_max_age_ms:
            raise TrialContractError("readiness lastTrade age cannot be looser than the venue gate")
        self.policy, self.timing, self.q = policy, timing, qualification
        self.tracker = LastTradeTracker()
        self.venue = VenueContract(market_json, policy.max_last_trade_age_ms, self.tracker, instrument)
        self.first_ns, self.evaluations = None, 0

    def observe_frames(self, frames):
        for frame in frames:
            for index in frame.accepted_trade_indices:
                trade = frame.envelope.trades[index]
                self.tracker.observe(trade_id=trade.trade_id, price=trade.price.value,
                                     exchange_timestamp_ms=trade.exchange_timestamp_ms, available=frame.available_at)

    def evaluate(self, observation, market):
        """Ready only with a fresh-enough reference, the book inside the venue band and a sufficient Q0."""
        reference = self.tracker.reference(observation)
        upper = self.q.exchange_interval(observation.monotonic_after_ns)[1]
        venue = self.venue.opening_precondition(reference, exchange_upper_ms=upper,
                                                best_bid=market.best_bid, best_ask=market.best_ask)
        q0 = q0_margin(self.q, observation, self.timing)
        if self.required_q0_ms is not None:
            q0 = dict(q0, required_ms=self.required_q0_ms, sufficient=q0["remaining_ms"] >= self.required_q0_ms)
        if self.first_ns is None:
            self.first_ns = observation.monotonic_before_ns
        self.evaluations += 1
        waited = (observation.monotonic_before_ns - self.first_ns) // NS_PER_MS
        expired = waited >= self.policy.max_wait_ms or not q0["sufficient"]
        ready = venue is None and not expired
        return dict(ready=ready, expired=expired,
                    venue=venue, q0=q0, waited_ms=waited, evaluations=self.evaluations, decision=_clock(observation),
                    last_trade=None if reference is None else dict(exchange_timestamp_ms=reference.exchange_timestamp_ms,
                        trade_ids=list(reference.trade_ids), age_upper_ms=upper - reference.exchange_timestamp_ms))


class SupervisedTrial:
    def __init__(self, *, owner, adapter, tracker, venue, timing, qualification, evidence, clock,
                 execution_enabled, header, latency=None, diagnostics=DIAGNOSTICS_SCHEMA, full_order_digest=False):
        if type(timing) is not TrialTiming:
            raise TrialContractError("explicit TrialTiming required")
        if execution_enabled is not False and not (type(execution_enabled) is dict and execution_enabled.get("consent_sha256")):
            raise TrialContractError("simulated execution requires verified consent evidence")
        if execution_enabled is not False and type(latency) is not PaperLatencyConfig:
            # V2 diagnostics record the base latency; refuse before any header or evidence row.
            raise TrialContractError("simulated execution requires an explicit PaperLatencyConfig")
        self.owner, self.adapter, self.tracker, self.venue, self.latency = owner, adapter, tracker, venue, latency
        self.timing, self.q, self.evidence, self.clock = timing, qualification, evidence, clock
        self.execution = execution_enabled
        self.armed, self.stop_reason, self.preflights, self.cycles, self.skips = False, None, 0, 0, {}
        self.arming_decision = None
        if diagnostics not in DIAGNOSTICS_SCHEMAS or type(full_order_digest) is not bool or (
                full_order_digest and diagnostics != DIAGNOSTICS_SCHEMA_V3):
            raise TrialContractError("execution diagnostics must be V2, or V3 with an optional full order digest")
        if getattr(owner, "checkpoint_version", None) == 4 and (diagnostics != DIAGNOSTICS_SCHEMA_V3 or full_order_digest):
            # V2 (and the optional full digest) hash the complete Paper history, which v4 no longer keeps in RAM.
            raise TrialContractError("checkpoint v4 requires execution diagnostics V3 without the full order digest")
        self.unmodeled_seen, self.order_status, self.diagnostics_fault = 0, {}, None
        self.capture_first_sequence = None
        snapshot = owner.session_snapshot
        self.journal_path = snapshot.journal_path
        self.diagnostics, self.full_order_digest = diagnostics, full_order_digest
        extra = {}
        if diagnostics == DIAGNOSTICS_SCHEMA_V3:
            # Change tracking starts before the first order; the chain is bound to the session.
            owner.enable_paper_evidence()
            self.orders_chain, self.orders_chain_index = orders_chain_start(snapshot.session_id), 0
            self.active_orders = set()
            extra = dict(paper_orders_full_digest=full_order_digest)
        evidence.append("TRIAL_HEADER", dict(header, execution=execution_enabled or "DISABLED",
                                              execution_diagnostics=diagnostics, **extra,
                                              timing=asdict(timing), journal_path=self.journal_path,
                                              session_id=snapshot.session_id))

    # -- bounded backlog conversion right after genesis ------------------------------------------
    def convert_backlog(self, frames, *, bound_ms, timer=perf_counter_ns):
        """Convert every frame received before genesis in one native call; refuse arming if too slow.

        The owned frontier was fixed at genesis: conversion time becomes frontier lag,
        so it is measured and bounded instead of spread across loop iterations.
        """
        started = timer()
        self.adapter.admit_frames(tuple(frames))
        elapsed = (timer() - started) / 1e6
        within = elapsed <= bound_ms
        self.evidence.append("CONVERSION", dict(frames=len(frames), elapsed_ms=elapsed, bound_ms=bound_ms, within=within,
                                                pending_events=len(self.adapter.pending)))
        if not within:
            self.stop_reason = "CONVERSION_BOUND_EXCEEDED"
        return within

    # -- preflight and execution-disabled observation ------------------------------------------
    def preflight(self, market, *, backlog_frames, schedule):
        """All prerequisites before the first PLACE; records the outcome, never forces it."""
        now = self.clock()
        checks = dict(backlog_frames=backlog_frames, adapter_failure=self.adapter.failure,
                      q0=self._qualification_margin(now))
        observation = self.owner.observe_timed_shadow(market_state=market, risk_control=ControlInputs(False))
        checks["health"] = dict(status=observation.status, causes=None if observation.health is None else
            [s.cause for s in (observation.health.stream_health, observation.health.reconciliation,
                               observation.health.exchange_clock_skew)])
        reference = self.tracker.reference(observation.decision)
        upper = self.q.exchange_interval(observation.decision.monotonic_after_ns)[1]
        checks["venue"] = self.venue.opening_precondition(reference, exchange_upper_ms=upper,
                                                         best_bid=market.best_bid, best_ask=market.best_ask)
        checks["last_trade_age_upper_ms"] = None if reference is None else upper - reference.exchange_timestamp_ms
        checks["timing"] = self.timing_forecast(observation.decision)
        self.arming_decision = observation.decision
        ok = (backlog_frames == 0 and self.adapter.failure is None and checks["q0"]["sufficient"]
              and observation.status == "OBSERVED" and checks["venue"] is None and checks["timing"]["sufficient"])
        self.preflights += 1
        self.evidence.append("PREFLIGHT", dict(attempt=self.preflights, schedule=schedule, decision=_clock(observation.decision),
            checks=checks, passed=ok, execution=bool(self.execution), market_top=self._top(market)))
        if ok and self.execution:
            self.armed = True
        elif not ok and self.execution and self.preflights >= self.timing.preflight_attempts:
            self.stop_reason = "PREFLIGHT_NOT_SATISFIED"
        return ok

    def _qualification_margin(self, observation):
        return q0_margin(self.q, observation, self.timing)

    def timing_forecast(self, decision, *, first_decision_delay_ms=None):
        """Native forecast from THIS Q0 and the OWNED Paper frontier: window, drain and Risk deadlines must fit.

        The session fixed its frontier at genesis; any time since then is frontier lag
        that raises compensation. A forecast is never evidence of a live outcome; it
        only refuses a plan the actual geometry cannot complete.
        """
        if self.latency is None:
            return dict(sufficient=False, reason="FORECAST_LATENCY_NOT_DECLARED")
        t = self.timing
        try:
            from integration.integration_files.timing_envelope import session_timing_envelope
            forecast = timing_envelope if t.max_trial_cycles <= 100 else session_timing_envelope
            env = forecast(self.q, start=decision, publication_delay_ms=t.publication_delay_ms,
                routing_budget_ms=t.routing_budget_ms, feedback_budget_ms=t.feedback_budget_ms, max_step_ms=t.max_step_ms,
                cadence_ms=t.cadence_ms, cycles=t.max_trial_cycles, latency=self.latency,
                margin_ms=t.cadence_ms + t.feedback_budget_ms,
                initial_frontier_ms=self.owner.session_snapshot.paper_time_ms, first_decision_delay_ms=first_decision_delay_ms)
        except ValueError as error:
            return dict(sufficient=False, reason="FORECAST_INVALID: " + str(error))
        last = env["rows"][t.opening_cycles - 1]["round_trip_confirmation"]
        owned = self.owner.session_snapshot.paper_time_ms
        result = dict(owned_frontier_ms=owned,
                      owned_frontier_lag_ms=self.q.exchange_interval(decision.monotonic_before_ns)[0] - t.publication_delay_ms - owned,
                      first_decision_delay_ms=t.cadence_ms if first_decision_delay_ms is None else first_decision_delay_ms,
                      last_opening_round_trip_cycle=None if last is None else last["observed_cycle"],
                      pending_new_candidate_ms=env["pending_new_deadline_candidate_ms"],
                      cancel_pending_candidate_ms=env["cancel_pending_deadline_candidate_ms"],
                      compensation_ms=sorted({row["compensation_ms"] for row in env["rows"]}),
                      max_opening_cycles=opening_plan(env)["max_opening_cycles"])
        result["sufficient"] = bool(last is not None and env["pending_new_deadline_candidate_ms"] is not None
            and env["pending_new_deadline_candidate_ms"] <= t.pending_new_timeout_ms
            and env["cancel_pending_deadline_candidate_ms"] <= t.cancel_pending_timeout_ms)
        return result

    # -- one owned execution cycle ---------------------------------------------------------------
    def cycle(self, market, *, schedule):
        if not self.armed or self.stop_reason:
            raise TrialContractError("cycle requires an armed, running trial")
        before = self.owner.session_progress  # G2: no owner serialization per cycle
        cycle_id = f"{before.session_id}:cycle:{before.completed_cycles}"
        if before.completed_cycles == 0:
            # Arming barrier before any START: the owned frontier may have fallen behind
            # (stall, slow loop). Refuse cleanly rather than enter a run whose Risk
            # deadlines no longer fit the declared margin. Nothing is journaled or routed.
            now = self.clock()
            barrier = self.timing_forecast(now, first_decision_delay_ms=0)
            self.evidence.append("ARMING_BARRIER", dict(schedule=schedule, observed=_clock(now), forecast=barrier,
                                                        passed=barrier["sufficient"]))
            if not barrier["sufficient"]:
                self.stop_reason = "ARMING_BARRIER_FRONTIER_LAG"
                return self.stop_reason
        events = self.adapter.offer()
        started = perf_counter_ns()
        try:
            result = self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False),
                                                market_events=events)
        except BaseException as error:
            self.adapter.abandon(error)
            decision = getattr(error, "risk_decision", None)
            self.stop_reason = "CYCLE_FAILED"
            self.evidence.append("CYCLE_FAILED", dict(cycle_id=cycle_id, schedule=schedule,
                error=f"{type(error).__name__}: {error}", offered_events=len(events),
                risk=None if decision is None else dict(action=decision.action.name, reasons=list(decision.reason_codes)),
                recovery_state=self.owner.state.value))
            return self.stop_reason
        returned = self.clock()
        owner_ns = perf_counter_ns() - started
        self.adapter.settle(result)
        if type(result) is not TimedCycleResult:
            self.skips[result.reason] = self.skips.get(result.reason, 0) + 1
            self.evidence.append("SKIP", dict(schedule=schedule, reason=result.reason, returned=_clock(returned),
                                              returned_events=len(result.deferred_events)))
            if result.reason == "QUALIFICATION_EXPIRING":
                self.stop_reason = "QUALIFICATION_EXPIRING"
            elif sum(self.skips.values()) >= self.timing.max_trial_cycles:
                self.stop_reason = "SKIP_LIMIT"  # bounded: a persistent veto cannot hold the trial open
            return self.stop_reason or "SKIPPED"
        self.cycles += 1
        diagnostics = self._execution_diagnostics(events, result)
        self.evidence.append("CYCLE", self._cycle_row(cycle_id, result, market, schedule, returned, owner_ns, len(events))
                             | dict(execution_diagnostics=diagnostics))
        if self.owner.state is not RecoveryState.RUNNING:
            self.stop_reason = "HARD_STOP"
        elif self.owner.drain_status()["complete"]:
            self.stop_reason = "DRAINED"
        elif self.owner.session_progress.completed_cycles >= self.timing.max_trial_cycles:
            self.stop_reason = "TRIAL_CYCLE_LIMIT"
        return self.stop_reason or "CONTINUE"

    def _execution_diagnostics(self, offered, result):
        """What PaperExchange reported during this cycle; a fault latches and is never filled in later.

        A recording error must not become qualified evidence: the row says
        DIAGNOSTIC_FAULT, every later row says so too, and verification refuses
        the evidence. The owned session, journal and orders are never touched.
        """
        schema = getattr(self, "diagnostics", DIAGNOSTICS_SCHEMA)
        if self.diagnostics_fault is not None:
            return dict(schema=schema, status="DIAGNOSTIC_FAULT_LATCHED", fault=self.diagnostics_fault)
        try:
            return self._collect_diagnostics(offered, result)
        except BaseException as error:
            self.diagnostics_fault = f"{type(error).__name__}: {error}"
            return dict(schema=schema, status="DIAGNOSTIC_FAULT", fault=self.diagnostics_fault)

    def _orders_digest(self, orders):
        """orders_digest(orders), byte-identical, re-encoding only changed orders (D-LR-1a)."""
        cache = self.__dict__.get("_orders_digest_cache")
        if cache is None:
            cache = self.__dict__["_orders_digest_cache"] = OrdersDigestCache()
        return cache.digest(orders)

    def _admission(self, offered, result):
        deferred = {id(item) for item in result.deferred_events}
        # Identity, not equality: the very trade object PaperExchange processed in this cycle.
        admitted = {id(item.event): item for item in offered if id(item) not in deferred}
        if self.capture_first_sequence is None and offered:
            self.capture_first_sequence = min(item.provenance.receipt_sequence for item in offered)
        return admitted

    def _opportunity(self, index, opportunity, order, admitted):
        trade = opportunity.trade
        timed = admitted.get(id(trade))
        return dict(index=index, client_order_id=opportunity.client_order_id, reason=opportunity.reason,
            queue_at_trade="UNKNOWN", certified_fill=False, available_quantity=repr(opportunity.available_quantity),
            order=self._order_view(order),
            trade=dict(trade_id=trade.trade_id, taker_side=trade.taker_side, price=repr(trade.price),
                       quantity=repr(trade.quantity), exchange_timestamp_ms=trade.exchange_timestamp_ms),
            received=None if timed is None else _clock(timed.received),
            available=None if timed is None else _clock(timed.available),
            provenance=None if timed is None or timed.provenance is None else asdict(timed.provenance),
            provenance_status="ADMITTED_THIS_CYCLE" if timed is not None else "NOT_FOUND_IN_THIS_CYCLE_ADMISSION",
            level_age_at_arrival_ms=None, level_age_status=LEVEL_AGE_NOT_EXPOSED)

    def _collect_diagnostics_v3(self, offered, result):
        """Same observations as V2 from what changed this cycle; Paper state as a delta chain.

        The order views equal V2's (active, or status changed since the previous row)
        because every Paper order write is tracked. paper_orders_chain_sha256 commits
        the exact value delta; it is not, and never stands in for, paper_orders_sha256.
        """
        changes, total, new, order_of = self.owner.paper_evidence(self.unmodeled_seen)
        if type(total) is not int or total < self.unmodeled_seen or len(new) != total - self.unmodeled_seen:
            raise TrialContractError("UNMODELED_OPPORTUNITIES_NOT_APPEND_ONLY")
        admitted = self._admission(offered, result)
        first = self.unmodeled_seen
        recorded = []
        for index, opportunity in enumerate(new[:MAX_UNMODELED_PER_CYCLE], start=first):
            order = order_of(opportunity.client_order_id)
            if order is None:
                raise TrialContractError("UNMODELED_ORDER_NOT_RETAINED")
            recorded.append(self._opportunity(index, opportunity, order, admitted))
        rest = new[MAX_UNMODELED_PER_CYCLE:]
        texts, status_changed = orders_delta(changes)
        active = set(self.active_orders)
        for client_id, (_, current) in changes.items():
            (active.add if current.status.value in ACTIVE_ORDER_STATUSES else active.discard)(client_id)
        changed = []
        for client_id in sorted(active | status_changed):
            order = changes[client_id][1] if client_id in changes else order_of(client_id)
            if order is None:
                raise TrialContractError("ACTIVE_ORDER_NOT_RETAINED")
            changed.append(order)
        index = self.orders_chain_index + 1
        chain = orders_chain_step(self.orders_chain, index, texts)
        diagnostics = dict(schema=DIAGNOSTICS_SCHEMA_V3, status="RECORDED",
            inputs_sha256=inputs_digest(tuple(admitted.values())), paper_orders_chain_sha256=chain,
            paper_orders_delta_count=len(texts), amount_step=repr(self.adapter.constraints.amount_step),
            capture_first_sequence=self.capture_first_sequence, base_latency=asdict(self.latency),
            unmodeled=dict(first_index=first, total=total, recorded=recorded, truncated=len(rest),
                           truncated_available_quantity=str(sum((Decimal(repr(o.available_quantity)) for o in rest), Decimal(0)))),
            orders=[self._order_view(order) for order in changed[:MAX_ORDERS_PER_CYCLE]],
            orders_truncated=max(0, len(changed) - MAX_ORDERS_PER_CYCLE))
        if self.full_order_digest:
            # Qualification only: the original full digest beside the chain, never in place of it.
            diagnostics["paper_orders_sha256"] = self._orders_digest(self.owner.paper_observation()[0])
        self.unmodeled_seen, self.active_orders = total, active
        self.orders_chain, self.orders_chain_index = chain, index
        return diagnostics

    def _collect_diagnostics(self, offered, result):
        if getattr(self, "diagnostics", DIAGNOSTICS_SCHEMA) == DIAGNOSTICS_SCHEMA_V3:
            return self._collect_diagnostics_v3(offered, result)
        return self._collect_diagnostics_v2(offered, result)

    def _collect_diagnostics_v2(self, offered, result):
        paper_orders, opportunities = self.owner.paper_observation()  # same tuples as session_snapshot
        if type(opportunities) is not tuple or len(opportunities) < self.unmodeled_seen:
            raise TrialContractError("UNMODELED_OPPORTUNITIES_NOT_APPEND_ONLY")
        deferred = {id(item) for item in result.deferred_events}
        # Identity, not equality: the very trade object PaperExchange processed in this cycle.
        admitted = {id(item.event): item for item in offered if id(item) not in deferred}
        if self.capture_first_sequence is None and offered:
            self.capture_first_sequence = min(item.provenance.receipt_sequence for item in offered)
        orders = {order.client_order_id: order for order in paper_orders}
        first, new = self.unmodeled_seen, opportunities[self.unmodeled_seen:]
        recorded = []
        for index, opportunity in enumerate(new[:MAX_UNMODELED_PER_CYCLE], start=first):
            trade, order = opportunity.trade, orders[opportunity.client_order_id]
            timed = admitted.get(id(trade))
            recorded.append(dict(index=index, client_order_id=opportunity.client_order_id, reason=opportunity.reason,
                queue_at_trade="UNKNOWN", certified_fill=False, available_quantity=repr(opportunity.available_quantity),
                order=self._order_view(order),
                trade=dict(trade_id=trade.trade_id, taker_side=trade.taker_side, price=repr(trade.price),
                           quantity=repr(trade.quantity), exchange_timestamp_ms=trade.exchange_timestamp_ms),
                received=None if timed is None else _clock(timed.received),
                available=None if timed is None else _clock(timed.available),
                provenance=None if timed is None or timed.provenance is None else asdict(timed.provenance),
                provenance_status="ADMITTED_THIS_CYCLE" if timed is not None else "NOT_FOUND_IN_THIS_CYCLE_ADMISSION",
                level_age_at_arrival_ms=None, level_age_status=LEVEL_AGE_NOT_EXPOSED))
        rest = new[MAX_UNMODELED_PER_CYCLE:]
        changed = [order for order in paper_orders if order.status.value in ACTIVE_ORDER_STATUSES
                   or self.order_status.get(order.client_order_id) != order.status.value]
        views = [self._order_view(order) for order in changed[:MAX_ORDERS_PER_CYCLE]]
        diagnostics = dict(schema=DIAGNOSTICS_SCHEMA, status="RECORDED",
            inputs_sha256=inputs_digest(tuple(admitted.values())), paper_orders_sha256=self._orders_digest(paper_orders),
            amount_step=repr(self.adapter.constraints.amount_step),
            capture_first_sequence=self.capture_first_sequence, base_latency=asdict(self.latency),
            unmodeled=dict(first_index=first, total=len(opportunities), recorded=recorded, truncated=len(rest),
                           truncated_available_quantity=str(sum((Decimal(repr(o.available_quantity)) for o in rest), Decimal(0)))),
            orders=views, orders_truncated=max(0, len(changed) - MAX_ORDERS_PER_CYCLE))
        self.unmodeled_seen = len(opportunities)
        self.order_status = {order.client_order_id: order.status.value for order in paper_orders}
        return diagnostics

    @staticmethod
    def _order_view(order):
        """End-of-cycle PaperExchange order observation; queue KNOWN/UNKNOWN is the model's own flag."""
        resting = order.status.value in ("RESTING", "CANCEL_PENDING")
        return dict(client_order_id=order.client_order_id, side=order.side, price=repr(order.price),
                    quantity=repr(order.quantity), filled_quantity=repr(order.filled_quantity), status=order.status.value,
                    submitted_at_ms=order.submitted_at_ms, arrival_at_ms=order.arrival_at_ms,
                    cancel_effective_at_ms=order.cancel_effective_at_ms,
                    queue=None if order.arrival_at_ms is None else "KNOWN" if order.queue_initialized else "UNKNOWN",
                    queue_ahead_quantity=repr(order.queue_ahead_quantity) if resting and order.queue_initialized else None)

    def _records(self, cycle_id):
        names = {cycle_id + suffix: suffix for suffix in (":start", ":intent", ":feedback", ":checkpoint")}
        with closing(sqlite3.connect(read_only_journal_uri(self.journal_path), uri=True)) as connection:
            rows = connection.execute("SELECT sequence, session_id, record_id, event_type, correlation_id, payload_json, "
                                      "schema_version FROM journal_records WHERE record_id IN (?,?,?,?)", tuple(names)).fetchall()
            rows = [(record.record_id, record.payload_json) for record in decoded_records(connection, rows)]
        return {names[record]: (json.loads(payload), hashlib.sha256(payload.encode()).hexdigest()) for record, payload in rows}

    def _cycle_row(self, cycle_id, result, market, schedule, returned, owner_ns, offered):
        records = self._records(cycle_id)
        start, feedback = records[":start"][0], records[":feedback"][0]
        decision = start["decision_clock"]
        d_ns = decision["monotonic_before_ns"]
        step = result.step
        gate = step.decision_result.risk_result
        risk = gate.risk_decision
        quotes = dict(original=None if gate.original_desired_orders is None else len(gate.original_desired_orders.orders),
                      effective=len(gate.effective_desired_orders.orders))
        prepared = step.decision_result.oms_result.prepared_commands
        intents = [[p.command.command_type.value, p.order.client_order_id, str(p.order.side), repr(p.order.price),
                    repr(p.order.original_quantity)] for p in prepared]
        venue = []
        prices = (result.opening or {}).get("last_trade") and result.opening["last_trade"]["prices"]
        for p in prepared:
            if p.command.command_type is CommandType.PLACE and self.venue is not None:
                desired = p.command.desired_order
                for last in prices or ():
                    venue.append(dict(client_order_id=p.order.client_order_id, last_price=last, recomputed=True,
                        **check_candidate(desired.symbol, desired.side, desired.price, desired.quantity,
                                          self.venue.market, last_price=last, instrument=self.venue.instrument)))
        from market_data.market_files.mexc_feed_evidence import ReceiveClock
        original = ReceiveClock(decision["wall_ns"], decision["monotonic_before_ns"], decision["monotonic_after_ns"])
        reference = self.tracker.reference(original)
        responses = [dict(type=r.response_type.value, client_order_id=r.client_order_id,
                          exchange_order_id=r.exchange_order_id, exchange_timestamp_ms=r.exchange_timestamp_ms,
                          processed_at_ms=r.processed_at_ms, fill_id=r.fill_id, fill_quantity=r.fill_quantity,
                          fill_price=r.fill_price, provenance="PAPER_EXCHANGE_SIMULATED")
                     for r in step.feedback_result.advance_result.execution_responses]
        accounting = step.feedback_result.accounting_state
        clocks = feedback["clock"]
        return dict(cycle_id=cycle_id, schedule=schedule, q0_ref=self.q.qualification_ref,
            decision=decision, decision_local_ms=self.q.local_ms(original),
            cutoff_ms=self.q.exchange_interval(d_ns)[0] - self.timing.publication_delay_ms,
            previous_frontier_ms=start["previous_frontier_ms"], target_frontier_ms=start["target_exchange_ms"],
            compensation_ms=start["compensation_ms"], opening=result.opening,
            last_trade_at_decision=None if reference is None else dict(prices=[str(v) for v in reference.prices],
                exchange_timestamp_ms=reference.exchange_timestamp_ms, trade_ids=list(reference.trade_ids)),
            venue=venue, risk=dict(action=risk.action.name, reasons=list(risk.reason_codes)), quotes=quotes, intents=intents,
            responses=responses, admitted_events=offered - len(result.deferred_events),
            deferred_events=len(result.deferred_events),
            accounting={k: str(v) for k, v in asdict(accounting).items()},
            checkpoint=dict(record_id=cycle_id + ":checkpoint", sha256=records[":checkpoint"][1]),
            journal_sha256={k: v[1] for k, v in records.items()},
            durations_ms=dict(owner_call=owner_ns / 1e6,
                D_to_route_end=(clocks["route_end"]["monotonic_after_ns"] - d_ns) / 1e6,
                D_to_feedback=(clocks["feedback"]["monotonic_after_ns"] - d_ns) / 1e6,
                D_to_return=(returned.monotonic_after_ns - d_ns) / 1e6),
            deadlines=dict(routing_budget_ms=start["routing_budget_ms"],
                feedback_deadline_monotonic_ns=start["feedback_deadline_monotonic_ns"],
                pending_new_timeout_ms=self.timing.pending_new_timeout_ms,
                cancel_pending_timeout_ms=self.timing.cancel_pending_timeout_ms),
            drain=self.owner.drain_status() if self.owner.state is RecoveryState.RUNNING
                  else dict(state=self.owner.state.value, complete=False),
            market_top=self._top(market),
            adapter_pending=len(self.adapter.pending))

    @staticmethod
    def _top(market):
        return dict(best_bid=market.best_bid, best_ask=market.best_ask, bid_quantity=market.bid_quantity,
                    ask_quantity=market.ask_quantity, local_timestamp_ms=market.local_timestamp_ms)

    def observe(self, market, *, schedule):
        """Execution-disabled: the native preflight only, never START/route/advance."""
        observation = self.owner.observe_timed_shadow(market_state=market, risk_control=ControlInputs(False))
        reference = self.tracker.reference(observation.decision)
        upper = self.q.exchange_interval(observation.decision.monotonic_after_ns)[1]
        reason = self.venue.opening_precondition(reference, exchange_upper_ms=upper,
                                                 best_bid=market.best_bid, best_ask=market.best_ask)
        self.evidence.append("SHADOW", dict(schedule=schedule, decision=_clock(observation.decision), status=observation.status,
            cutoff_ms=self.q.exchange_interval(observation.decision.monotonic_before_ns)[0] - self.timing.publication_delay_ms,
            venue=reason, q0=self._qualification_margin(observation.decision),
            durations_ms=dict(owner_call=observation.elapsed_ns / 1e6), market_top=self._top(market)))
        return observation.status

    def finish(self, reason=None):
        """Native stop: halt() certifies only a flat, NORMAL, covered session; otherwise HALT_NOT_CLEAN."""
        self.stop_reason = self.stop_reason or reason or "STOPPED"
        drain = None
        if self.owner.state is RecoveryState.RUNNING:
            drain = self.owner.drain_status()
            try:
                outcome = self.owner.halt()
                halt = "CLEAN" if outcome in (None, "CLEAN") else outcome
            except BaseException as error:
                halt = f"HALT_NOT_CLEAN: {type(error).__name__}: {error}"
        else:
            halt = "QUARANTINED_BEFORE_HALT"
        snapshot = self.owner.session_snapshot
        adapter = self.adapter.close()
        summary = dict(stop_reason=self.stop_reason, halt=halt, drain=drain, completed_cycles=snapshot.completed_cycles,
            skips=self.skips, preflights=self.preflights, armed=self.armed, quarantine=snapshot.quarantine_reason,
            state_json_sha256=hashlib.sha256(snapshot.state_json.encode()).hexdigest(), adapter=adapter)
        self.evidence.append("TRIAL_END", summary)
        self.evidence.close()
        return summary
