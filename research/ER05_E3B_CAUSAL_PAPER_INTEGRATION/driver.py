"""Two-axis offline orchestration. All economic mutations belong to existing owners."""
from dataclasses import dataclass, fields, is_dataclass, replace
from decimal import Decimal, localcontext
from enum import Enum
from fractions import Fraction
import heapq

from accounting.accounting_files.accounting_engine import apply_execution_result
from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files.capital_cycle_snapshot import build_capital_cycle_snapshot
from integration.integration_files.paper_decision_cycle import run_paper_decision_cycle
from integration.integration_files.risk_session_state import start_risk_session
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.execution_response import ExecutionResponseType
from oms.oms_files.execution_response_handler import apply_execution_response_with_audit
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue, EVENT_PRIORITY
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig, create_paper_exchange
from paper_execution.paper_files.paper_models import (
    AggressiveTradeEvent, BookLevelUpdate, PaperEventType, PlaceArrivalPolicy, TopOfBookUpdate,
)
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskLatch
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.markets import MarketUniverse
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.temporal import (
    ClockScenario, LatencyScenario, feedback_window, integer, order_window, reference,
)

NS = 1_000_000


class QualificationError(ValueError):
    """FAIL or NOT_EVALUABLE; neither may be silently promoted to PASS."""
    def __init__(self, status, reason):
        self.status = status
        super().__init__(status + ': ' + reason)


def require(verdict):
    if verdict.status != 'PASS':
        raise QualificationError(verdict.status, verdict.reason)
    return verdict


def encode(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (Decimal, Fraction)):
        return str(value)
    if is_dataclass(value):
        return {f.name: encode(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [encode(v) for v in value]
    if isinstance(value, (frozenset, set)):
        return sorted(encode(v) for v in value)
    return value


def ceil_ms(ns):
    return -(-ns // NS)


def lower_inverse(clock, exchange_ns):
    """Earliest local ns when every admitted clock has reached this venue event."""
    numerator = (exchange_ns - clock.anchor_exchange_lower_ns) * 1_000_000
    local = clock.anchor_local_ns + max(0, -(-numerator // (1_000_000 - clock.drift_ppm)))
    if local > clock.expires_local_ns:
        raise QualificationError('NOT_EVALUABLE', 'venue event outside clock horizon')
    return local


@dataclass(frozen=True)
class ReplayScenario:
    clock: ClockScenario
    latency: LatencyScenario
    cancel_effective_delay_ns: int
    processing_ns: int
    ref: str
    max_events: int
    max_pending_events: int
    max_responses: int
    max_decisions: int

    def __post_init__(self):
        if type(self.clock) is not ClockScenario or type(self.latency) is not LatencyScenario:
            raise ValueError('explicit corrected clock/latency scenarios required')
        reference(self.ref)
        for name in ('cancel_effective_delay_ns', 'processing_ns', 'max_events',
                     'max_pending_events', 'max_responses', 'max_decisions'):
            integer(getattr(self, name), name)
        if min(self.max_events, self.max_pending_events, self.max_responses, self.max_decisions) < 1:
            raise ValueError('positive bounded replay capacity required')


@dataclass(frozen=True)
class VenueObservation:
    event: object
    publication_exchange_ns: int
    receipt_sequence: int
    item_index: int
    lineage: tuple
    provenance: str
    original_receive_ns: int | None = None
    payload_sha256: str | None = None
    prefix_sha256: str | None = None
    depth_version: int | None = None

    def __post_init__(self):
        if type(self.event) not in (AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate):
            raise ValueError('existing Paper market DTO required')
        for name in ('publication_exchange_ns', 'receipt_sequence', 'item_index'):
            integer(getattr(self, name), name)
        if self.event.exchange_timestamp_ms * NS > self.publication_exchange_ns:
            raise QualificationError('FAIL', 'event execution after publication')
        if type(self.lineage) is not tuple or len(self.lineage) != 3 or self.lineage[0] != self.event.symbol:
            raise ValueError('symbol/source/generation lineage required')
        reference(self.provenance)

    @property
    def key(self):
        return (self.event.exchange_timestamp_ms, event_kind(self.event)[0],
                self.receipt_sequence, self.item_index)


def event_kind(event):
    if type(event) is AggressiveTradeEvent:
        return EVENT_PRIORITY[PaperEventType.MARKET_TRADE], PaperEventType.MARKET_TRADE, 'trade'
    if type(event) is BookLevelUpdate:
        return EVENT_PRIORITY[PaperEventType.BOOK_UPDATE], PaperEventType.BOOK_UPDATE, 'book_update'
    if type(event) is TopOfBookUpdate:
        return EVENT_PRIORITY[PaperEventType.TOP_OF_BOOK_UPDATE], PaperEventType.TOP_OF_BOOK_UPDATE, 'top_of_book'
    raise ValueError('unknown venue DTO')


@dataclass(frozen=True)
class AgentView:
    market: MarketState
    cutoff_local_ns: int
    last_available_local_ns: int
    lineage: tuple
    prefix_sha256: str

    def validate(self, symbol, cutoff, lineage):
        integer(self.cutoff_local_ns, 'view cutoff')
        integer(self.last_available_local_ns, 'view availability')
        if (self.market.symbol != symbol or self.lineage != lineage
                or self.cutoff_local_ns != cutoff or self.last_available_local_ns > cutoff
                or self.market.local_timestamp_ms != cutoff // NS):
            raise QualificationError('FAIL', 'agent view cutoff/lineage mismatch or lookahead')
        for name in ('ticker_received_ms', 'depth_received_ms', 'trade_received_ms'):
            value = getattr(self.market, name)
            if value is not None and value > cutoff // NS:
                raise QualificationError('FAIL', 'future market receipt used in decision')


def accounting_oracle(initial, applied):
    """Read-only exact cash oracle from applied evidence, never used by decisions.

    Cash/base/fees are rational. Cost average and realized P&L also replay the
    documented Decimal division boundary; rational cost/P&L are reported separately.
    """
    base, quote, fees = map(Fraction, (initial.base_quantity, initial.quote_quantity, initial.fees_paid_quote))
    average = None if initial.average_cost is None else Fraction(initial.average_cost)
    realized = Fraction(initial.realized_pnl)
    avg_decimal, pnl_decimal = initial.average_cost, initial.realized_pnl
    def finite_decimal(value):
        # Money products/sums terminate; provision precision independently of owner helpers.
        with localcontext() as context:
            context.prec = max(100, len(str(abs(value.numerator))) + len(str(value.denominator)) + 10)
            return Decimal(value.numerator) / Decimal(value.denominator)
    for side, qty, price, rate in applied:
        q, p, f = map(Fraction, (qty, price, rate))
        cost, fee = q * p, q * p * f
        fees += fee
        if side == 'BID':
            average = ((base * (average or 0)) + cost + fee) / (base + q)
            weighted_cost = base * Fraction(avg_decimal or 0) + cost + fee
            avg_decimal = finite_decimal(weighted_cost) / finite_decimal(base + q)
            base, quote = base + q, quote - cost - fee
        else:
            realized += cost - fee - q * average
            pnl_decimal = finite_decimal(Fraction(pnl_decimal) + cost - fee - q * Fraction(avg_decimal))
            base, quote = base - q, quote + cost - fee
            if base == 0:
                average = avg_decimal = None
    return dict(base=base, quote=quote, fees=fees, rational_average=average,
                rational_realized=realized, average=avg_decimal, realized=pnl_decimal)


class CausalPaperDriver:
    """One selected market/account; serial routing, explicit delayed public feedback.

    Agent views must come from AvailablePrefix/OwnedL2 or declared synthetic fixtures.
    The venue stream is independently sorted; it is never an agent information source.
    """
    def __init__(self, universe, symbol, lineage, scenario, venue_events, *,
                 execution_constraints, quote_config, inventory_config, fee_schedule,
                 initial_accounting, risk_config, execution_session_id):
        if type(universe) is not MarketUniverse:
            raise ValueError('verified or explicitly synthetic MarketUniverse required')
        universe.require(symbol)
        if type(lineage) is not tuple or len(lineage) != 3 or lineage[0] != symbol:
            raise ValueError('selected market lineage required')
        if type(scenario) is not ReplayScenario:
            raise ValueError('explicit bounded replay scenario required')
        if initial_accounting.symbol != symbol:
            raise ValueError('one market per account required')
        self.universe, self.symbol, self.lineage, self.scenario = universe, symbol, lineage, scenario
        self.initial = self.accounting = initial_accounting
        self.constraints, self.quote_config, self.inventory_config = execution_constraints, quote_config, inventory_config
        self.fees, self.risk_config, self.risk_session = fee_schedule, risk_config, None
        # Venue history may precede the clock anchor. Start at the Paper epoch,
        # ingest that history before the first decision, with no account orders.
        self.paper = create_paper_exchange(SimulatedClock(0), EventQueue(), {symbol: execution_constraints},
            execution_session_id, place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
        self.store, self.audit, self.guard = OrderStore(), AuditTrail(), LocalTimeGuard()
        self.ids, self.fill_ids = ClientOrderIdGenerator(execution_session_id), frozenset()
        self.venue = iter(venue_events)
        self.next_venue, self.last_venue_key = None, None
        self.pending_feedback, self.context, self.place_windows, self.cancel_windows = [], {}, {}, {}
        self.trace, self.applied, self.counts = [], [], dict(events=0, responses=0, decisions=0)
        self.last_cutoff = scenario.clock.anchor_local_ns
        self.failure = None

    def _stop(self, error):
        self.paper.invalidate_run()
        self.failure = dict(status=getattr(error, 'status', 'FAIL'), reason=str(error))

    def _check(self, cutoff):
        if self.failure or self.paper.failed:
            raise RuntimeError('causal Paper run is terminal: discard runtime')
        integer(cutoff, 'decision/advance cutoff')
        if cutoff < self.last_cutoff:
            raise QualificationError('FAIL', 'local cutoff regression')
        bounds = self.scenario.clock.at(cutoff, decision_local_ns=cutoff)
        if bounds is None or self.scenario.latency.declared_local_ns > cutoff:
            raise QualificationError('NOT_EVALUABLE', 'future or expired clock/latency scenario')
        return bounds

    def _schedule_until(self, target):
        while True:
            if self.next_venue is None:
                self.next_venue = next(self.venue, None)
            item = self.next_venue
            if item is None or item.event.exchange_timestamp_ms > target:
                return
            if item.event.symbol != self.symbol or item.lineage != self.lineage:
                raise QualificationError('FAIL', 'venue market/lineage mismatch')
            if self.last_venue_key is not None and item.key < self.last_venue_key:
                raise QualificationError('FAIL', 'venue stream not sorted by explicit event key')
            _, kind, field = event_kind(item.event)
            event = self.paper.event_queue.schedule(item.event.exchange_timestamp_ms, kind, None,
                self.paper.current_time_ms, **{field: item.event})
            self.context[event.sequence_id] = item
            self.next_venue, self.last_venue_key = None, item.key
            if len(self.paper.event_queue.pending_events()) > self.scenario.max_pending_events:
                raise QualificationError('NOT_EVALUABLE', 'pending event resource cap')

    def _observe(self, event, responses):
        self.counts['events'] += 1
        if self.counts['events'] > self.scenario.max_events:
            raise QualificationError('NOT_EVALUABLE', 'event resource cap')
        cause = self.context.pop(event.sequence_id, None)
        venue_ns = event.scheduled_at_ms * NS
        if event.event_type not in (PaperEventType.BOOK_UPDATE, PaperEventType.TOP_OF_BOOK_UPDATE):
            self.trace.append(dict(kind='VENUE', event=encode(event), provenance=encode(cause)))
        for response in responses:
            self.counts['responses'] += 1
            if self.counts['responses'] > self.scenario.max_responses:
                raise QualificationError('NOT_EVALUABLE', 'response resource cap')
            is_cancel = response.response_type in (ExecutionResponseType.CANCEL_CONFIRMED, ExecutionResponseType.CANCEL_REJECTED)
            window, rounded_arrival = (self.cancel_windows if is_cancel else self.place_windows)[response.client_order_id]
            require(window.require_execution(venue_ns))
            if venue_ns < rounded_arrival:
                raise QualificationError('FAIL', 'response/fill precedes rounded eligible arrival')
            publication = venue_ns if cause is None else cause.publication_exchange_ns
            if publication > venue_ns + self.scenario.latency.feedback_delay_exchange_ns:
                raise QualificationError('FAIL', 'feedback scenario would precede associated publication')
            feedback = feedback_window(venue_ns, window, clock=self.scenario.clock, latency=self.scenario.latency)
            require(feedback.verdict)
            record = dict(response=encode(response), cause=encode(cause),
                          generated_exchange_ns=venue_ns, publication_exchange_ns=publication,
                          receive_barrier_local_ns=feedback.receive_not_before_local_ns,
                          available_local_ns=feedback.available_local_ns,
                          scenario_ref=self.scenario.ref, lineage=list(self.lineage))
            heapq.heappush(self.pending_feedback, (feedback.available_local_ns, self.counts['responses'], response, record))

    def _deliver(self, cutoff):
        while self.pending_feedback and self.pending_feedback[0][0] <= cutoff:
            available, _, response, record = heapq.heappop(self.pending_feedback)
            # Exact ns trace, floor into the legacy OMS ms clock. Never ceil past D.
            # Sub-ms order is retained in trace/heap; floor is monotone.
            local_ms = available // NS
            before = self.accounting
            mapped = self.guard.remap(response, local_ms)
            origin = self.audit.resolve_response_decision_id(mapped)
            applied = apply_execution_response_with_audit(mapped, self.store, self.fill_ids, self.audit, origin)
            self.fill_ids = applied.processed_fill_ids
            self.accounting = apply_execution_result(self.accounting, applied, self.fees)
            if applied.applied_fill is not None:
                fill = applied.applied_fill
                self.applied.append((applied.order.side, Decimal(str(fill.quantity)),
                                     Decimal(str(fill.price)), self.fees.maker_rate))
            record.update(kind='FEEDBACK', applied_local_ns=available, added_feedback_lag_ns=0,
                          accounting_before=encode(before), accounting_after=encode(self.accounting),
                          applied_fill_id=None if applied.applied_fill is None else applied.applied_fill.fill_id)
            self.trace.append(record)
            self.check_accounting()

    def advance(self, cutoff):
        """Advance venue and deliver each report at its barrier, independent of cadence."""
        try:
            bounds = self._check(cutoff)
            target = bounds[0] // NS
            self._schedule_until(target)
            self.paper.advance_to(target, on_event=self._observe)
            self._deliver(cutoff)
            self.last_cutoff = cutoff
        except BaseException as error:
            self._stop(error)
            raise

    def check_accounting(self):
        snapshot = build_capital_cycle_snapshot(self.accounting, self.store, self.fees)
        oracle = accounting_oracle(self.initial, self.applied)
        actual = self.accounting
        if (Fraction(actual.base_quantity) != oracle['base'] or Fraction(actual.quote_quantity) != oracle['quote']
                or Fraction(actual.fees_paid_quote) != oracle['fees'] or actual.average_cost != oracle['average']
                or actual.realized_pnl != oracle['realized']):
            raise QualificationError('FAIL', 'Accounting differs from independent evidence oracle')
        return snapshot, oracle

    def decide(self, cutoff, view, *, control=ControlInputs(False), before_route=None):
        try:
            self.advance(cutoff)
            view.validate(self.symbol, cutoff, self.lineage)
            self.counts['decisions'] += 1
            if self.counts['decisions'] > self.scenario.max_decisions:
                raise QualificationError('NOT_EVALUABLE', 'decision resource cap')
            window = order_window(cutoff, clock=self.scenario.clock, latency=self.scenario.latency)
            require(window.verdict)
            arrival_ns = ceil_ms(window.conservative_arrival_exchange_ns) * NS
            arrival_delay_ms = arrival_ns // NS - self.paper.current_time_ms
            effective_delay_ms = ceil_ms(self.scenario.cancel_effective_delay_ns)
            latency = PaperLatencyConfig(arrival_delay_ms, arrival_delay_ms,
                                         arrival_delay_ms, arrival_delay_ms + effective_delay_ms)
            if self.risk_session is None:
                self.risk_session = start_risk_session(self.accounting, view.market, self.risk_config,
                    RiskLatch(LatchPhase.NORMAL, None, (), None))
            self.guard.accept(cutoff // NS)
            def bind(commands, risk_result):
                for prepared in commands:
                    windows = self.place_windows if prepared.command.command_type.value == 'PLACE' else self.cancel_windows
                    windows[prepared.order.client_order_id] = (window, arrival_ns)
                if before_route is not None:
                    before_route(commands, risk_result)
            decision = run_paper_decision_cycle(view.market, self.accounting, self.store, self.fees,
                self.quote_config, self.constraints.quote_constraints, self.constraints, self.inventory_config,
                self.ids, self.audit, self.paper, latency, self.guard_decision_id(), cutoff // NS,
                risk_session=self.risk_session, risk_control=control, before_route=bind)
            self.risk_session = replace(self.risk_session, latch=decision.risk_result.risk_decision.next_latch)
            self.trace.append(dict(kind='DECISION', cutoff_local_ns=cutoff, view=encode(view),
                arrival_interval_ns=[window.arrival_lower_exchange_ns, window.arrival_upper_exchange_ns],
                scheduled_arrival_ns=arrival_ns,
                conservative_wait_ns=arrival_ns-window.arrival_lower_exchange_ns,
                decision=encode(decision), accounting=encode(self.accounting)))
            self.check_accounting()
            return decision
        except BaseException as error:
            self._stop(error)
            raise

    def guard_decision_id(self):
        return f'decision-{self.counts["decisions"]:08d}'

    def failure_evidence(self):
        """Preserve undelivered responses after fail-stop; never call an oracle/retry."""
        return dict(failure=self.failure, trace=encode(self.trace), accounting=encode(self.accounting),
            processed_fill_ids=sorted(self.fill_ids), paper_failed=self.paper.failed,
            paper_execution_evidence_complete=self.paper.execution_evidence_complete,
            paper_orders=encode(self.paper.orders_snapshot()),
            paper_responses=encode(self.paper.execution_responses_snapshot()),
            pending_feedback=encode([item[3] for item in sorted(self.pending_feedback)]),
            oms_orders=encode([self.store.orders_by_client_id[key]
                              for key in sorted(self.store.orders_by_client_id)]),
            audit=encode(self.audit.entries()))

    def result(self):
        _, oracle = self.check_accounting()
        return dict(status='PASS' if self.failure is None else self.failure['status'], failure=self.failure,
            symbol=self.symbol, lineage=list(self.lineage), scenario=encode(self.scenario), counts=self.counts,
            accounting=encode(self.accounting), oracle=encode(oracle),
            fill_ids=sorted(self.fill_ids), maker_arrivals=encode(self.paper.maker_arrival_assessments()),
            unmodeled_opportunities=encode(self.paper.unmodeled_fill_opportunities()),
            pending_feedback=len(self.pending_feedback), pending_order_events=len(self.paper.event_queue.pending_events()),
            ending_orders=encode(self.paper.orders_snapshot()), trace=self.trace)
