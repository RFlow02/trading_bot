"""Offline, seeded rigor battery for the V2 campaign evaluator (no network, synthetic campaigns only).

python -B -s docs/MARKET_RESEARCH_PAIR_SELECTION_V2/evidence/selector_rigor_battery.py OUTPUT.json \
    --variant NAME=PATH_TO_research_selector_v2.py [--variant ...] [--z NAME=VALUE] [--trials N]

Every variant is evaluated on identical seeded campaigns built from the real V1 selector on a fixed profile:
  null_controls   clean campaigns with i.i.d. block outcomes (independence true): share NOT a RESEARCH_CANDIDATE
                  is the false-alarm rate of the evaluator on a market that satisfies every declared assumption
  censored_controls  clean campaigns plus window-end-censored proxies (no missing outcome): must stay candidates
  regime_controls clean campaigns whose windows sit at different levels (+3/-3/0 sd), i.i.d. within each window:
                  regime heterogeneity is not serial dependence, so they must stay candidates
  ar1_power       AR(1) block outcomes declared independent: share flagged (not a candidate) = falsification power
  corruptions     1-3 random design/assumption/data corruptions, random terminal budget: a RESEARCH_CANDIDATE,
                  a crash, or BUDGET_EXHAUSTED for a non-observational defect is an evaluator error
This measures the evaluator's decision rule, not market quality: no claim about live selection is derived from it.
"""
import argparse
import copy
from dataclasses import asdict
import importlib.util
import json
from pathlib import Path
import random
import sys

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO))

from pair_selection.selector_files.pair_selector import SelectorConfig, select_pairs  # noqa: E402
from research.research_tests.test_pair_selection_runner import profile  # noqa: E402

INDEPENDENCE = 'PREREGISTERED_INDEPENDENT_REPRESENTATIVE_BLOCKS'
MISSINGNESS = 'PREREGISTERED_NONINFORMATIVE'
NATIVE = asdict(select_pairs([profile('X/USDT')], SelectorConfig(1., .8, 1., .5, .5, 1000., 1., 3))[0])


def load(name, path):
    spec = importlib.util.spec_from_file_location('battery_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def campaign(rng, blocks_per_window=10, phi=0., levels=(0., 0., 0.)):
    """Three 105 s windows, 10 s blocks, 8 proxies per block; block level i.i.d. (phi=0) or AR(1) across time."""
    windows, level = [], rng.gauss(0, 1)
    for i in range(3):
        start = (1 + i * 1000) * 1_000_000_000
        markouts = []
        for b in range(blocks_per_window):
            level = phi * level + (1 - phi * phi) ** .5 * rng.gauss(0, 1) if phi else rng.gauss(0, 1)
            for side in ('BID', 'ASK'):
                for h in (1., 5.):
                    for k in range(8):
                        t = b * 10 + 1 + k  # fill + horizon stays inside the 10 s block and the window
                        markouts.append(dict(side=side, horizon_seconds=h, fill_time=start / 1e9 + t,
                                             post_fill_bps=levels[i] + level + .1 * rng.gauss(0, 1),
                                             gross_bps=1., lag_ms=0.))
        windows.append(dict(id=str(i), symbol='X/USDT', start_ns=start,
                            end_ns=start + (blocks_per_window * 10 + 5) * 1_000_000_000,
                            regime='A' if i % 2 == 0 else 'B', recording_sha256=str(i) * 64,
                            data_status='QUALIFIED_NORMALIZED_CHANNEL_EVIDENCE', acquisition_status='COMPLETE',
                            channel=dict(markouts=markouts, simultaneous_coverage_lower_bound=.99),
                            market=dict(symbol='X/USDT', id='XUSDT', base='X', quote='USDT', spot=True,
                                        precision=dict(price=.01), info=dict(conceptPlates=['Layer 1'])),
                            admission=dict(symbol='X/USDT', status='PASS'), v1_selector=copy.deepcopy(NATIVE)))
    plan = dict(windows=[dict(id=w['id'], regime=w['regime']) for w in windows], preregistered=True,
                independent_blocks_assumption=INDEPENDENCE, missingness_assumption=MISSINGNESS,
                clock_domain_id='SYNTHETIC_SAME_CLOCK', terminal_budget=False)
    return windows, plan


def shift(window, delta_ns):
    window['start_ns'] += delta_ns
    window['end_ns'] += delta_ns
    for row in window['channel']['markouts']:
        row['fill_time'] += delta_ns / 1e9


def _gates(w):
    return w['v1_selector']['gate_results']


CORRUPTIONS = {
    'duplicated_window_id': lambda w, p, r: (w[1].update(id=w[0]['id']), p['windows'][1].update(id=w[0]['id'])),
    'missing_planned_window': lambda w, p, r: w.pop(1),  # a planned window, never the appended extra
    'unplanned_extra_window': lambda w, p, r: w.append(dict(copy.deepcopy(w[0]), id='extra')),
    'window_clock_unavailable': lambda w, p, r: w[r.randrange(len(w))].update(start_ns=None),
    'failed_window_without_channel': lambda w, p, r: (w[0].update(acquisition_status='OBSERVATION_FAILED'),
                                                      w[0].pop('channel')),
    'overlapping_windows': lambda w, p, r: shift(w[1], w[0]['start_ns'] + 50_000_000_000 - w[1]['start_ns']),
    'reused_recording': lambda w, p, r: w[1].update(recording_sha256=w[0]['recording_sha256']),
    'mixed_selector_thresholds': lambda w, p, r: _gates(w[0])['coverage_ratio'].update(threshold=.1),
    'mixed_selector_config_digest': lambda w, p, r: [x.update(selector_config_sha256=str(i) * 64)
                                                     for i, x in enumerate(w)],
    'vacuous_property_gates': lambda w, p, r: [_gates(x)[g].update(threshold=0.) for x in w
                                               for g in ('spread_persistence_ratio', 'two_sided_depth_persistence')],
    'independence_undeclared': lambda w, p, r: p.update(independent_blocks_assumption='UNKNOWN'),
    'missingness_undeclared': lambda w, p, r: p.update(missingness_assumption='UNKNOWN'),
    'not_preregistered': lambda w, p, r: p.update(preregistered=False),
    'clock_domain_undeclared': lambda w, p, r: p.pop('clock_domain_id'),
    'data_not_qualified': lambda w, p, r: w[r.randrange(len(w))].update(data_status='RAW_UNVALIDATED'),
    'instrument_unknown': lambda w, p, r: [x.update(market={}) for x in w],
}


def censor(windows, per_cell=40):
    """Proxies whose horizon ends after the window: unobservable by design (window-end censoring)."""
    for w in windows:
        end = w['end_ns'] / 1e9
        w['channel']['markouts'] += [dict(side=s, horizon_seconds=h, fill_time=end - .5, post_fill_bps=None,
                                          gross_bps=None, lag_ms=None, horizon_within_window=False)
                                     for s in ('BID', 'ASK') for h in (1., 5.) for _ in range(per_cell)]


def state(module, windows, plan):
    try:
        return module.evaluate_campaign(windows, plan)['state']
    except Exception as error:  # a crash is an evaluator error, never a decision
        return 'CRASH:' + type(error).__name__


def rate(states, predicate):
    return sum(map(predicate, states)) / len(states)


def run(module, trials, seed=20261018):
    out = {}
    states = [state(module, *campaign(random.Random(seed + i))) for i in range(trials)]
    out['null_controls'] = dict(trials=trials, candidate_rate=rate(states, lambda s: s == 'RESEARCH_CANDIDATE'),
                                states=dict(sorted({s: states.count(s) for s in states}.items())))
    states = []
    for i in range(trials):
        w, p = campaign(random.Random(seed + i))
        censor(w)
        states.append(state(module, w, p))
    out['censored_controls'] = dict(trials=trials, candidate_rate=rate(states, lambda s: s == 'RESEARCH_CANDIDATE'),
                                    states=dict(sorted({s: states.count(s) for s in states}.items())))
    states = [state(module, *campaign(random.Random(seed + i), levels=(3., -3., 0.))) for i in range(trials)]
    out['regime_controls'] = dict(trials=trials, candidate_rate=rate(states, lambda s: s == 'RESEARCH_CANDIDATE'),
                                  states=dict(sorted({s: states.count(s) for s in states}.items())))
    out['ar1_power'] = {}
    for phi in (.3, .6, .9):
        states = [state(module, *campaign(random.Random(seed + 7 * i), phi=phi)) for i in range(trials)]
        out['ar1_power'][str(phi)] = dict(flagged_rate=rate(states, lambda s: s != 'RESEARCH_CANDIDATE'))
    errors, per_kind = 0, {k: dict(trials=0, errors=0) for k in CORRUPTIONS}
    examples = []
    for i in range(trials):
        r = random.Random(seed + 13 * i)
        w, p = campaign(r)
        kinds = r.sample(sorted(CORRUPTIONS), r.randint(1, 3))
        p['terminal_budget'] = r.random() < .5
        # clock/channel removals last, so every other corruption still applies to a structurally whole window
        for kind in sorted(kinds, key=lambda k: k in ('window_clock_unavailable', 'failed_window_without_channel')):
            CORRUPTIONS[kind](w, p, r)
        s = state(module, w, p)
        bad = s == 'RESEARCH_CANDIDATE' or s.startswith('CRASH') or s == 'BUDGET_EXHAUSTED'
        errors += bad
        for kind in kinds:
            per_kind[kind]['trials'] += 1
            per_kind[kind]['errors'] += bad
        if bad and len(examples) < 10:
            examples.append(dict(corruptions=kinds, terminal_budget=p['terminal_budget'], state=s))
    single = {}
    for kind, corrupt in sorted(CORRUPTIONS.items()):
        for terminal in (False, True):
            w, p = campaign(random.Random(seed))
            p['terminal_budget'] = terminal
            corrupt(w, p, random.Random(seed))
            single[kind + (':terminal' if terminal else '')] = state(module, w, p)
    out['corruptions'] = dict(trials=trials, evaluator_error_rate=errors / trials, by_kind=per_kind,
                              single_corruption_states=single, first_error_examples=examples)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('output', type=Path)
    parser.add_argument('--variant', action='append', required=True, help='NAME=PATH')
    parser.add_argument('--z', action='append', default=[], help='NAME=VALUE overrides LAG_ONE_FALSIFICATION_Z')
    parser.add_argument('--trials', type=int, default=2000)
    args = parser.parse_args()
    overrides = dict(item.split('=', 1) for item in args.z)
    results = {}
    for item in args.variant:
        name, path = item.split('=', 1)
        module = load(name, path)
        if name in overrides:
            module.LAG_ONE_FALSIFICATION_Z = float(overrides[name])
        results[name] = run(module, args.trials)
        summary = results[name]
        print(name, json.dumps(dict(null_candidate=summary['null_controls']['candidate_rate'],
                                    censored_candidate=summary['censored_controls']['candidate_rate'],
                                    regime_candidate=summary['regime_controls']['candidate_rate'],
                                    ar1_flagged={k: v['flagged_rate'] for k, v in summary['ar1_power'].items()},
                                    corruption_errors=summary['corruptions']['evaluator_error_rate'])), flush=True)
    args.output.write_text(json.dumps(dict(trials=args.trials, results=results), indent=1, sort_keys=True) + '\n',
                           encoding='utf-8')


if __name__ == '__main__':
    main()
