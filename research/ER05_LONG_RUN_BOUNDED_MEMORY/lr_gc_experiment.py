"""Long-run B5 (preliminary, harness only): GC policies over the unchanged audit workload.

Runs research.ER05_FWD01_ENGINEERING_CONSOLIDATION.audit_bench.run unmodified and
applies a GC policy only at the top of each iteration, i.e. between cycles and
before the benchmark's loop timer (the "slack" of an untimed run). Automatic
thresholds stay enabled in every policy; the GC is never disabled. Production
code is not changed: these numbers inform a proposal, they are not a mitigation.

Policies:
  standard           CPython defaults.
  freeze_bootstrap   gc.freeze() once, after session initialization.
  freeze_every_K     gc.collect(1) then gc.freeze() every K completed cycles.
  slack_gen2_every_K gc.collect(2) every K completed cycles (pause moved to slack).

Frozen objects are never examined by later collections: cyclic garbage created
before a freeze and orphaned afterwards is retained. At the end the harness
unfreezes and runs a full collection, and reports how many objects that frees
(the leak bound of the freezing policy for this workload).
"""
import argparse
import gc
import json
from pathlib import Path
import time

from research.ER05_FWD01_ENGINEERING_CONSOLIDATION import audit_bench
from research.ER05_FWD01_G2_BOUNDED_STATE.g2_bench import quantiles
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only

REPO = Path(__file__).resolve().parents[2]


def run(out, profile, cycles, policy, every):
    out.mkdir(parents=True, exist_ok=False)
    captured, slack = {}, []
    original_private, original_market_at = audit_bench.private_session, audit_bench.market_at

    def private_session(owner):
        captured['session'] = original_private(owner)
        return captured['session']

    def market_at(*args, **kwargs):
        session = captured.get('session')
        if session is not None:
            completed = session.completed_cycles
            started = time.perf_counter_ns()
            action = None
            if policy == 'freeze_bootstrap' and completed == 0 and not captured.get('frozen'):
                gc.freeze()
                captured['frozen'], action = True, 'freeze'
            elif policy == 'freeze_every' and completed and completed % every == 0:
                gc.collect(1)
                gc.freeze()
                action = 'collect1+freeze'
            elif policy == 'slack_gen2_every' and completed and completed % every == 0:
                gc.collect(2)
                action = 'collect2'
            if action is not None:
                slack.append(dict(cycle=completed, action=action, ms=(time.perf_counter_ns() - started) / 1e6,
                                  frozen=gc.get_freeze_count()))
        return original_market_at(*args, **kwargs)

    audit_bench.private_session, audit_bench.market_at = private_session, market_at
    try:
        summary = audit_bench.run(out / 'bench', profile, cycles)
    finally:
        audit_bench.private_session, audit_bench.market_at = original_private, original_market_at
    frozen = gc.get_freeze_count()
    gc.unfreeze()
    leak_bound = gc.collect()
    detail = json.loads((out / 'bench' / 'RESULT.json').read_text(encoding='utf-8'))
    rows, pauses = detail['rows'], detail['gc']
    windows = []
    for first in range(0, len(rows), 1000):
        part = rows[first:first + 1000]
        inside = [p for p in pauses if first <= p['cycle'] < first + 1000]
        windows.append(dict(first=first, last=part[-1]['cycle'], loop_ms=quantiles([r['loop_ms'] for r in part]),
                            rss_mib=part[-1]['rss_mib'], over_250=sum(r['loop_ms'] > 250 for r in part),
                            gc_max_ms={g: max([p['ms'] for p in inside if p['generation'] == g], default=0.) for g in (0, 1, 2)},
                            gc_count={g: sum(p['generation'] == g for p in inside) for g in (0, 1, 2)}))
    result = dict(schema='STARK_LONG_RUN_GC_EXPERIMENT_V1', policy=policy, every=every, profile=profile, cycles=cycles,
                  bench=summary, windows=windows, slack_actions=slack,
                  slack_ms=quantiles([s['ms'] for s in slack]) if slack else None,
                  frozen_at_end=frozen, freed_after_unfreeze=leak_bound,
                  automatic_thresholds=gc.get_threshold(), note='harness-only policy; production code unchanged')
    (out / 'GC_EXPERIMENT.json').write_text(json.dumps(result, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--profile', choices=audit_bench.PROFILES, default='diagnostics')
    parser.add_argument('--cycles', type=int, required=True)
    parser.add_argument('--policy', choices=('standard', 'freeze_bootstrap', 'freeze_every', 'slack_gen2_every'),
                        required=True)
    parser.add_argument('--every', type=int, default=100)
    args = parser.parse_args()
    out = Path(args.output).resolve()
    if out.is_relative_to(REPO):
        parser.error('evidence must be outside the repository')
    with offline_only():
        result = run(out, args.profile, args.cycles, args.policy, args.every)
    print(json.dumps(dict(policy=result['policy'], loop_ms=result['bench']['loop_ms'], windows=[
        dict(first=w['first'], p99=w['loop_ms']['p99'], max=w['loop_ms']['max'], gc2=w['gc_max_ms'][2], rss=w['rss_mib'])
        for w in result['windows']], slack_ms=result['slack_ms'], frozen=result['frozen_at_end'],
        freed_after_unfreeze=result['freed_after_unfreeze'])))


if __name__ == '__main__':
    main()
