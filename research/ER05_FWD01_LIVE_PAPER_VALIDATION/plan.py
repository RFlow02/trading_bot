"""Build a draft FWD plan offline from the hashed E3B-4 policy and declared Q0.

No network, consent, clock qualification or session is created by this module.
The timing deviation is a versioned scenario derived from the whole declared
horizon. A fresh native preflight must recheck the actual Q0 and owned frontier.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from integration.integration_files.causal_clock import ClockQualification
from integration.integration_files.timing_envelope import session_timing_envelope, trial_risk_config
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.supervised_trial import TrialTiming
from replay.replay_files.raw_market_models import ClockSample
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config, owner_constraints
from research.run_mexc_supervised_paper import validate_paper_plan

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def build_plan(q0_summary, market_metadata, *, duration_s=1800):
    if type(duration_s) is not int or not 1 <= duration_s <= 2700:
        raise ValueError('finite FWD session of at most 2700 seconds required')
    forward = json.loads((HERE / 'PROTOCOL.json').read_bytes())
    policy_path = REPO / forward['references']['e3b4_protocol']['path']
    raw = policy_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != forward['references']['e3b4_protocol']['sha256']:
        raise ValueError('frozen E3B-4 protocol hash differs')
    historical = json.loads(raw)
    policy = historical['policy']
    plan = json.loads((REPO / 'docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json').read_bytes())
    instrument, execution = owner_constraints(market_metadata)
    timing = plan['trial']
    timing.update(cadence_ms=1000, max_step_ms=1250, opening_cycles=duration_s,
        opening_deadline_ms=duration_s*1000, max_trial_cycles=duration_s+20, loop_guard_ms=250)
    declaration = q0_summary['supervised_diagnostics']['local_discipline_declaration']
    # Conservative shape only: the real Q0 will be obtained and checked separately.
    horizon_ms = plan['bootstrap_seconds']*1000 + TrialTiming(**timing).required_q0_ms()
    anchor = ReceiveClock(**declaration['anchor'])
    qualification = ClockQualification(ClockSample(**declaration['sample']), anchor,
        anchor.monotonic_after_ns + horizon_ms*1_000_000,
        declaration['quantization_ms'], declaration['server_event_skew_ms'], declaration['drift_ppm'],
        declaration['wall_monotonic_tolerance_ns'], 'FWD_TIMING_V1_DECLARED_SHAPE_NOT_LIVE_QUALIFICATION',
        declaration['local_drift_ppm'])
    at = anchor.monotonic_after_ns + plan['bootstrap_seconds']*1_000_000_000
    start = ReceiveClock(anchor.wall_ns+at-anchor.monotonic_before_ns, at, at)
    # E3B-4 outbound 150 ms; cancel effect 150+50 ms, directly from T1000.
    h = historical['timing_scenarios']['T1000']
    outbound = h['outbound_ns']//1_000_000
    latency = PaperLatencyConfig(outbound, outbound, outbound,
                                outbound+h['cancel_effective_delay_ns']//1_000_000)
    env = session_timing_envelope(qualification, start=start, publication_delay_ms=timing['publication_delay_ms'],
        routing_budget_ms=timing['routing_budget_ms'], feedback_budget_ms=timing['feedback_budget_ms'],
        max_step_ms=timing['max_step_ms'], cadence_ms=timing['cadence_ms'], cycles=timing['max_trial_cycles'],
        latency=latency, margin_ms=timing['cadence_ms']+timing['feedback_budget_ms'])
    last = env['rows'][timing['opening_cycles']-1]['round_trip_confirmation']
    if last is None or env['pending_new_deadline_candidate_ms'] is None or env['cancel_pending_deadline_candidate_ms'] is None:
        raise ValueError('declared horizon cannot qualify the final opening and drain')
    pending = max(3000, env['pending_new_deadline_candidate_ms'])
    cancel = max(3000, env['cancel_pending_deadline_candidate_ms'])
    timing.update(pending_new_timeout_ms=pending, cancel_pending_timeout_ms=cancel)
    plan['risk_config'] = codec.config_payload(trial_risk_config(risk_config(), pending_new_ms=pending, cancel_pending_ms=cancel))
    plan['owner_inputs'].update(quote_config=policy['quote'], inventory_config=policy['inventory'],
        base_quantity=policy['capital']['base'], quote_quantity=policy['capital']['quote'],
        fee_schedule={k: historical['fee_scenarios']['F0000'][k] for k in ('maker_rate', 'taker_rate')},
        place_arrival_policy=policy['place_arrival_policy'], incremental_recovery=True,
        latency_config=asdict(latency), instrument_constraints=asdict(instrument),
        execution_constraints=dict(amount_step=execution.amount_step, minimum_amount=execution.minimum_amount))
    plan.update(max_frames=200000, max_bytes=256<<20, evidence_max_bytes=64<<20, trade_retention_limit=10000,
                completeness_ref='FWD01_CONDITIONAL_P1000_PUBLIC_BEST_EFFORT')
    validate_paper_plan(plan)
    metadata = dict(version='FWD_TIMING_V1', status='DRAFT_NOT_AUTHORIZATION', historical_protocol_sha256=hashlib.sha256(raw).hexdigest(),
        historical_pending_timeout_ms=3000, pending_new_timeout_ms=pending, cancel_pending_timeout_ms=cancel,
        declared_duration_s=duration_s, declared_bootstrap_s=plan['bootstrap_seconds'],
        forecast_cycles=env['cycles'], final_opening_round_trip_cycle=last['observed_cycle'],
        compensation_ms=[min(r['compensation_ms'] for r in env['rows']),max(r['compensation_ms'] for r in env['rows'])],
        assumptions=declaration, effective_venue_timing='SCENARIO_DEPENDENT',
        physical_software_timing='NOT_QUALIFIED_BY_FORECAST', real_exchange_order_latency='NOT_EVALUABLE')
    validate_policy_equivalence(plan, historical)
    return plan, metadata


def validate_policy_equivalence(plan, historical):
    values, policy = plan['owner_inputs'], historical['policy']
    for key in ('quote_config', 'inventory_config'):
        if values[key] != policy[key.removesuffix('_config')]:
            raise ValueError('frozen policy differs: '+key)
    if (values['base_quantity'], values['quote_quantity'], values['place_arrival_policy']) != (
            policy['capital']['base'], policy['capital']['quote'], policy['place_arrival_policy']):
        raise ValueError('capital or maker policy differs')
    if values['fee_schedule'] != {k:historical['fee_scenarios']['F0000'][k] for k in ('maker_rate','taker_rate')}:
        raise ValueError('frozen primary fee hypothesis differs')
    expected = codec.config_payload(risk_config())
    if set(plan['risk_config'])!=set(expected):
        raise ValueError('Risk rule set differs')
    for name, original in expected.items():
        observed = plan['risk_config'][name]
        if name in ('pending_new_timeout','cancel_pending_timeout'):
            if observed['limit']<original['limit']:
                raise ValueError('FWD pending timeout is less conservative than the historical timeout')
            observed = dict(observed, limit=original['limit'])
        if observed != original:
            raise ValueError('non-timing Risk deviation: '+name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('q0','metadata','output'):
        parser.add_argument('--'+name, required=True)
    parser.add_argument('--duration-s', type=int, default=1800)
    args = parser.parse_args()
    q0 = json.loads(Path(args.q0).read_bytes())
    markets = json.loads(Path(args.metadata).read_bytes())
    market = markets.get('markets', markets).get('ETH/USDT', markets)
    plan, declaration = build_plan(q0, market, duration_s=args.duration_s)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    for name, value in (('PLAN_DRAFT.json', plan), ('TIMING_DECLARATION.json', declaration)):
        (out/name).write_text(json.dumps(value, sort_keys=True, indent=1)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
