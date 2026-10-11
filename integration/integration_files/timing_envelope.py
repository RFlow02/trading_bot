"""Forecasts using native CycleClock. Forecast observations are never evidence."""
from dataclasses import replace
from integration.integration_files.causal_clock import CycleClock, NS_PER_MS
from market_data.market_files.mexc_feed_evidence import ReceiveClock


def timing_envelope(qualification, *, start, publication_delay_ms, routing_budget_ms,
                    feedback_budget_ms, max_step_ms, cadence_ms, cycles, latency, margin_ms):
    if type(cycles) is not int or not 1<=cycles<=100 or type(cadence_ms) is not int or cadence_ms<1:
        raise ValueError('bounded cycle forecast and explicit cadence required')
    if type(margin_ms) is not int or margin_ms<feedback_budget_ms:
        raise ValueError('margin must cover the declared feedback observation budget')
    frontier=qualification.exchange_interval(start.monotonic_before_ns)[0]-publication_delay_ms
    rows=[]
    for index in range(cycles):
        at=start.monotonic_after_ns+(index+1)*cadence_ms*NS_PER_MS
        # Forecast from a fixed original anchor: labelled synthetic, never
        # passed as a real-time sensor observation or used to repair feed times.
        wall=qualification.anchor.wall_ns+at-qualification.anchor.monotonic_before_ns
        decision=ReceiveClock(wall,at,at)
        lower,_=qualification.exchange_interval(at)
        target=min(lower-publication_delay_ms,frontier+max_step_ms)
        clock=CycleClock(qualification=qualification,decision=decision,previous_frontier_ms=frontier,
            target_frontier_ms=target,publication_delay_ms=publication_delay_ms,completeness_ref='FORECAST_ONLY_NOT_AUTHORIZATION',
            routing_budget_ms=routing_budget_ms,feedback_deadline_monotonic_ns=at+feedback_budget_ms*NS_PER_MS,base_latency=latency)
        rows.append(dict(cycle=index,decision_monotonic_ns=at,decision_local_ms=clock.decision_local_ms,
            previous_frontier_ms=frontier,target_frontier_ms=target,compensation_ms=clock.compensation_ms,
            effective_place_ack_ms=clock.effective_latency.place_ack_ms,
            effective_cancel_ms=clock.effective_latency.cancel_effective_ms))
        frontier=target
    def visible(index,kind):
        row=rows[index]
        effect=row['previous_frontier_ms']+row[kind]
        for later in rows[index+1:]:
            if later['target_frontier_ms']>=effect:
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


def trial_risk_config(original, *, pending_new_ms, cancel_pending_ms):
    """Explicit trial-only candidate, preserving every other native rule and latch policy."""
    if any(type(value) is not int or value<1 for value in (pending_new_ms,cancel_pending_ms)):
        raise ValueError('verified positive trial deadlines required')
    return replace(original,pending_new_timeout=replace(original.pending_new_timeout,limit=pending_new_ms),
        cancel_pending_timeout=replace(original.cancel_pending_timeout,limit=cancel_pending_ms))
