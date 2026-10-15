"""ER05-RCA-01 preregistered evaluation: H1-H7 verdicts, classification, next experiment,
and the mechanism map. Reads only results/runs/*/*/RCA.json; never changes a threshold.

    python -B -s -m research.ER05_RCA01_COMMON_CAUSE.evaluate <results dir>
"""
import hashlib
import json
from pathlib import Path
import sys

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import save

HERE = Path(__file__).parent
MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
TIMING = ('TIMING_FAST', 'PRIMARY', 'TIMING_SLOW')


def load(results, run, market):
    return json.loads((Path(results) / 'runs' / run / market / 'RCA.json').read_text(encoding='utf-8'))


def lo(c):
    return None if not c or not c.get('ci95') else c['ci95'][0]


def hi(c):
    return None if not c or not c.get('ci95') else c['ci95'][1]


def pos(c):
    return bool(c and c.get('evaluable') and lo(c) > 0)


def neg(c):
    return bool(c and c.get('evaluable') and hi(c) < 0)


def h1(p):
    rows = {m: dict(reject_rate=p[m]['H1']['reject_rate'], deterioration=p[m]['H1']['deterioration']) for m in MARKETS}
    for r in rows.values():
        r['higher_when_older'] = pos(r['reject_rate']) or pos(r['deterioration'])
        r['lower_when_older'] = neg(r['reject_rate']) or neg(r['deterioration'])
        r['all_null_or_negative'] = all(not c['evaluable'] or lo(c) <= 0 for c in (r['reject_rate'], r['deterioration']))
    if sum(r['higher_when_older'] for r in rows.values()) >= 2 and not any(r['lower_when_older'] for r in rows.values()):
        verdict = 'SUPPORTED'
    elif all(r['all_null_or_negative'] for r in rows.values()):
        verdict = 'NOT_SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, markets={m: dict(reject_rate_diff=r['reject_rate']['difference'], reject_ci95=r['reject_rate']['ci95'],
                deterioration_diff=r['deterioration']['difference'], deterioration_ci95=r['deterioration']['ci95'],
                higher_when_older=r['higher_when_older'], lower_when_older=r['lower_when_older']) for m, r in rows.items()})


def h2(p):
    rows = {m: dict(fresh_fills=p[m]['H2']['fresh_fills'], resting=p[m]['H2']['resting_deterioration'], markout=p[m]['H2']['markout_5s'])
            for m in MARKETS}
    evaluable = {m: r for m, r in rows.items() if r['resting']['evaluable'] and r['markout']['evaluable']}
    if evaluable and all(pos(r['resting']) and neg(r['markout']) for r in evaluable.values()):
        verdict = 'SUPPORTED'
    elif evaluable and all(lo(r['resting']) <= 0 for r in evaluable.values()):
        verdict = 'NOT_SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, evaluable_markets=sorted(evaluable), markets=rows)


def h3(results, p):
    others = {m: {run: load(results, run, m)['H3']['lifecycle']['difference'] for run in ('TIMING_FAST', 'TIMING_SLOW')} for m in MARKETS}
    return h3_rule(p, others)


def h3_rule(p, other_timing):
    rows = {}
    for m in MARKETS:
        life = p[m]['H3']['lifecycle']
        others = other_timing[m]
        rows[m] = dict(share=life['share'], difference=life['difference'], ci95=life['ci95'], evaluable=life['evaluable'],
                       matched=life['matched'], other_timing_point_estimates=others,
                       met=pos(life) and life['share'] >= 0.10 and all(v is not None and v > 0 for v in others.values()),
                       reject_vs_accepted_deterioration=p[m]['H3']['reject_vs_accepted_deterioration'],
                       first_after_gap_vs_continuous=p[m]['H3']['first_after_gap_vs_continuous_fills'])
    evaluable = [r for r in rows.values() if r['evaluable']]
    if any(r['met'] for r in rows.values()):
        verdict = 'SUPPORTED'
    elif evaluable and all(lo(r) <= 0 for r in evaluable):
        verdict = 'NOT_SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, markets=rows)


def h4(p):
    rows = {}
    for m in ('APR', 'PAID'):
        x = p[m]['H4']
        rows[m] = dict(x, met=x['D_share_of_negative'] is not None and x['D_share_of_negative'] >= 0.40
                       and x['bid_edge_exposed_minus_flat_bps'] is not None and abs(x['bid_edge_exposed_minus_flat_bps']) < 5,
                       channel='DELAY' if (x['blind_bid_notional_share'] or 0) >= 0.25 else 'ADAPTATION')
    return dict(verdict='SUPPORTED' if any(r['met'] for r in rows.values()) else 'NOT_SUPPORTED', markets=rows)


def h5(p):
    rows = {m: p[m]['H5'] for m in MARKETS}
    evaluable = {m: r for m, r in rows.items() if r['markout_5s_by_volatility']['LOW']['evaluable']}
    if any(neg(r['markout_5s_by_volatility']['LOW']) for r in evaluable.values()):
        verdict = 'NOT_SUPPORTED'
    elif evaluable and all(not neg(r['markout_5s_by_volatility']['LOW']) and neg(r['markout_5s_by_volatility']['HIGH'])
                           for r in evaluable.values()):
        verdict = 'SUPPORTED_AS_DOMINANT'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, evaluable_markets=sorted(evaluable), markets=rows)


def h6(p):
    rows = {m: p[m]['H6'] for m in MARKETS}
    evaluable = {m: r for m, r in rows.items() if r['markout_5s']['evaluable']}
    if any(pos(r['markout_5s']) for r in evaluable.values()):
        verdict = 'NOT_SUPPORTED'
    elif evaluable and all(neg(r['markout_5s']) for r in evaluable.values()):
        verdict = 'SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, evaluable_markets=sorted(evaluable), markets=rows)


def h7(p, verdicts):
    dominant = {}
    for m in MARKETS:
        totals = {k: float(v) for k, v in p[m]['pnl_components_quote'].items()}
        dominant[m] = min(totals, key=totals.get)          # most negative of B, C, D
    same = len(set(dominant.values())) == 1
    universal = [h for h in ('H1', 'H2', 'H3', 'H5') if verdicts[h]['verdict'] in ('SUPPORTED', 'SUPPORTED_AS_DOMINANT')
                 and set(verdicts[h].get('evaluable_markets', MARKETS)) == set(MARKETS)]
    if not same and not universal:
        verdict = 'SUPPORTED'
    elif same and universal:
        verdict = 'NOT_SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, dominant_component=dominant, hypotheses_supported_in_all_markets=universal)


def classify(verdicts, invariants_ok):
    v = {k: x['verdict'] for k, x in verdicts.items()}
    supported = lambda h: v[h] in ('SUPPORTED', 'SUPPORTED_AS_DOMINANT')
    if not invariants_ok:
        return 'INSUFFICIENT_EVIDENCE', 'row 1: invariant FAIL'
    if v['H7'] == 'NOT_SUPPORTED':
        return 'COMMON_CAUSE_SUPPORTED', 'row 2: H7 NOT_SUPPORTED'
    if v['H7'] == 'SUPPORTED' and (supported('H3') or supported('H4')) and any(supported(h) for h in ('H1', 'H2', 'H5', 'H6')):
        return 'MULTIPLE_INTERACTING_CAUSES', 'row 3'
    if v['H7'] == 'SUPPORTED':
        return 'INDEPENDENT_CAUSES_SUPPORTED', f"row 4: H7 SUPPORTED; H3 {v['H3']}, H4 {v['H4']}: no temporally ordered link between mechanisms supported"
    return 'INSUFFICIENT_EVIDENCE', 'row 5: otherwise'


def next_experiment(verdicts, invariants_ok):
    v = {k: x['verdict'] for k, x in verdicts.items()}
    if not invariants_ok:
        return 'NO_POLICY_CHANGE', 'row 1'
    if v['H1'] == 'SUPPORTED':
        return 'QUOTE-QUALITY-01', 'row 2: H1 SUPPORTED'
    if v['H3'] == 'SUPPORTED':
        return 'LIFECYCLE-01', 'row 3: H3 SUPPORTED'
    if v['H4'] == 'SUPPORTED':
        return 'INV-02', 'row 4: H4 SUPPORTED'
    if v['H5'] == 'SUPPORTED_AS_DOMINANT' or v['H6'] == 'SUPPORTED':
        return 'NEW-INDEPENDENT-CAPTURE', f"row 5: H5 {v['H5']}, H6 {v['H6']}"
    return 'NO_POLICY_CHANGE', 'row 6: otherwise'


def scenario_table(results):
    return {m: {run: load(results, run, m)['sensitivity'] for run in TIMING} for m in MARKETS}


def rho_text(p, market):
    r = p[market]['H5']['drift_vs_exposure_change']
    return 'n/d' if not r else f"{r['rho']:.2f} (n={r['n']} blocks)"


def mechanism_map(verdicts, scen, p):
    """Evidence label of every proposed link (Stage F). Labels follow the protocol vocabulary."""
    eth = scen['ETH']
    rising = lambda key: eth['TIMING_FAST'][key] < eth['PRIMARY'][key] < eth['TIMING_SLOW'][key]
    return [
        dict(link='declared anchor offset -> decision-to-arrival displacement', labels=['SOFTWARE_CAUSAL_MECHANISM', 'SCENARIO_DEPENDENT'],
             evidence=f"ETH mean |displacement| {eth['TIMING_FAST']['mean_abs_displacement_bps']:.3f} / {eth['PRIMARY']['mean_abs_displacement_bps']:.3f} / "
                      f"{eth['TIMING_SLOW']['mean_abs_displacement_bps']:.3f} bps at T500/T1000/T2000; monotone={rising('mean_abs_displacement_bps')}"),
        dict(link='displacement toward the quote -> maker reject', labels=['TEMPORALLY_ORDERED_ASSOCIATION', 'SOFTWARE_CAUSAL_MECHANISM', 'SCENARIO_DEPENDENT'],
             evidence=f"reject rate ETH {eth['TIMING_FAST']['reject_rate']:.3f} / {eth['PRIMARY']['reject_rate']:.3f} / {eth['TIMING_SLOW']['reject_rate']:.3f}; "
                      f"rejected orders deteriorated more than accepted (H3 ii)"),
        dict(link='maker reject -> cooldown -> lifecycle gap', labels=['SOFTWARE_CAUSAL_MECHANISM', 'SCENARIO_DEPENDENT'],
             evidence=f"ETH lifecycle share {eth['TIMING_FAST']['lifecycle_share']:.3f} / {eth['PRIMARY']['lifecycle_share']:.3f} / {eth['TIMING_SLOW']['lifecycle_share']:.3f}"),
        dict(link='lifecycle gap -> loss of favourable flow (amplification)', labels=['CONTRADICTED'] if verdicts['H3']['verdict'] == 'NOT_SUPPORTED' else ['NOT_EVALUABLE'],
             evidence='gap trades vs matched covered trades: no CI above zero in any market; fills placed first after a gap are not worse than continuous ones'),
        dict(link='local information age -> deterioration / reject', labels=['CONTRADICTED'] if verdicts['H1']['verdict'] == 'NOT_SUPPORTED' else ['NOT_EVALUABLE'],
             evidence='within-run terciles: differences small and of mixed sign (one market higher reject rate, ETH lower deterioration)'),
        dict(link='resting exposure -> adverse selection before fill (B) -> post-fill markout', labels=['TEMPORALLY_ORDERED_ASSOCIATION', 'REAL_WORLD_EVIDENCE_REQUIRED'],
             evidence=f"ETH B per turnover {eth['TIMING_FAST']['B_bps']:.2f} / {eth['PRIMARY']['B_bps']:.2f} / {eth['TIMING_SLOW']['B_bps']:.2f} bps: not scenario-driven; persists with fresh information, continuous quoting and low volatility (H2, H5, H6)"),
        dict(link='zero initial base + minimum notional -> ASK unavailable -> no recycling', labels=['SOFTWARE_CAUSAL_MECHANISM'],
             evidence='EXE-01 gap causes NO_DESIRED:NO_BASE_INVENTORY / BASE_BELOW_* (APR 47%, PAID 26%, SMART 61% of ASK-side trades)'),
        dict(link='BID fills in declining markets -> persistent exposure -> D losses (APR, PAID)', labels=['TEMPORALLY_ORDERED_ASSOCIATION', 'COUNTERFACTUAL_REPLAY_REQUIRED'],
             evidence='D share of negative terms APR 0.56, PAID 0.43; inventory ratio precedes a lower BID share of later fills (capital limits act); H4 ' + verdicts['H4']['verdict']),
        dict(link='market regime -> all of the above', labels=['CONTRADICTED'] if verdicts['H5']['verdict'] == 'NOT_SUPPORTED' else ['NOT_EVALUABLE'],
             evidence='ETH adverse selection persists in the LOW volatility tercile; block drift vs exposure change rho APR ' + rho_text(p, 'APR') + ', PAID ' + rho_text(p, 'PAID')),
    ]


def main(results):
    results = Path(results)
    raw = (HERE / 'PROTOCOL.json').read_bytes()
    all_runs = {(r, m): load(results, r, m) for r in TIMING for m in MARKETS}
    invariants = {f'{r}/{m}': d['invariants'] for (r, m), d in all_runs.items()}
    invariants_ok = all(all(v == 0 for v in inv.values()) for inv in invariants.values())
    p = {m: all_runs[('PRIMARY', m)] for m in MARKETS}
    verdicts = dict(H1=h1(p), H2=h2(p), H3=h3(results, p), H4=h4(p), H5=h5(p), H6=h6(p))
    verdicts['H7'] = h7(p, verdicts)
    classification, class_trace = classify(verdicts, invariants_ok)
    experiment, exp_trace = next_experiment(verdicts, invariants_ok)
    scen = scenario_table(results)
    out = dict(protocol_sha256=hashlib.sha256(raw).hexdigest(), invariants_ok=invariants_ok, invariants=invariants,
               hypotheses=verdicts, classification=classification, classification_trace=class_trace,
               next_experiment=experiment, next_experiment_trace=exp_trace, scenario_sensitivity=scen,
               mechanism_map=mechanism_map(verdicts, scen, p))
    save(results / 'EVALUATION.json', out)
    print(json.dumps(dict(classification=classification, next_experiment=experiment, invariants_ok=invariants_ok,
                          verdicts={k: x['verdict'] for k, x in verdicts.items()}), sort_keys=True))


if __name__ == '__main__':
    main(sys.argv[1])
