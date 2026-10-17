"""One supervised Paper entry point, gated before any execution side effects."""

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files import paper_closed_loop as _paper_closed_loop
from integration.integration_files.risk_session_state import RiskSessionState
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import PlaceArrivalPolicy
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig
from recovery.recovery_files.recovery_gate import RecoveryGate, RecoveryState, RecoveryTransitionError
from recovery.recovery_files.fresh_session import (
    _FreshPaperSession, FreshSessionError, SessionProgress, SessionSnapshot, TimedCycleResult, TimedCycleSkipped,
    ShadowObservation,
)
from integration.integration_files.causal_clock import TimedProfile
from market_data.market_files.mexc_causal_driver import MexcCausalDriver
from recovery.recovery_files.health_evidence import TimedHealthPolicy
from recovery.recovery_files.trial_contract import OpeningWindow, VenueContract
from risk.risk_files.risk_models import ControlInputs, LatchPhase


class RecoveryCoordinator:
    """Own one fresh offline Paper graph, durable path and lifetime domain lease.

    One serial caller must retain the same persistent session_root for its Paper
    domain. No mutable execution owners are accepted or exposed. Direct legacy
    calls/private-state tampering bypass this scope. No same-session resume or
    historical-owner adoption exists; HALTED is terminal for this instance.
    """

    __slots__ = ("__gate", "__fresh_key", "__session")

    def __init__(self) -> None:
        if hasattr(self, "_RecoveryCoordinator__gate"):
            raise RecoveryTransitionError("RecoveryCoordinator is already initialized")
        self.__gate = RecoveryGate()
        self.__fresh_key = object()
        self.__gate._bind_fresh_owner(self.__fresh_key)
        self.__session = None

    @property
    def state(self) -> RecoveryState:
        return self.__gate.state

    @property
    def is_open(self) -> bool:
        return self.__gate.is_open

    def transition_to(self, target: RecoveryState) -> None:
        """Historical closed markers only; public RUNNING authorization is refused."""
        if target is RecoveryState.HALTED and self.__session is not None:
            self.halt()
            return
        self.__gate.transition_to(target)

    @property
    def session_snapshot(self) -> SessionSnapshot | None:
        """Immutable observations, never a mutable runtime or adoption authority."""
        return None if self.__session is None else self.__session.snapshot()

    @property
    def session_progress(self) -> SessionProgress | None:
        """G2: identity, cycle count and Paper time without serializing the owners."""
        session = self.__session
        return None if session is None else SessionProgress(session.session_id, str(session.path),
                                                            session.completed_cycles, session.paper.current_time_ms)

    @property
    def checkpoint_version(self) -> int | None:
        """The owned session's declared checkpoint version (v4 bounds the Paper history)."""
        session = self.__session
        return None if session is None else session.checkpoint_version

    def paper_observation(self) -> tuple:
        """G2: (retained Paper orders, unmodeled fill opportunities), the same tuples
        session_snapshot carries, without serializing the owners. Read-only."""
        session = self.__session
        if session is None:
            raise FreshSessionError("no owned fresh session")
        return session.paper.orders_snapshot(), session.paper.unmodeled_fill_opportunities()

    def enable_paper_evidence(self) -> None:
        """Diagnostics V3: opt the owned Paper into change tracking before any order."""
        session = self.__session
        if session is None:
            raise FreshSessionError("no owned fresh session")
        session.paper.enable_evidence_tracking()

    def paper_evidence(self, unmodeled_from: int) -> tuple:
        """Diagnostics V3: (order changes since the previous call, unmodeled total,
        opportunities from unmodeled_from, order lookup). Never copies retained history."""
        session = self.__session
        if session is None:
            raise FreshSessionError("no owned fresh session")
        paper = session.paper
        return (paper.drain_evidence_changes(), paper.unmodeled_count(), paper.unmodeled_from(unmodeled_from),
                paper.get_order)

    def initialize_fresh_session(self, *, session_root, market_state: MarketState, initial_exchange_ms: int,
            accounting_state: AccountingState, risk_session: RiskSessionState, risk_control: ControlInputs,
            fee_schedule: FeeSchedule, quote_config: QuoteConfig, instrument_constraints: InstrumentConstraints,
            execution_constraints: ExecutionConstraints, inventory_config: InventoryConfig,
            latency_config: PaperLatencyConfig, volatility_config: VolatilityConfig | None = None,
            sizing_config: SizingConfig | None = None, timed_profile: TimedProfile | None = None,
            market_data_source: MexcCausalDriver | None = None, health_policy: TimedHealthPolicy | None = None,
            opening_window: OpeningWindow | None = None, venue: VenueContract | None = None,
            place_arrival_policy: PlaceArrivalPolicy = PlaceArrivalPolicy.HISTORICAL_REST,
            incremental_recovery: bool = False, checkpoint_version: int = 2,
            evidence_segments: dict | None = None, journal_dictionary: str | None = None,
            succession_contract: dict | None = None) -> SessionSnapshot:
        """Verify and create a new owned session; no caller flags, IDs or callbacks.

        Acquiring the domain lease, checking all prior evidence and confirming
        genesis precede private authorization. Any failure terminates this gate.
        An optional finite-trial contract is declared in GENESIS and immutable.
        """
        self.__gate._fresh_transition(self.__fresh_key, RecoveryState.INITIALIZING)
        try:
            self.__session = _FreshPaperSession(session_root=session_root, market_state=market_state,
                initial_exchange_ms=initial_exchange_ms, accounting_state=accounting_state, risk_session=risk_session,
                risk_control=risk_control, fee_schedule=fee_schedule, quote_config=quote_config,
                instrument_constraints=instrument_constraints, execution_constraints=execution_constraints,
                inventory_config=inventory_config, latency_config=latency_config,
                volatility_config=volatility_config, sizing_config=sizing_config, timed_profile=timed_profile,
                market_data_source=market_data_source, health_policy=health_policy,
                opening_window=opening_window, venue=venue, place_arrival_policy=place_arrival_policy,
                incremental_recovery=incremental_recovery, checkpoint_version=checkpoint_version,
                evidence_segments=evidence_segments, journal_dictionary=journal_dictionary,
                succession_contract=succession_contract)
            self.__session.require_operational()
            self.__gate._fresh_transition(self.__fresh_key, RecoveryState.READY_BLOCKED)
            self.__gate._fresh_transition(self.__fresh_key, RecoveryState.RUNNING)
            return self.__session.snapshot()
        except BaseException:
            self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                self.__session.quarantine("INITIALIZATION_FAILED")
            raise

    def run_cycle(self, *, market_state: MarketState, risk_control: ControlInputs,
            decision_processed_at_ms: int, feedback_processed_at_ms: int, target_exchange_ms: int,
            market_events: tuple = ()) -> _paper_closed_loop.PaperClosedLoopStepResult:
        """START → real intent/feedback COMMIT hooks → frozen cycle → carry → CP.

        Any uncertainty halts/quarantines without retry. HARD_STOP's existing
        frozen cycle may cancel normally; its carried latch then terminates
        supervision. No emergency CANCEL or post-HALTED draining is introduced.
        """
        self.__gate.require_running()
        try:
            if self.__session is None:
                raise FreshSessionError("RUNNING is not bound to an owned fresh session")
            result = self.__session.execute(market_state=market_state, risk_control=risk_control,
                decision_processed_at_ms=decision_processed_at_ms, feedback_processed_at_ms=feedback_processed_at_ms,
                target_exchange_ms=target_exchange_ms, market_events=market_events)
            if result.next_risk_session.latch.phase is not LatchPhase.NORMAL:
                self.__gate.transition_to(RecoveryState.HALTED)
                self.__session.quarantine("HARD_STOP",
                    risk_decision=result.decision_result.risk_result.risk_decision,
                    manual_stop_requested=type(risk_control) is ControlInputs and risk_control.manual_kill_switch)
            return result
        except BaseException as error:
            if self.state is not RecoveryState.HALTED:
                self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                self.__session.quarantine("CYCLE_FAILED",
                    risk_decision=getattr(error, "risk_decision", None),
                    manual_stop_requested=type(risk_control) is ControlInputs and risk_control.manual_kill_switch)
            raise

    def run_timed_cycle(self, *, market_state: MarketState, risk_control: ControlInputs,
            market_events: tuple = ()) -> TimedCycleResult | TimedCycleSkipped:
        """Clock-owned START -> COMMIT hooks -> frozen cycle -> carry -> CP -> completion.

        Requires a TimedProfile at initialization; the caller supplies no local or
        exchange times. A skip changes nothing. Any uncertainty halts/quarantines
        without retry, exactly as run_cycle does. A Paper-scheduled pending CANCEL
        within its native deadline continues only under Risk VETO with CANCEL-only batches.
        """
        self.__gate.require_running()
        try:
            if self.__session is None:
                raise FreshSessionError("RUNNING is not bound to an owned fresh session")
            result = self.__session.execute_timed(market_state=market_state, risk_control=risk_control,
                market_events=market_events)
            if type(result) is TimedCycleResult and result.step.next_risk_session.latch.phase is not LatchPhase.NORMAL:
                self.__gate.transition_to(RecoveryState.HALTED)
                self.__session.quarantine("HARD_STOP",
                    risk_decision=result.step.decision_result.risk_result.risk_decision,
                    manual_stop_requested=type(risk_control) is ControlInputs and risk_control.manual_kill_switch)
            return result
        except BaseException as error:
            if self.state is not RecoveryState.HALTED:
                self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                self.__session.quarantine("CYCLE_FAILED",
                    risk_decision=getattr(error, "risk_decision", None),
                    manual_stop_requested=type(risk_control) is ControlInputs and risk_control.manual_kill_switch)
            raise

    def observe_timed_shadow(self, *, market_state: MarketState,
                             risk_control: ControlInputs) -> ShadowObservation:
        """Run the owned native preflight only; no execution or Paper advance.

        Requires effect-free genesis owners. One serial feed-thread caller must
        build the snapshot and call this synchronously, with no yield between.
        """
        self.__gate.require_running()
        try:
            if self.__session is None:
                raise FreshSessionError("RUNNING is not bound to an owned fresh session")
            return self.__session.observe_shadow(market_state=market_state, risk_control=risk_control)
        except BaseException as error:
            self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                self.__session.quarantine("SHADOW_FAILED", risk_decision=getattr(error, "risk_decision", None),
                    manual_stop_requested=type(risk_control) is ControlInputs and risk_control.manual_kill_switch)
            raise

    def renew_clock_epoch(self, **arguments) -> dict:
        """STARK_MULTI_EPOCH_CLOCK_V1: one durable barrier between completed cycles (fresh_session.renew_clock_epoch).

        Any failure, before or after the COMMIT, halts and quarantines the session without retry.
        """
        self.__gate.require_running()
        try:
            if self.__session is None:
                raise FreshSessionError("RUNNING is not bound to an owned fresh session")
            return self.__session.renew_clock_epoch(**arguments)
        except BaseException as error:
            if self.state is not RecoveryState.HALTED:
                self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                control = arguments.get("risk_control")
                self.__session.quarantine("EPOCH_TRANSITION_FAILED", risk_decision=getattr(error, "risk_decision", None),
                    manual_stop_requested=type(control) is ControlInputs and control.manual_kill_switch)
            raise

    def evidence_seal_ready(self):
        """D-LR-10: whether a segment seal may be appended now (read-only)."""
        return (self.state is RecoveryState.RUNNING and self.__session is not None
                and self.__session.evidence_seal_ready())

    def prepare_evidence_seal(self, **arguments):
        """D-LR-10: the seal payload for two closed segment files; nothing is journaled.

        The caller has already closed the segment files: any failure halts and quarantines.
        """
        return self.__sealing(lambda session: session.prepare_evidence_seal(**arguments))

    def commit_evidence_seal(self, payload):
        """D-LR-10: append the prepared seal. Any failure halts and quarantines the session without retry."""
        return self.__sealing(lambda session: session.commit_evidence_seal(payload))

    def __sealing(self, step):
        self.__gate.require_running()
        try:
            if self.__session is None:
                raise FreshSessionError("RUNNING is not bound to an owned fresh session")
            return step(self.__session)
        except BaseException:
            if self.state is not RecoveryState.HALTED:
                self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                self.__session.quarantine("EVIDENCE_SEAL_FAILED")
            raise

    @property
    def clock_view(self):
        """Immutable read view of the current owned Clock; metadata never authorizes a transition."""
        if self.__session is None or self.__session.timed_profile is None:
            return None
        if self.__session.multi_epoch:
            prefix = self.__session.journal._verified_prefix
            cursor = None if prefix is None else prefix.history.get("clock")
            return None if cursor is None else cursor.view
        return self.__session._qualification()

    @property
    def clock_status(self):
        """Small copied Clock facts, not mutable owners or operational adoption."""
        if self.__session is None or not self.__session.multi_epoch:
            return None
        prefix = self.__session.journal._verified_prefix
        cursor = None if prefix is None else prefix.history.get("clock")
        return None if cursor is None else dict(cursor.state(), clock_root=cursor.root, journal_sequence=prefix.count)

    def request_clock_drain(self):
        """One-way closure of openings; ordinary native cycles own every CANCEL."""
        self.__gate.require_running()
        if self.__session is None or not self.__session.multi_epoch:
            raise FreshSessionError("multi-epoch owned session required")
        self.__session.openings_closed = True

    def certify_clock_events(self, events):
        """Read-only original receipt/availability bindings for bounded offered inputs."""
        self.__gate.require_running()
        if self.__session is None or not self.__session.multi_epoch:
            raise FreshSessionError("multi-epoch owned session required")
        return self.__session._certify_events(events)

    def epoch_timing_forecast(self, observation, *, first_decision_delay_ms=None):
        """Read-only segment forecast from the owned frontier and immutable policy."""
        self.__gate.require_running()
        if self.__session is None or not self.__session.multi_epoch:
            raise FreshSessionError("multi-epoch owned session required")
        return self.__session._segment_forecast(self.clock_view, observation, first_decision_delay_ms=first_decision_delay_ms)

    def fail_clock_renewal(self, reason):
        """Terminal acquisition/closure failure before the barrier; no fallback, even when flat."""
        if type(reason) is not str or not reason.strip():
            raise ValueError("explicit Clock acquisition failure required")
        if self.state is RecoveryState.HALTED:
            return
        self.__gate.require_running()
        self.__gate.transition_to(RecoveryState.HALTED)
        if self.__session is not None:
            self.__session.quarantine("EPOCH_ACQUISITION_FAILED")

    def advance_verification(self, max_records: int | None = None) -> dict:
        """D-LR-9: progressive independent verification between cycles (v4 sessions).

        Never inside a cycle; the halt still finishes it and re-reads every byte.
        A failed verification halts and quarantines the session, without retry.
        """
        self.__gate.require_running()
        try:
            if self.__session is None:
                raise FreshSessionError("RUNNING is not bound to an owned fresh session")
            return self.__session.advance_verification(max_records)
        except BaseException:
            if self.state is not RecoveryState.HALTED:
                self.__gate.transition_to(RecoveryState.HALTED)
            if self.__session is not None:
                self.__session.quarantine("VERIFICATION_FAILED")
            raise

    def drain_status(self) -> dict:
        """Read-only: has a closed opening window drained every owned effect?

        Complete means no active OMS order and no scheduled Paper event; halt()
        still decides cleanliness (flat, NORMAL, covered MATCH). Never a halt.
        """
        self.__gate.require_running()
        session = self.__session
        if session is None:
            raise FreshSessionError("RUNNING is not bound to an owned fresh session")
        active = session.store.active_orders(session.accounting.symbol)
        pending = len(session.paper.event_queue.pending_events())
        return dict(window_closed=session.openings_closed, active_orders=len(active),
                    cancel_pending=sum(order.cancel_pending for order in active), paper_events_pending=pending,
                    base_quantity=str(session.accounting.base_quantity),
                    complete=session.openings_closed and not active and pending == 0)

    def halt(self):
        """Terminal stop; clean succession requires verified flat, NORMAL evidence.

        Returns the certified outcome ("CLEAN", or the opt-in CLEAN_WITH_INVENTORY), None without a session.
        """
        self.__gate.transition_to(RecoveryState.HALTED)
        if self.__session is not None:
            return self.__session.halt()
        return None

    def run_paper_step(
        self,
        *,
        risk_session: RiskSessionState,
        risk_control: ControlInputs,
        market_state: MarketState,
        accounting_state: AccountingState,
        processed_fill_ids: frozenset[str],
        order_store: OrderStore,
        fee_schedule: FeeSchedule,
        quote_config: QuoteConfig,
        instrument_constraints: InstrumentConstraints,
        execution_constraints: ExecutionConstraints,
        inventory_config: InventoryConfig,
        id_generator: ClientOrderIdGenerator,
        audit_trail: AuditTrail,
        paper_exchange: PaperExchange,
        latency_config: PaperLatencyConfig,
        local_time_guard: LocalTimeGuard,
        decision_id: str,
        decision_processed_at_ms: int,
        feedback_processed_at_ms: int,
        target_exchange_ms: int,
        volatility_config: VolatilityConfig | None = None,
        sizing_config: SizingConfig | None = None,
    ) -> _paper_closed_loop.PaperClosedLoopStepResult:
        """Compatibility refusal boundary for caller-owned runtimes.

        The signature is retained. A.3 operates only through run_cycle, which
        owns the journal and callbacks. Supplying external owners can never
        create an unjournalled alternative, even when the fresh gate is open.
        """
        self.__gate.require_running()
        raise FreshSessionError("caller-owned runtimes are not authorized; use the owned run_cycle API")
