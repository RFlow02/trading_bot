"""ER05-FWD-01 offline timing feasibility (no network): can the native CycleClock geometry keep
the frozen E3B-4 latencies inside the Risk deadlines for a whole long session?

The supervised trial forecasts at most 100 cycles from its start; the Clock interval widens with
the declared drift, so late-session geometry is checked here by forecasting 100-cycle windows that
start later. Uses the archived D1.4B-6 public Q0 declaration only as a realistic CLOCK SHAPE
(its absolute times are irrelevant); results are FORECASTS, never live evidence.

    python -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline_forecast --q0 SUMMARY.json --output OUT.json
"""
import argparse
import hashlib
import json
from pathlib import Path

from integration.integration_files.causal_clock import ClockQualification
from integration.integration_files.timing_envelope import opening_plan, timing_envelope
from market_data.market_files.mexc_feed_evidence import ReceiveClock
from paper_execution.paper_files.oms_paper_adapter import PaperLatencyConfig
from replay.replay_files.raw_market_models import ClockSample

NS = 10 ** 9
# Candidate FWD timing (E3B-4 venue latencies; D1.4B-7 qualified budgets; E3B-4 cadence).
CANDIDATE = dict(publication_delay_ms=1000, routing_budget_ms=65, feedback_budget_ms=120, cadence_ms=1000, max_step_ms=1250,
                 latency=dict(place_arrival_ms=150, place_ack_ms=150, cancel_arrival_ms=150, cancel_effective_ms=200),
                 pending_new_timeout_ms=3000, cancel_pending_timeout_ms=3000)
OFFSETS_S = (0, 900, 1800, 2700, 3600)


def window(q, offset_s, c):
    at = q.anchor.monotonic_after_ns + offset_s * NS
    start = ReceiveClock(q.anchor.wall_ns + at - q.anchor.monotonic_before_ns, at, at)
    env = timing_envelope(q, start=start, publication_delay_ms=c['publication_delay_ms'], routing_budget_ms=c['routing_budget_ms'],
                          feedback_budget_ms=c['feedback_budget_ms'], max_step_ms=c['max_step_ms'], cadence_ms=c['cadence_ms'],
                          cycles=100, latency=PaperLatencyConfig(**c['latency']), margin_ms=c['cadence_ms'] + c['feedback_budget_ms'])
    rows = env['rows']
    return dict(offset_s=offset_s,
                exchange_interval_width_ms=(lambda lo_hi: lo_hi[1] - lo_hi[0])(q.exchange_interval(at)),
                compensation_ms=[min(r['compensation_ms'] for r in rows), max(r['compensation_ms'] for r in rows)],
                effective_place_ack_ms=max(r['effective_place_ack_ms'] for r in rows),
                effective_cancel_ms=max(r['effective_cancel_ms'] for r in rows),
                pending_new_deadline_candidate_ms=env['pending_new_deadline_candidate_ms'],
                cancel_pending_deadline_candidate_ms=env['cancel_pending_deadline_candidate_ms'],
                within_pending_new=env['pending_new_deadline_candidate_ms'] is not None
                    and env['pending_new_deadline_candidate_ms'] <= c['pending_new_timeout_ms'],
                within_cancel_pending=env['cancel_pending_deadline_candidate_ms'] is not None
                    and env['cancel_pending_deadline_candidate_ms'] <= c['cancel_pending_timeout_ms'],
                max_opening_cycles=opening_plan(env)['max_opening_cycles'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--q0', required=True, help='d1_4b6/public_shadow/summary.json')
    parser.add_argument('--output', required=True)
    args = parser.parse_args(argv)
    raw = Path(args.q0).read_bytes()
    d = json.loads(raw)['supervised_diagnostics']['local_discipline_declaration']
    horizon = max(OFFSETS_S) * NS + 600 * NS
    q = ClockQualification(ClockSample(**d['sample']), ReceiveClock(**d['anchor']), d['anchor']['monotonic_after_ns'] + horizon,
                           d['quantization_ms'], d['server_event_skew_ms'], d['drift_ppm'], d['wall_monotonic_tolerance_ns'],
                           'FWD01_OFFLINE_FORECAST_ONLY', d['local_drift_ppm'])
    rows = [window(q, s, CANDIDATE) for s in OFFSETS_S]
    out = dict(source_sha256=hashlib.sha256(raw).hexdigest(), drift_ppm=d['drift_ppm'], local_drift_ppm=d['local_drift_ppm'],
               candidate=CANDIDATE, windows=rows, all_within=all(r['within_pending_new'] and r['within_cancel_pending'] for r in rows),
               note='Forecast from a declared Clock shape; not live evidence and not an authorization.')
    Path(args.output).write_text(json.dumps(out, indent=1, sort_keys=True) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(dict(all_within=out['all_within'], windows=[{k: r[k] for k in ('offset_s', 'exchange_interval_width_ms',
          'compensation_ms', 'pending_new_deadline_candidate_ms', 'cancel_pending_deadline_candidate_ms')} for r in rows]), indent=0))


if __name__ == '__main__':
    main()
