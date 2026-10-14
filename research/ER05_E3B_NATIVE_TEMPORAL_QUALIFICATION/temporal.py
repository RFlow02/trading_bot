"""Offline two-axis contracts. All physical scheduling is conditional, never fitted.

Nanoseconds and rational integer bounds avoid float rounding and time shifts.
An observation-only lower bound cannot produce an order/feedback schedule.
No matcher, clock sampler, live CycleClock, OMS or PaperExchange lives here.
"""
from dataclasses import dataclass

from market_data.market_files.mexc_feed_evidence import ReceiveClock

NS_PER_MS = 1_000_000


def integer(value, name, *, signed=False):
    if type(value) is not int or (not signed and value < 0):
        raise ValueError('explicit integer required: ' + name)


def reference(value):
    if type(value) is not str or not value.strip() or len(value) > 256:
        raise ValueError('explicit simulation provenance required')


@dataclass(frozen=True)
class Verdict:
    status: str
    reason: str
    conditional_on: str | None = None


@dataclass(frozen=True)
class Observation:
    identity: str
    execution_exchange_ns: int | None
    publication_exchange_ns: int | None
    received: ReceiveClock
    available_local_ns: int | None
    availability_ref: str | None
    lineage: str
    censored: bool = False

    def __post_init__(self):
        reference(self.identity)
        reference(self.lineage)
        if type(self.received) is not ReceiveClock:
            raise ValueError('original ReceiveClock required')
        for name in ('execution_exchange_ns', 'publication_exchange_ns', 'available_local_ns'):
            value = getattr(self, name)
            if value is not None:
                integer(value, name)
        if self.available_local_ns is not None:
            reference(self.availability_ref)
            if self.available_local_ns < self.received.monotonic_after_ns:
                raise ValueError('availability precedes conservative receive endpoint')
        if (self.execution_exchange_ns is not None and self.publication_exchange_ns is not None
                and self.execution_exchange_ns > self.publication_exchange_ns):
            raise ValueError('execution follows publication')
        if type(self.censored) is not bool:
            raise ValueError('explicit censorship flag required')


def observation(frame, *, processing_ns=None, processing_ref=None, trade_index=None, censored=False):
    """Trade execution is original time; depth execution remains None.

    Wrapper createTime/lastOrderCreateTime are retained in the frame, never
    promoted to depth execution or arrival times. Processing is a declared
    scenario delay, not an observed E2A availability or an empirical maximum.
    """
    if processing_ns is not None:
        integer(processing_ns, 'scenario processing delay')
        reference(processing_ref)
    envelope, receipt = frame.envelope, frame.receipt
    execution = None
    suffix = 'frame'
    if trade_index is not None:
        integer(trade_index, 'native trade index')
        trade = envelope.trades[trade_index]
        execution = trade.exchange_timestamp_ms * NS_PER_MS
        suffix = f'trade:{trade_index}:{trade.trade_id}'
    return Observation(f'{receipt.sequence}:{suffix}', execution,
        envelope.send_time_ms * NS_PER_MS, receipt.clock,
        None if processing_ns is None else receipt.clock.monotonic_after_ns + processing_ns,
        processing_ref, f'{receipt.source_id}:{receipt.transport_generation}', censored)


def visibility(item, decision_local_ns, *, clock=None):
    integer(decision_local_ns, 'decision local time')
    if item.available_local_ns is None or item.publication_exchange_ns is None:
        return Verdict('NOT_EVALUABLE', 'missing availability/publication evidence')
    if item.available_local_ns > decision_local_ns:
        return Verdict('NOT_EVALUABLE', 'DEFER: unavailable at decision')
    if item.censored:
        return Verdict('NOT_EVALUABLE', 'censored observation')
    if clock is not None:
        interval = clock.at(item.received.monotonic_after_ns, decision_local_ns=decision_local_ns)
        if interval is None:
            return Verdict('NOT_EVALUABLE', 'clock scenario unavailable at decision', clock.ref)
        # Unknown downlink >=0: publication must not exceed venue time at receive.
        # Against upper this falsifies every admitted map; against lower permits
        # an uncertain subset, so do not report qualification of the whole set.
        if item.publication_exchange_ns > interval[1]:
            return Verdict('FAIL', 'publication is future under every admitted clock', clock.ref)
        if item.publication_exchange_ns > interval[0]:
            return Verdict('NOT_EVALUABLE', 'publication conflicts with part of clock scenario', clock.ref)
    return Verdict('PASS', 'available original observation', item.availability_ref)


class AvailablePrefix:
    """Single lookahead over a receive-ordered stream at fixed declared processing.

    Only advance() returns agent inputs. Future frames never affect the visible
    digest, publication lower bound or lineage. This is an observation gate,
    not the future economic driver. Full archive audit results are venue-only.
    """
    def __init__(self, frames, *, processing_ns, processing_ref):
        integer(processing_ns, 'scenario processing delay')
        reference(processing_ref)
        self.frames = iter(frames)
        self.processing_ns, self.processing_ref = processing_ns, processing_ref
        self.pending = None
        self.last_decision = -1
        self.visible_digest = None
        self.last_receive = -1
        self.lineage = None
        self.venue_now_lower_ns = None
        self.failure = None

    def advance(self, decision_local_ns):
        integer(decision_local_ns, 'decision local time')
        if self.failure:
            raise ValueError(self.failure)
        if decision_local_ns < self.last_decision:
            self.failure = 'decision local regression'
            raise ValueError(self.failure)
        self.last_decision = decision_local_ns
        while True:
            if self.pending is None:
                try:
                    peek = getattr(self.frames, 'peek_receive_ns', None)
                    if peek is not None:
                        received = peek()
                        if received is None or received + self.processing_ns > decision_local_ns:
                            return
                    self.pending = next(self.frames, None)
                except (ValueError, RuntimeError, KeyError, TypeError) as error:
                    self.failure = 'input prefix rejected: ' + str(error)
                    raise
            if self.pending is None:
                return
            frame = self.pending
            # Check raw receive before inspecting any future content/lineage.
            if frame.receipt.clock.monotonic_after_ns + self.processing_ns > decision_local_ns:
                return
            item = observation(frame, processing_ns=self.processing_ns, processing_ref=self.processing_ref)
            if frame.receipt.clock.monotonic_before_ns < self.last_receive or self.lineage not in (None, item.lineage):
                self.failure = 'receipt regression/new lineage requires fresh prefix owner'
                raise ValueError(self.failure)
            if visibility(item, decision_local_ns).status != 'PASS':
                self.failure = 'observation unqualified'
                raise ValueError(self.failure)
            self.lineage = item.lineage
            self.last_receive = frame.receipt.clock.monotonic_after_ns
            self.visible_digest = frame.prefix_sha256
            self.venue_now_lower_ns = max(self.venue_now_lower_ns or 0, item.publication_exchange_ns)
            self.pending = None
            yield frame

    def scheduling_qualification(self):
        return Verdict('NOT_EVALUABLE', 'observations provide no finite venue-now upper bound')


@dataclass(frozen=True)
class ClockScenario:
    """Declared bilateral anchor and rate envelope, never estimated from E2A.

    E(A) in [lo, hi], and venue/local rate in [1-d,1+d] throughout
    [A, expiry]. Clock is monotone. d<1. An external scenario protocol supplies
    these hypotheses and their declaration time before any dependent decision.
    A point clock is lo=hi,d=0. Signed exchange anchors support translation tests.
    """
    anchor_local_ns: int
    anchor_exchange_lower_ns: int
    anchor_exchange_upper_ns: int
    drift_ppm: int
    expires_local_ns: int
    declared_local_ns: int
    ref: str

    def __post_init__(self):
        for name in ('anchor_local_ns', 'drift_ppm', 'expires_local_ns', 'declared_local_ns'):
            integer(getattr(self, name), name)
        for name in ('anchor_exchange_lower_ns', 'anchor_exchange_upper_ns'):
            integer(getattr(self, name), name, signed=True)
        reference(self.ref)
        if (self.anchor_exchange_lower_ns > self.anchor_exchange_upper_ns
                or self.drift_ppm >= 1_000_000 or self.expires_local_ns < self.anchor_local_ns
                or self.declared_local_ns > self.anchor_local_ns):
            raise ValueError('invalid declared clock scenario bounds')

    def at(self, local_ns, *, decision_local_ns):
        integer(local_ns, 'local projection time')
        integer(decision_local_ns, 'scenario knowledge cutoff')
        if not (self.declared_local_ns <= decision_local_ns
                and self.anchor_local_ns <= decision_local_ns <= self.expires_local_ns
                and self.anchor_local_ns <= local_ns <= self.expires_local_ns):
            return None
        delta = local_ns - self.anchor_local_ns
        lower = self.anchor_exchange_lower_ns + delta * (1_000_000 - self.drift_ppm) // 1_000_000
        upper = self.anchor_exchange_upper_ns - (-delta * (1_000_000 + self.drift_ppm) // 1_000_000)
        return lower, upper

    def validate_truth(self, local_ns, exchange_ns, *, decision_local_ns):
        integer(exchange_ns, 'synthetic exchange truth', signed=True)
        bounds = self.at(local_ns, decision_local_ns=decision_local_ns)
        if bounds is None:
            return Verdict('NOT_EVALUABLE', 'clock unavailable/expired', self.ref)
        return Verdict('PASS' if bounds[0] <= exchange_ns <= bounds[1] else 'FAIL',
                       'truth inside declared envelope' if bounds[0] <= exchange_ns <= bounds[1] else 'clock bound violated', self.ref)


@dataclass(frozen=True)
class LatencyScenario:
    """Declared outbound interval and feedback total upper bound, in venue ns.

    feedback_delay_exchange_ns includes venue processing/publication and downlink.
    feedback_processing_local_ns is a separate declared local presentation delay.
    These are simulation hypotheses. REST RTT and empirical maxima supply none.
    """
    outbound_lower_ns: int
    outbound_upper_ns: int
    feedback_delay_exchange_ns: int
    feedback_processing_local_ns: int
    declared_local_ns: int
    ref: str

    def __post_init__(self):
        for name in ('outbound_lower_ns', 'outbound_upper_ns', 'feedback_delay_exchange_ns',
                     'feedback_processing_local_ns', 'declared_local_ns'):
            integer(getattr(self, name), name)
        reference(self.ref)
        if self.outbound_lower_ns > self.outbound_upper_ns:
            raise ValueError('reversed outbound bounds')


@dataclass(frozen=True)
class OrderWindow:
    verdict: Verdict
    decision_local_ns: int
    arrival_lower_exchange_ns: int | None = None
    arrival_upper_exchange_ns: int | None = None

    @property
    def conservative_arrival_exchange_ns(self):
        """Latest admissible arrival; may add waiting, never an exact latency claim."""
        return self.arrival_upper_exchange_ns if self.verdict.status == 'PASS' else None

    def require_execution(self, execution_exchange_ns):
        integer(execution_exchange_ns, 'execution exchange time', signed=True)
        if self.conservative_arrival_exchange_ns is None:
            return Verdict('NOT_EVALUABLE', 'no qualified arrival schedule')
        return Verdict('PASS' if execution_exchange_ns >= self.conservative_arrival_exchange_ns else 'FAIL',
                       'execution after every admitted arrival' if execution_exchange_ns >= self.conservative_arrival_exchange_ns else 'execution before conservative arrival',
                       self.verdict.conditional_on)


def order_window(decision_local_ns, *, clock=None, latency=None):
    integer(decision_local_ns, 'decision local time')
    if not isinstance(clock, ClockScenario) or not isinstance(latency, LatencyScenario):
        return OrderWindow(Verdict('NOT_EVALUABLE', 'explicit clock AND one-way latency scenarios required'), decision_local_ns)
    bounds = clock.at(decision_local_ns, decision_local_ns=decision_local_ns)
    if bounds is None or latency.declared_local_ns > decision_local_ns:
        return OrderWindow(Verdict('NOT_EVALUABLE', 'scenario is future or expired'), decision_local_ns)
    return OrderWindow(Verdict('PASS', 'conditional arrival interval; scalar scheduling uses latest bound',
                               clock.ref + ';' + latency.ref), decision_local_ns,
                       bounds[0] + latency.outbound_lower_ns, bounds[1] + latency.outbound_upper_ns)


@dataclass(frozen=True)
class FeedbackWindow:
    verdict: Verdict
    receive_not_before_local_ns: int | None = None
    available_local_ns: int | None = None

    def visible(self, decision_local_ns):
        integer(decision_local_ns, 'feedback decision time')
        if self.verdict.status != 'PASS':
            return self.verdict
        return Verdict('PASS' if decision_local_ns >= self.available_local_ns else 'NOT_EVALUABLE',
                       'feedback available' if decision_local_ns >= self.available_local_ns else 'DEFER: feedback unavailable',
                       self.verdict.conditional_on)


def feedback_window(execution_exchange_ns, order, *, clock, latency):
    """No fill is applied here. Safely defer until every admitted clock reaches t+rho.

    This is a declared worst-case presentation barrier, not an empirical feedback
    receipt. Publication/ACK processing and downlink are included in the declared
    exchange-domain rho; no REST RTT substitution. Equality is allowed, FIFO is not.
    """
    check = order.require_execution(execution_exchange_ns)
    if check.status != 'PASS':
        return FeedbackWindow(check)
    expected = order_window(order.decision_local_ns, clock=clock, latency=latency)
    if expected != order:
        return FeedbackWindow(Verdict('FAIL', 'feedback scenario/order binding differs'))
    target = execution_exchange_ns + latency.feedback_delay_exchange_ns
    numerator = (target - clock.anchor_exchange_lower_ns) * 1_000_000
    delta = max(0, -(-numerator // (1_000_000 - clock.drift_ppm)))
    receive = clock.anchor_local_ns + delta
    available = receive + latency.feedback_processing_local_ns
    if receive > clock.expires_local_ns or available > clock.expires_local_ns:
        return FeedbackWindow(Verdict('NOT_EVALUABLE', 'feedback outside clock scenario horizon', clock.ref))
    return FeedbackWindow(Verdict('PASS', 'conditional worst-case feedback barrier', expected.verdict.conditional_on), receive, available)


def proposed_projection(local_ns, received_publications):
    """Falsification oracle for review D.2 only. Never used by a source/scheduler."""
    visible = [(r, s) for r, s in received_publications if r <= local_ns]
    return None if not visible else local_ns - min(r - s for r, s in visible)
