"""Independent replay of a committed Clock envelope from rooted timing and original commands."""
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from integration.integration_files.epoch_clock import EpochCycleClock
from integration.integration_files.timing_envelope import _timing_envelope

MS=1_000_000


def replay_forecast(cursor, view, ready, frontier, orders, command_lookup, before):
    p=cursor.policy;t=p['timing'];config=cursor.risk_config
    cycles=min(p['segment_cycles'],p['max_total_cycles']-cursor.cycles)
    env=_timing_envelope(view,start=ready,publication_delay_ms=t['publication_delay_ms'],
        routing_budget_ms=t['routing_budget_ms'],feedback_budget_ms=t['feedback_budget_ms'],
        max_step_ms=t['max_step_ms'],cadence_ms=p['cadence_ms'],cycles=cycles,
        latency=PaperLatencyConfig(**t['latency']),margin_ms=p['cadence_ms']+t['feedback_budget_ms'],
        initial_frontier_ms=frontier,limit=100_000,clock_type=EpochCycleClock,
        first_decision_monotonic_ns=cursor.last_decision.monotonic_before_ns+p['cadence_ms']*MS)
    rows=env['rows'];first=rows[0]
    pending_new=env['pending_new_deadline_candidate_ms'];cancel=env['cancel_pending_deadline_candidate_ms']
    sufficient=bool(pending_new is not None and cancel is not None
        and pending_new<=config['pending_new_timeout']['limit']
        and cancel<=config['cancel_pending_timeout']['limit']
        and first['target_frontier_ms']>first['previous_frontier_ms'])
    checks=[]
    for order in orders:
        for pending,kind,effect,rule_name,latency_name in (
            (order['status']=='PENDING_NEW','PLACE','ORDER_ACK','pending_new_timeout','place_ack_ms'),
            (order['cancel_pending'],'CANCEL','CANCEL_EFFECTIVE','cancel_pending_timeout','cancel_effective_ms')):
            if not pending:continue
            command=command_lookup(kind,order['client_order_id'],before)
            if command is None:raise ValueError('pending command has no original journal provenance')
            start,prepared=command
            scheduled=start['previous_frontier_ms']+start['compensation_ms']+t['latency'][latency_name]
            row=next((r for r in rows if r['target_frontier_ms']>=scheduled),None)
            origin=order['created_at_ms'] if kind=='PLACE' else prepared['decision_processed_at_ms']
            age=None if row is None else row['decision_local_ms']-origin
            rule=config[rule_name]
            fits=bool(rule['enabled'] and rule['limit'] is not None and age is not None and 0<=age<=rule['limit'])
            checks.append(dict(client_order_id=order['client_order_id'],effect=effect,fits=fits,
                observed_cycle=None if row is None else row['cycle'],age_ms=age))
    deadline=rows[-1]['decision_monotonic_ns']+t['feedback_budget_ms']*MS
    total=cursor.local.anchor.monotonic_before_ns+p['max_session_duration_ms']*MS
    reserve=deadline+p['stop_reserve_ms']*MS<=min(view.expires_monotonic_ns,total)
    return dict(sufficient=sufficient and reserve and all(c['fits'] for c in checks),cycles=cycles,frontier_ms=frontier,
        first_target_ms=first['target_frontier_ms'],first_decision_monotonic_ns=first['decision_monotonic_ns'],
        pending_new_candidate_ms=pending_new,cancel_pending_candidate_ms=cancel,pending_effects=checks,
        reserve_fits=reserve,last_feedback_deadline_monotonic_ns=deadline)
