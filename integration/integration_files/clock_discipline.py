"""Read-only local Clock discipline; no time correction or exchange authority.

Local drift is an explicit assumption independent of server/event drift.
Original brackets are compared with outward integer bounds. The frequency
estimate is diagnostic only. A candidate never replaces an owned CycleClock.
"""
from collections import deque
from dataclasses import asdict
from fractions import Fraction

from market_data.market_files.mexc_feed_evidence import ReceiveClock, clock_anomalies

PPM = 1_000_000


def local_anomalies(previous, current, *, jitter_ns, drift_ppm):
    if type(drift_ppm) is not int or not 0 <= drift_ppm < PPM:
        raise ValueError('explicit local frequency bound required')
    if type(jitter_ns) is not int or jitter_ns < 0:
        raise ValueError('explicit local jitter bound required')
    if type(previous) is not ReceiveClock or type(current) is not ReceiveClock:
        raise ValueError('original local observations required')
    previous.__post_init__(); current.__post_init__()
    if previous == current:
        return ()
    elapsed = max(0, current.monotonic_after_ns - previous.monotonic_before_ns)
    bound = jitter_ns + (elapsed * drift_ppm + PPM - 1) // PPM
    return clock_anomalies(previous, current, tolerance_ns=bound)


class ClockDiscipline:
    """Bounded diagnostic monitor, terminal on invalid observations.

    Checks adjacent samples, original anchor and retained regime observations.
    No reanchor, offset subtraction, clock writes, frontier or qualification swap.
    """
    def __init__(self, qualification):
        if qualification.local_drift_ppm is None:
            raise ValueError('adaptive monitoring requires an explicit local drift bound')
        self.qualification = qualification
        self.previous = qualification.anchor
        self.regimes = deque([qualification.anchor], maxlen=128)
        self.failed = False
        self.count = 0
        self.max_adjacent_residual_ns = 0
        self.bucket_ns = max(1, qualification.wall_monotonic_tolerance_ns * PPM // max(1, qualification.local_drift_ppm))

    def observe(self, current):
        if self.failed:
            raise ValueError('CLOCK_DISCIPLINE_ALREADY_FAILED')
        q = self.qualification
        try:
            for reference in (q.anchor, self.previous, *self.regimes):
                if q.local_anomalies(reference, current):
                    raise ValueError('CLOCK_DISCIPLINE_LOCAL_DISCONTINUITY_OR_DRIFT')
            interval = q.exchange_interval(current.monotonic_after_ns)
            dw = current.wall_ns - self.previous.wall_ns
            lo = dw - (current.monotonic_after_ns - self.previous.monotonic_before_ns)
            hi = dw - (current.monotonic_before_ns - self.previous.monotonic_after_ns)
            residual = max(0, lo, -hi)
            self.max_adjacent_residual_ns = max(self.max_adjacent_residual_ns, residual)
            elapsed = current.monotonic_before_ns - q.anchor.monotonic_before_ns
            disagreement = current.wall_ns - q.anchor.wall_ns - elapsed
            rate = Fraction(disagreement * PPM, elapsed) if elapsed else Fraction(0)
            self.previous = current
            if current.monotonic_before_ns - self.regimes[-1].monotonic_after_ns >= self.bucket_ns:
                self.regimes.append(current)
            self.count += 1
            return dict(original=asdict(current), elapsed_ns=elapsed, disagreement_ns=disagreement,
                frequency_estimate_ppm=dict(numerator=rate.numerator, denominator=rate.denominator),
                exchange_interval_ms=list(interval), authoritative_local_drift_ppm=q.local_drift_ppm,
                retained_regime_observations=len(self.regimes), corrected=False)
        except BaseException:
            self.failed = True
            raise

    def renewal_status(self, current, *, procedure_ns, guard_ns, exchange_width_limit_ms, reaction_ns=0):
        if self.failed:
            raise ValueError('CLOCK_DISCIPLINE_ALREADY_FAILED')
        if type(current) is not ReceiveClock or current != self.previous:
            self.failed=True
            raise ValueError('CLOCK_RENEWAL_REQUIRES_CHECKED_ORIGINAL_OBSERVATION')
        if any(type(v) is not int or v < 0 for v in (procedure_ns, guard_ns, exchange_width_limit_ms, reaction_ns)):
            raise ValueError('explicit nonnegative renewal bounds required')
        q = self.qualification
        lo, hi = q.exchange_interval(current.monotonic_after_ns)
        remaining = q.expires_monotonic_ns - current.monotonic_after_ns
        width_margin_ns = (exchange_width_limit_ms - (hi - lo)) * PPM
        width_horizon = width_margin_ns * PPM // (2 * q.drift_ppm) if q.drift_ppm else remaining
        skew_margin_ns = (exchange_width_limit_ms // 2) * PPM - max(abs(lo * PPM - current.wall_ns), abs(hi * PPM - current.wall_ns))
        skew_rate_ppm = q.drift_ppm + q.local_drift_ppm
        skew_horizon = skew_margin_ns * PPM // skew_rate_ppm if skew_rate_ppm else remaining
        displacement = abs(current.wall_ns - q.anchor.wall_ns - (current.monotonic_before_ns - q.anchor.monotonic_before_ns))
        local_limit = q.wall_monotonic_tolerance_ns + ((q.expires_monotonic_ns - q.anchor.monotonic_before_ns) * q.local_drift_ppm + PPM - 1) // PPM
        local_margin = local_limit - displacement
        local_horizon = local_margin * PPM // q.local_drift_ppm if q.local_drift_ppm else remaining
        safe_horizon = min(remaining, width_horizon, skew_horizon, local_horizon)
        safety = 2 * q.wall_monotonic_tolerance_ns + self.max_adjacent_residual_ns
        lead = procedure_ns + guard_ns + safety + reaction_ns
        action = 'CONTINUE'
        if safe_horizon <= procedure_ns + guard_ns:
            self.failed = True
            raise ValueError('CLOCK_RENEWAL_INSUFFICIENT_SAFE_MARGIN')
        if safe_horizon <= lead:
            action = 'ACQUIRE_CANDIDATE'
        return dict(action=action, remaining_ns=remaining, exchange_width_margin_ns=width_margin_ns,
            exchange_skew_margin_ns=skew_margin_ns, exchange_local_combined_rate_ppm=skew_rate_ppm,
            local_margin_ns=local_margin, safe_horizon_ns=safe_horizon, lead_ns=lead,
            procedure_ns=procedure_ns, guard_ns=guard_ns, reaction_ns=reaction_ns, observed_jitter_margin_ns=safety,
            authority_changed=False)
