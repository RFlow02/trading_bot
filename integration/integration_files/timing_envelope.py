"""Forecasts using native CycleClock. Forecast observations are never evidence."""
import math
from bisect import bisect_left
from dataclasses import replace
from integration.integration_files.causal_clock import CycleClock, NS_PER_MS
from market_data.market_files.mexc_feed_evidence import ReceiveClock


def timing_envelope(qualification, *, start, publication_delay_ms, routing_budget_ms,
                    feedback_budget_ms, max_step_ms, cadence_ms, cycles, latency, margin_ms,
                    initial_frontier_ms=None, first_decision_delay_ms=None):
    return _timing_envelope(qualification, start=start, publication_delay_ms=publication_delay_ms,
        routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms, max_step_ms=max_step_ms,
        cadence_ms=cadence_ms, cycles=cycles, latency=latency, margin_ms=margin_ms,
        initial_frontier_ms=initial_frontier_ms, first_decision_delay_ms=first_decision_delay_ms, limit=100)


def session_timing_envelope(qualification, *, cycles, **kwargs):
    """FWD forecast v1: exact native geometry for a finite horizon, at most 100,000 slots.

    O(n log n) visibility queries over strictly increasing frontiers replace the
    short forecast's repeated suffix scans. Every slot is qualified, including
    the drain and the last opening; no endpoint-only assumption is necessary.
    This is a synthetic forecast, never a measured clock or an authorization.
    """
    return _timing_envelope(qualification, cycles=cycles, limit=100_000, **kwargs)


def _timing_envelope(qualification, *, start, publication_delay_ms, routing_budget_ms,
                    feedback_budget_ms, max_step_ms, cadence_ms, cycles, latency, margin_ms,
                    initial_frontier_ms=None, first_decision_delay_ms=None, limit, clock_type=CycleClock,
                     first_decision_monotonic_ns=None):
    """initial_frontier_ms: an OWNED Paper frontier (default: the cutoff at start, i.e. no lag).
    first_decision_delay_ms: first forecast decision after start (default: one cadence)."""
    if type(cycles) is not int or not 1<=cycles<=limit or type(cadence_ms) is not int or cadence_ms<1:
        raise ValueError('bounded cycle forecast and explicit cadence required')
    if type(margin_ms) is not int or margin_ms<feedback_budget_ms:
        raise ValueError('margin must cover the declared feedback observation budget')
    frontier=qualification.exchange_interval(start.monotonic_before_ns)[0]-publication_delay_ms
    if initial_frontier_ms is not None:
        if type(initial_frontier_ms) is not int or not 0<=initial_frontier_ms<=frontier:
            raise ValueError('owned frontier must be an integer not beyond the cutoff at start')
        frontier=initial_frontier_ms
    first=cadence_ms if first_decision_delay_ms is None else first_decision_delay_ms
    if type(first) is not int or first<0:
        raise ValueError('explicit nonnegative first decision delay required')
    first_ns = start.monotonic_after_ns + first * NS_PER_MS
    if first_decision_monotonic_ns is not None:
        if type(first_decision_monotonic_ns) is not int or first_decision_monotonic_ns < start.monotonic_after_ns:
            raise ValueError('first decision precedes the original forecast observation')
        first_ns = first_decision_monotonic_ns
    rows=[]
    for index in range(cycles):
        at=first_ns+index*cadence_ms*NS_PER_MS
        # Forecast from a fixed original anchor: labelled synthetic, never
        # passed as a real-time sensor observation or used to repair feed times.
        wall=qualification.anchor.wall_ns+at-qualification.anchor.monotonic_before_ns
        decision=ReceiveClock(wall,at,at)
        lower,_=qualification.exchange_interval(at)
        target=min(lower-publication_delay_ms,frontier+max_step_ms)
        clock=clock_type(qualification=qualification,decision=decision,previous_frontier_ms=frontier,
            target_frontier_ms=target,publication_delay_ms=publication_delay_ms,completeness_ref='FORECAST_ONLY_NOT_AUTHORIZATION',
            routing_budget_ms=routing_budget_ms,feedback_deadline_monotonic_ns=at+feedback_budget_ms*NS_PER_MS,base_latency=latency)
        rows.append(dict(cycle=index,decision_monotonic_ns=at,decision_local_ms=clock.decision_local_ms,
            previous_frontier_ms=frontier,target_frontier_ms=target,compensation_ms=clock.compensation_ms,
            effective_place_ack_ms=clock.effective_latency.place_ack_ms,
            effective_cancel_ms=clock.effective_latency.cancel_effective_ms))
        frontier=target
    targets = [row['target_frontier_ms'] for row in rows]
    def visible(index,kind):
        row=rows[index]
        effect=row['previous_frontier_ms']+row[kind]
        found = bisect_left(targets, effect, lo=index+1)
        if found < cycles:
            later = rows[found]
            return dict(observed_cycle=later['cycle'],cycles_after_route=later['cycle']-index,
                decision_age_ms=later['decision_local_ms']-row['decision_local_ms'],scheduled_exchange_ms=effect)
        return None
    for index,row in enumerate(rows):
        row['ack']=visible(index,'effective_place_ack_ms')
        row['cancel']=visible(index,'effective_cancel_ms')
    for row in rows:
        next_decision=row['ack']['observed_cycle']+1 if row['ack'] else cycles
        row['round_trip_confirmation']=rows[next_decision]['cancel'] if next_decision<cycles else None
    ack=rows[0]['ack']
    # ACK is applied during feedback, after that cycle's decision. A CANCEL
    # based on it can first be routed at the NEXT decision.
    cancel_route=ack['observed_cycle']+1 if ack else None
    confirmation=rows[cancel_route]['cancel'] if cancel_route is not None and cancel_route<len(rows) else None
    complete=bool(ack and confirmation)
    ack_ages=[r['ack']['decision_age_ms'] for r in rows if r['ack']]
    cancel_ages=[r['cancel']['decision_age_ms'] for r in rows if r['cancel']]
    # Tail routes whose effects are outside the forecast are prohibited for a
    # finite candidate; report them instead of extrapolating the frontier.
    return dict(synthetic_forecast=True,cycles=cycles,cadence_ms=cadence_ms,rows=rows,
        lifecycle_complete_within_forecast=complete,
        minimum_place_ack_cancel_confirmation_cycles=confirmation['observed_cycle']+1 if confirmation else None,
        first_cancel_decision_cycle=cancel_route,
        latest_route_cycle_with_visible_ack=max((r['cycle'] for r in rows if r['ack']),default=None),
        latest_route_cycle_with_visible_cancel=max((r['cycle'] for r in rows if r['cancel']),default=None),
        latest_place_cycle_with_visible_round_trip=max((r['cycle'] for r in rows if r['round_trip_confirmation']),default=None),
        pending_new_deadline_candidate_ms=max(ack_ages)+margin_ms if ack_ages else None,
        cancel_pending_deadline_candidate_ms=max(cancel_ages)+margin_ms if cancel_ages else None,
        margin_ms=margin_ms,unobserved_tail_routes=sum(r['ack'] is None or r['cancel'] is None for r in rows),
        horizon_is_not_a_runtime_bound=True)


def _binomial_cdf(failures, trials, probability):
    if probability <= 0:
        return 1.0
    if probability >= 1:
        return 0.0 if failures < trials else 1.0
    log_p, log_q = math.log(probability), math.log1p(-probability)
    return min(1.0, sum(math.exp(math.lgamma(trials + 1) - math.lgamma(k + 1) - math.lgamma(trials - k + 1)
                                 + k * log_p + (trials - k) * log_q) for k in range(failures + 1)))


def exceedance_upper_bound(exceedances, samples, confidence):
    """One-sided Clopper-Pearson upper bound of a per-cycle exceedance probability."""
    if not 0 <= exceedances <= samples or samples < 1 or not 0 < confidence < 1:
        raise ValueError('valid binomial evidence required')
    if exceedances == samples:
        return 1.0
    low, high = exceedances / samples, 1.0
    for _ in range(100):
        middle = (low + high) / 2
        if _binomial_cdf(exceedances, samples, middle) > 1 - confidence:
            low = middle
        else:
            high = middle
    return high


def derive_budget(samples_ms, *, cycles_per_trial, max_trial_stop_probability, confidence=0.95):
    """Smallest integer budget whose measured exceedances keep P(any fail-closed stop in a trial) bounded.

    Rule: with e samples above budget b out of n, the Clopper-Pearson upper bound
    p_u at the given confidence must satisfy 1-(1-p_u)^cycles <= target. Assumes
    the samples represent the trial's conditions (stationarity is not proven).
    Returns None with the evidence needed when even the largest sample fails.
    """
    rows = sorted(samples_ms)
    if not rows or type(cycles_per_trial) is not int or cycles_per_trial < 1 or not 0 < max_trial_stop_probability < 1:
        raise ValueError('samples, positive cycles and a stop probability target are required')
    per_cycle = 1 - (1 - max_trial_stop_probability) ** (1 / cycles_per_trial)
    zero_failure_samples = math.ceil(math.log(1 - confidence) / math.log(1 - per_cycle))
    for budget in sorted({math.ceil(value) for value in rows}):
        exceedances = sum(value > budget for value in rows)
        bound = exceedance_upper_bound(exceedances, len(rows), confidence)
        if 1 - (1 - bound) ** cycles_per_trial <= max_trial_stop_probability:
            return dict(budget_ms=budget, exceedances=exceedances, samples=len(rows), per_cycle_upper_bound=bound,
                        trial_stop_upper_bound=1 - (1 - bound) ** cycles_per_trial, confidence=confidence,
                        cycles_per_trial=cycles_per_trial, max_trial_stop_probability=max_trial_stop_probability)
    return dict(budget_ms=None, samples=len(rows), required_zero_failure_samples=zero_failure_samples,
                cycles_per_trial=cycles_per_trial, max_trial_stop_probability=max_trial_stop_probability, confidence=confidence)


def commit_tail_budget(commit_samples_ms, *, commits_per_cycle, cycles_per_trial, cpu_ms,
                       max_trial_stop_probability, confidence=0.95):
    """Budget = cpu_ms + smallest per-COMMIT threshold whose tail keeps P(stop per trial) bounded.

    Each of commits_per_cycle*cycles_per_trial durable COMMITs may exceed the
    threshold; the Clopper-Pearson upper bound of that per-COMMIT probability
    must keep 1-(1-p_u)^commits <= target. cpu_ms is the measured cycle cost
    with ordinary COMMITs (for example a p99), so the model allows one slow COMMIT
    per cycle. Independence and stationarity of storage latency are assumptions.
    """
    rows = sorted(commit_samples_ms)
    if not rows or any(type(value) is not int or value < 1 for value in (commits_per_cycle, cycles_per_trial)):
        raise ValueError('commit samples and positive commit/cycle counts required')
    commits = commits_per_cycle * cycles_per_trial
    for threshold in sorted({math.ceil(value) for value in rows}):
        exceedances = sum(value > threshold for value in rows)
        bound = exceedance_upper_bound(exceedances, len(rows), confidence)
        if 1 - (1 - bound) ** commits <= max_trial_stop_probability:
            return dict(budget_ms=math.ceil(cpu_ms) + threshold, commit_threshold_ms=threshold, exceedances=exceedances,
                        commit_samples=len(rows), per_commit_upper_bound=bound, commits_per_trial=commits,
                        trial_stop_upper_bound=1 - (1 - bound) ** commits, cpu_ms=cpu_ms, confidence=confidence)
    per_commit = 1 - (1 - max_trial_stop_probability) ** (1 / commits)
    return dict(budget_ms=None, commit_samples=len(rows), commits_per_trial=commits, confidence=confidence,
                required_zero_failure_samples=math.ceil(math.log(1 - confidence) / math.log(1 - per_commit)))


def opening_plan(envelope):
    """Largest opening window whose last PLACE still has a forecast round trip, plus the forecast drain end."""
    place = envelope['latest_place_cycle_with_visible_round_trip']
    if place is None:
        return dict(max_opening_cycles=0, forecast_drain_end_cycle=None)
    trip = envelope['rows'][place]['round_trip_confirmation']
    return dict(max_opening_cycles=place + 1, forecast_drain_end_cycle=trip['observed_cycle'],
                forecast_cycles_total=trip['observed_cycle'] + 1)


def trial_risk_config(original, *, pending_new_ms, cancel_pending_ms):
    """Explicit trial-only candidate, preserving every other native rule and latch policy."""
    if any(type(value) is not int or value<1 for value in (pending_new_ms,cancel_pending_ms)):
        raise ValueError('verified positive trial deadlines required')
    return replace(original,pending_new_timeout=replace(original.pending_new_timeout,limit=pending_new_ms),
        cancel_pending_timeout=replace(original.cancel_pending_timeout,limit=cancel_pending_ms))
