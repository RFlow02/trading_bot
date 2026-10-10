"""Three native Health adapters for the existing timed Recovery owner.

Explicit limits are conditional trial inputs, not measured guarantees. No
callback authority, cached reconciliation, queue, polling or extra owner.
"""
from dataclasses import dataclass

from market_data.market_files.mexc_causal_driver import BookHealthEvidence
from market_data.market_files.mexc_feed_evidence import FeedEvidenceError, ReceiveClock, clock_anomalies
from risk.risk_files.risk_models import HealthInputs, HealthSignal, HealthState

NS_PER_MS = 1_000_000


@dataclass(frozen=True)
class TimedHealthPolicy:
    max_feed_age_ms: int
    max_exchange_skew_ms: int

    def __post_init__(self):
        for value in (self.max_feed_age_ms, self.max_exchange_skew_ms):
            if type(value) is not int or value < 0:
                raise ValueError("explicit nonnegative native Health limits required")


def signal(state, cause):
    return HealthSignal(state, cause)


def clock_health(qualification, decision, policy):
    if policy is None:
        return signal(HealthState.UNAVAILABLE, "CLOCK_HEALTH_LIMIT_NOT_QUALIFIED")
    if clock_anomalies(qualification.anchor, decision, tolerance_ns=qualification.wall_monotonic_tolerance_ns):
        return signal(HealthState.BAD, "CLOCK_OBSERVATION_INCOHERENT")
    try:
        lower = qualification.exchange_interval(decision.monotonic_before_ns)[0]
        upper = qualification.exchange_interval(decision.monotonic_after_ns)[1]
    except ValueError:
        return signal(HealthState.UNAVAILABLE, "CLOCK_QUALIFICATION_EXPIRED")
    # The complete conditional interval must fit the limit. Compare with the
    # actual observed wall bracket, not Paper time or merely anchor projection.
    skew = max(abs(lower * NS_PER_MS - decision.wall_ns), abs(upper * NS_PER_MS - decision.wall_ns))
    if skew > policy.max_exchange_skew_ms * NS_PER_MS:
        return signal(HealthState.BAD, "EXCHANGE_CLOCK_SKEW_OUTSIDE_LIMIT")
    return signal(HealthState.OK, "QUALIFIED_CLOCK_INTERVAL_WITHIN_LIMIT")


def stream_health(source, market, qualification, decision, policy):
    if source is None:
        return signal(HealthState.UNAVAILABLE, "FEED_SOURCE_MISSING")
    if policy is None:
        return signal(HealthState.UNAVAILABLE, "FEED_FRESHNESS_LIMIT_NOT_QUALIFIED")
    try:
        evidence = source.health_book()
    except FeedEvidenceError as error:
        if str(error) == "HEALTH_OBSERVATION_SUPERSEDED":
            return signal(HealthState.UNAVAILABLE, "BOOK_OBSERVATION_SUPERSEDED")
        return signal(HealthState.BAD, "FEED_SOURCE_INVALID")
    if type(evidence) is not BookHealthEvidence:
        return signal(HealthState.UNAVAILABLE, "BOOK_EVIDENCE_MISSING")
    frame, receipt = evidence.frame, evidence.frame.receipt
    if (market.symbol != "ETH/USDT" or receipt.source_id != source.frame_buffer.source_id
            or receipt.provenance != "CCXT_SHARED_CLIENT" or receipt.transport_generation != source.frame_buffer.generation
            or evidence.client is not source._capture_client or evidence.connection is not source._capture_connection
            or evidence.client is None or evidence.connection is None):
        return signal(HealthState.BAD, "FEED_BINDING_DIFFERS")
    if frame.book_state != "ACTIVE" or frame.disposition != "APPLIED" or not evidence.transport_open:
        return signal(HealthState.UNAVAILABLE, "BOOK_NOT_QUALIFIED")
    available = frame.available_at
    if clock_anomalies(receipt.clock, available, tolerance_ns=qualification.wall_monotonic_tolerance_ns):
        return signal(HealthState.BAD, "FEED_CLOCK_INCOHERENT")
    if available.monotonic_after_ns > decision.monotonic_before_ns:
        return signal(HealthState.UNAVAILABLE, "FEED_NOT_AVAILABLE_AT_CUTOFF")
    if clock_anomalies(available, decision, tolerance_ns=qualification.wall_monotonic_tolerance_ns):
        return signal(HealthState.BAD, "FEED_CLOCK_INCOHERENT")
    # Receive age includes decoding/application delay: publication alone cannot
    # make an old book fresh. A retained immutable top must match this snapshot.
    if decision.monotonic_after_ns - receipt.clock.monotonic_before_ns > policy.max_feed_age_ms * NS_PER_MS:
        return signal(HealthState.BAD, "FEED_OBSERVATION_STALE")
    if evidence.top != (market.best_bid, market.best_ask, market.bid_quantity, market.ask_quantity):
        return signal(HealthState.BAD, "MARKET_BOOK_OBSERVATION_DIFFERS")
    return signal(HealthState.OK, "CURRENT_SHARED_FEED_BOOK_VERIFIED")


def compose_health(stream, reconciliation, reconciled_at, clock, qualification, decision):
    # Reconciliation is recomputed in the current owner/cycle, and stamped only
    # after its checks. No unavailable observation can be used retrospectively.
    if (type(reconciled_at) is not ReceiveClock
            or reconciled_at.monotonic_after_ns > decision.monotonic_before_ns
            or clock_anomalies(qualification.anchor, reconciled_at, tolerance_ns=qualification.wall_monotonic_tolerance_ns)
            or clock_anomalies(reconciled_at, decision, tolerance_ns=qualification.wall_monotonic_tolerance_ns)):
        reconciliation = signal(HealthState.UNAVAILABLE, "RECONCILIATION_NOT_AVAILABLE_AT_CUTOFF")
    return HealthInputs(stream, reconciliation, clock)
