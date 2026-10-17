"""Conditional Clock arithmetic and the two timing gates of one Paper cycle.

ClockSample and ReceiveClock are original observations, not qualified bounds.
The owning Recovery session must construct this object from an approved profile;
a qualification_ref is metadata, never operational authorization. No sampler,
P, skew, drift, expiry or wall tolerance is inferred from feed percentiles.
This module neither acquires a feed nor advances Paper or journals a cycle.
"""

from dataclasses import dataclass
from typing import Literal

from market_data.market_files.mexc_feed_evidence import (
    ReceiveClock, clock_anomalies, sample_receive_clock,
)
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from replay.replay_files.raw_market_models import ClockSample


NS_PER_MS = 1_000_000


def _integer(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be an explicit non-negative integer")


def _reference(value, name):
    if type(value) is not str or not value.strip() or len(value) > 128:
        raise ValueError(f"explicit {name} is required")


@dataclass(frozen=True)
class ClockQualification:
    """Immutable assumptions of one short trial, not a MEXC guarantee.

    server time is assumed generated inside the request/response interval;
    quantization, server/event-domain skew and drift must be accepted explicitly.
    local_drift_ppm, when explicitly supplied, bounds wall/monotonic frequency
    independently of exchange drift; None preserves the legacy fixed-jitter guard.
    The fixed anchor defines projected local OMS milliseconds. Original wall
    observations remain visible and regressions are never corrected away.
    """

    sample: ClockSample
    anchor: ReceiveClock
    expires_monotonic_ns: int
    quantization_ms: int
    server_event_skew_ms: int
    drift_ppm: int
    wall_monotonic_tolerance_ns: int
    qualification_ref: str
    local_drift_ppm: int | None = None

    def __post_init__(self):
        if type(self.sample) is not ClockSample or type(self.anchor) is not ReceiveClock:
            raise ValueError("original ClockSample and ReceiveClock are required")
        self.sample.__post_init__()
        self.anchor.__post_init__()
        for name in ("expires_monotonic_ns", "quantization_ms", "server_event_skew_ms",
                     "drift_ppm", "wall_monotonic_tolerance_ns"):
            _integer(getattr(self, name), name)
        _reference(self.qualification_ref, "qualification reference")
        if self.local_drift_ppm is not None and (type(self.local_drift_ppm) is not int or not 0 <= self.local_drift_ppm < NS_PER_MS):
            raise ValueError("explicit local drift bound must be below one million ppm")
        if self.drift_ppm >= NS_PER_MS:
            raise ValueError("drift must be less than one million ppm")
        if self.sample.response_received_wall_clock_ms < self.sample.request_started_wall_clock_ms:
            raise ValueError("clock sample wall regression")
        if not (self.sample.response_received_monotonic_ns <= self.anchor.monotonic_before_ns
                <= self.anchor.monotonic_after_ns <= self.expires_monotonic_ns):
            raise ValueError("anchor or expiry is outside the qualification interval")

    def local_anomalies(self, previous, current):
        if self.local_drift_ppm is None:
            return clock_anomalies(previous, current, tolerance_ns=self.wall_monotonic_tolerance_ns)
        from integration.integration_files.clock_discipline import local_anomalies
        return local_anomalies(previous, current, jitter_ns=self.wall_monotonic_tolerance_ns, drift_ppm=self.local_drift_ppm)

    def exchange_interval(self, monotonic_ns):
        """Outward integer-ms bounds; no RTT/2 or one-way latency estimate."""
        _integer(monotonic_ns, "monotonic timestamp")
        sample = self.sample
        if not sample.response_received_monotonic_ns <= monotonic_ns <= self.expires_monotonic_ns:
            raise ValueError("Clock qualification is unavailable or expired")
        denominator = NS_PER_MS * NS_PER_MS
        uncertainty = self.quantization_ms + self.server_event_skew_ms
        lower = ((sample.server_timestamp_ms - uncertainty) * denominator
                 + (NS_PER_MS - self.drift_ppm)
                 * (monotonic_ns - sample.response_received_monotonic_ns))
        upper = ((sample.server_timestamp_ms + uncertainty) * denominator
                 + (NS_PER_MS + self.drift_ppm)
                 * (monotonic_ns - sample.request_started_monotonic_ns))
        return lower // denominator, -(-upper // denominator)

    def local_ms(self, observation):
        if type(observation) is not ReceiveClock:
            raise ValueError("local time requires an original ReceiveClock")
        if observation.monotonic_before_ns < self.anchor.monotonic_after_ns:
            raise ValueError("observation precedes the fixed local anchor")
        return (self.anchor.wall_ns + observation.monotonic_before_ns
                - self.anchor.monotonic_before_ns) // NS_PER_MS


class _CycleClockCore:
    """Shared, unchanged CycleClock arithmetic and gates (structure only).

    Concrete clocks admit exactly one qualification type: CycleClock the legacy
    ClockQualification, epoch_clock.EpochCycleClock the opt-in multi-epoch view.
    Neither is a subtype of the other; owners gate on the exact concrete type.
    """

    _QUALIFICATION = None

    def __init__(self, *, qualification, decision, previous_frontier_ms,
                 target_frontier_ms, publication_delay_ms, completeness_ref,
                 routing_budget_ms, feedback_deadline_monotonic_ns, base_latency,
                 clock_sampler=sample_receive_clock):
        if type(qualification) is not self._QUALIFICATION or type(decision) is not ReceiveClock:
            raise ValueError("qualified Clock and original decision observation are required")
        for value, name in ((previous_frontier_ms, "previous frontier"),
                            (target_frontier_ms, "target frontier"),
                            (publication_delay_ms, "conditional publication delay"),
                            (routing_budget_ms, "routing budget"),
                            (feedback_deadline_monotonic_ns, "feedback deadline")):
            _integer(value, name)
        _reference(completeness_ref, "completeness assumption")
        if type(base_latency) is not PaperLatencyConfig or not callable(clock_sampler):
            raise ValueError("explicit base latency and Clock sampler are required")
        base_latency.__post_init__()
        decision.__post_init__()
        if qualification.local_anomalies(qualification.anchor, decision):
            raise ValueError("decision Clock regression or wall/monotonic disagreement")
        lower, _ = qualification.exchange_interval(decision.monotonic_before_ns)
        if not previous_frontier_ms < target_frontier_ms <= lower - publication_delay_ms:
            raise ValueError("frontier must advance within the conditional completeness cutoff")
        self._routing_budget_ms = routing_budget_ms
        route_deadline = decision.monotonic_before_ns + routing_budget_ms * NS_PER_MS
        if decision.monotonic_after_ns > route_deadline or feedback_deadline_monotonic_ns < route_deadline:
            raise ValueError("invalid routing or feedback deadline")
        _, routing_upper = qualification.exchange_interval(route_deadline)
        qualification.exchange_interval(feedback_deadline_monotonic_ns)
        self._qualification, self._decision, self._previous = qualification, decision, decision
        self._frontier, self._target = previous_frontier_ms, target_frontier_ms
        self._route_deadline, self._feedback_deadline = route_deadline, feedback_deadline_monotonic_ns
        self._publication_delay, self._completeness_ref = publication_delay_ms, completeness_ref
        self._sampler, self._failed = clock_sampler, False
        self._route_ready = self._route_end = self._feedback = None
        self._compensation_ms = max(0, routing_upper - previous_frontier_ms)
        self._effective_latency = PaperLatencyConfig(*(
            getattr(base_latency, name) + self._compensation_ms for name in
            ("place_arrival_ms", "place_ack_ms", "cancel_arrival_ms", "cancel_effective_ms")))

    @property
    def decision_local_ms(self):
        return self._qualification.local_ms(self._decision)

    @property
    def compensation_ms(self):
        return self._compensation_ms

    @property
    def effective_latency(self):
        return self._effective_latency

    @property
    def route_end(self):
        return self._route_end

    @property
    def feedback_observation(self):
        return self._feedback

    @staticmethod
    def _observation_payload(observation):
        return dict(wall_ns=observation.wall_ns, monotonic_before_ns=observation.monotonic_before_ns,
                    monotonic_after_ns=observation.monotonic_after_ns)

    def start_evidence(self):
        """Plain JSON data describing the declared cycle, for the START journal record.

        Original observations and explicit assumptions only; the observed feedback
        time cannot exist yet and is never declared here.
        """
        self._require(True, "")
        return dict(
            decision_clock=self._observation_payload(self._decision),
            previous_frontier_ms=self._frontier, target_exchange_ms=self._target,
            routing_budget_ms=self._routing_budget_ms,
            feedback_deadline_monotonic_ns=self._feedback_deadline,
            compensation_ms=self._compensation_ms, publication_delay_ms=self._publication_delay,
            qualification_ref=self._qualification.qualification_ref,
            completeness_ref=self._completeness_ref)

    def feedback_evidence(self):
        """Observed feedback time and the three original boundary observations.

        Available only after the feedback observation; never a deadline.
        """
        self._require(self._feedback is not None, "feedback has not been observed")
        return dict(feedback_processed_at_ms=self._qualification.local_ms(self._feedback),
                    clock=dict(route_ready=self._observation_payload(self._route_ready),
                               route_end=self._observation_payload(self._route_end),
                               feedback=self._observation_payload(self._feedback)))

    def _require(self, condition, message):
        if self._failed:
            raise ValueError("cycle Clock already invalidated")
        if not condition:
            self._failed = True
            raise ValueError(message)

    def _observe(self, deadline):
        self._require(True, "")
        try:
            observation = self._sampler()
            self._require(type(observation) is ReceiveClock, "original Clock observation required")
            observation.__post_init__()
            anomalies = self._qualification.local_anomalies(self._previous, observation)
            self._require(not anomalies, "Clock regression or wall/monotonic disagreement")
            if self._qualification.local_drift_ppm is not None:
                self._require(not self._qualification.local_anomalies(self._qualification.anchor, observation),
                              "Clock long-horizon drift exceeded")
            self._qualification.exchange_interval(observation.monotonic_after_ns)
            self._require(observation.monotonic_after_ns <= deadline, "cycle timing budget exceeded")
            self._previous = observation
            return observation
        except BaseException:
            self._failed = True
            raise

    def bind_cycle(self, decision_ms, paper_frontier_ms, target_ms, latency):
        self._require(type(decision_ms) is int and decision_ms == self.decision_local_ms
                      and type(paper_frontier_ms) is int and paper_frontier_ms == self._frontier
                      and type(target_ms) is int and target_ms == self._target
                      and type(latency) is PaperLatencyConfig and latency == self._effective_latency,
                      "Clock context differs from the execution cycle")

    def require_available(self, received, available):
        self._require(type(received) is ReceiveClock and type(available) is ReceiveClock,
                      "receive and effective availability observations are required")
        self._require(not self._qualification.local_anomalies(received, available),
                      "receive/availability Clock regression")
        self._require(available.monotonic_after_ns <= self._decision.monotonic_before_ns,
                      "input was not available at decision cutoff")
        self._require(not self._qualification.local_anomalies(available, self._decision),
                      "availability Clock disagrees with decision observation")

    def require_paper_event(self, exchange_ms, received, available) -> Literal["ADMIT", "DEFER"]:
        """Classify new, nonduplicate events; identity/dedup remains in D1.2.

        ADMIT requires availability at this decision and F_previous < t <= F_target.
        DEFER retains ownership in the existing bounded consumer path, never here.
        Recheck against the next actual frontier/cutoff, never backdate admission.
        LATE (t <= F_previous) raises ValueError and terminally invalidates the cycle.
        """
        self._require(type(exchange_ms) is int and exchange_ms >= 0,
                      "invalid exchange event timestamp")
        self._require(exchange_ms > self._frontier, "LATE: new event belongs to a closed frontier")
        self._require(type(received) is ReceiveClock and type(available) is ReceiveClock,
                      "receive and effective availability observations are required")
        self._require(not self._qualification.local_anomalies(received, available),
                      "receive/availability Clock regression")
        if available.monotonic_after_ns > self._decision.monotonic_before_ns:
            # Unavailability is not proof of lateness; overlapping brackets defer too.
            if available.monotonic_before_ns >= self._decision.monotonic_after_ns:
                self._require(not self._qualification.local_anomalies(self._decision, available),
                              "availability Clock disagrees with decision observation")
            return "DEFER"
        self.require_available(received, available)
        return "ADMIT" if exchange_ms <= self._target else "DEFER"

    def pre_route(self):
        self._require(self._route_ready is None, "routing already started")
        self._route_ready = self._observe(self._route_deadline)

    def pre_advance(self, paper_frontier_ms, target_ms):
        self._require(self._route_ready is not None and self._route_end is None
                      and type(paper_frontier_ms) is int and paper_frontier_ms == self._frontier
                      and type(target_ms) is int and target_ms == self._target,
                      "routing evidence or Paper frontier differs")
        self._route_end = self._observe(self._route_deadline)

    def observe_feedback(self):
        self._require(self._route_end is not None and self._feedback is None,
                      "feedback must follow routing and be observed once")
        self._feedback = self._observe(self._feedback_deadline)
        return self._qualification.local_ms(self._feedback)

    def check_completion(self):
        self._require(self._feedback is not None, "feedback has not been observed")
        return self._observe(self._feedback_deadline)


class CycleClock(_CycleClockCore):
    """Timing evidence for one cycle, privately owned by the serial consumer.

    No second LocalTimeGuard, frontier owner, event buffer or session lifecycle.
    The proposed frozen functions consume pre_route/pre_advance/observe_feedback.
    Recovery must check_completion after carry/checkpoint before publication.
    Any rejected evidence invalidates this context; it cannot be reset/retried.
    """

    _QUALIFICATION = ClockQualification


@dataclass(frozen=True)
class MarketEventProvenance:
    """Where a Paper market event came from; evidence only, never an ordering authority.

    time_semantics names what exchange_timestamp_ms is: TRADE_TIME (the public
    trade time) or DEPTH_PUBLICATION_TIME (the diff-depth wrapper sendTime, the
    only exchange time of an aggregated depth/top publication).
    """

    source_id: str
    transport_generation: int
    receipt_sequence: int
    raw_sha256: str
    prefix_sha256: str
    item: str
    time_semantics: str
    original_price: str
    original_quantity: str | None

    def __post_init__(self):
        if self.time_semantics not in ("TRADE_TIME", "DEPTH_PUBLICATION_TIME"):
            raise ValueError("explicit exchange time semantics are required")
        _integer(self.transport_generation, "transport generation")
        _integer(self.receipt_sequence, "receipt sequence")


@dataclass(frozen=True)
class TimedMarketEvent:
    """A Paper market event with its original receive and effective availability observations."""

    event: object
    received: ReceiveClock
    available: ReceiveClock
    provenance: MarketEventProvenance | None = None

    def __post_init__(self):
        if type(self.received) is not ReceiveClock or type(self.available) is not ReceiveClock:
            raise ValueError("original receive and availability observations are required")
        if self.provenance is not None and type(self.provenance) is not MarketEventProvenance:
            raise ValueError("market event provenance must be MarketEventProvenance")
        if not hasattr(self.event, "exchange_timestamp_ms") or not hasattr(self.event, "symbol"):
            raise ValueError("a Paper market event is required")


@dataclass(frozen=True)
class TimedProfile:
    """Explicit assumptions of one owned timed session; never inferred from the feed.

    max_step_ms bounds each frontier advance. expiry_margin_ms is the minimum
    remaining qualification after a cycle's feedback deadline; a cycle that
    cannot keep it is skipped instead of started.
    """

    qualification: ClockQualification
    publication_delay_ms: int
    routing_budget_ms: int
    feedback_budget_ms: int
    max_step_ms: int
    expiry_margin_ms: int
    completeness_ref: str
    clock_sampler: object = sample_receive_clock

    def __post_init__(self):
        if type(self.qualification) is not ClockQualification or not callable(self.clock_sampler):
            raise ValueError("qualified Clock and Clock sampler are required")
        for name in ("publication_delay_ms", "routing_budget_ms", "feedback_budget_ms",
                     "max_step_ms", "expiry_margin_ms"):
            _integer(getattr(self, name), name)
        _reference(self.completeness_ref, "completeness assumption")
        if self.max_step_ms < 1 or self.feedback_budget_ms < self.routing_budget_ms:
            raise ValueError("invalid step or feedback budget")
