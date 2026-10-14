"""ER05-EXE-01 preregistered evaluation: H1-H6 verdicts and the decision table.

Reads only results/runs/*/*/DIAGNOSIS.json and results/reexecution/*. Rules are the
frozen PROTOCOL.json rules; this module never changes a threshold.

    python -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.evaluate <results dir>
"""
import hashlib
import json
from pathlib import Path
import sys

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import save

HERE = Path(__file__).parent
MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
RUNS = ('PRIMARY', 'TIMING_FAST', 'TIMING_SLOW', 'FEE_STRESS')


def load(results, run, market):
    path = Path(results) / 'runs' / run / market / 'DIAGNOSIS.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def lower(stats):
    return None if not stats or not stats.get('ci95') else stats['ci95'][0]


def upper(stats):
    return None if not stats or not stats.get('ci95') else stats['ci95'][1]


def h1(p):
    rows = {}
    for m in ('APR', 'PAID'):
        d = p[m]
        bid, ask = float(d['fill_side_notional']['BID']), float(d['fill_side_notional']['ASK'])
        pnl = float(d['totals']['quote']['total'])
        cd = float(d['totals']['quote']['C']) + float(d['totals']['quote']['D'])
        rows[m] = dict(bid_notional=bid, ask_notional=ask, total_pnl=pnl, C_plus_D=cd,
                       met=bid >= 2 * ask and pnl < 0 and cd < 0 and abs(cd) >= 0.5 * abs(pnl))
    return dict(verdict='SUPPORTED' if any(r['met'] for r in rows.values()) else 'NOT_SUPPORTED', markets=rows)


def h2(p):
    rows = {}
    for m in ('APR', 'PAID', 'SMART'):
        o = p[m]['opportunity']
        ask_trades = sum(n for k, n in o['by_side_class'].items() if k.startswith('ASK:'))
        base = sum(n for k, n in o['no_active_causes'].items()
                   if k == 'ASK:NO_DESIRED:NO_BASE_INVENTORY' or k.startswith('ASK:NO_DESIRED:BASE_BELOW_'))
        share = base / ask_trades if ask_trades else None
        rows[m] = dict(first_fill_side=p[m]['first_fill_side'], ask_side_trades=ask_trades, base_gap_trades=base, share=share,
                       met=p[m]['first_fill_side'] == 'BID' and share is not None and share >= 0.25)
    return dict(verdict='SUPPORTED' if sum(r['met'] for r in rows.values()) >= 2 else 'NOT_SUPPORTED', markets=rows)


def h3(p):
    rows = {}
    for m in MARKETS:
        b = p[m]['totals']['B_bps']
        share = p[m]['totals']['B_negative_notional_share']
        rows[m] = dict(evaluable=b['evaluable'], mean=b['mean'], ci95=b['ci95'], negative_notional_share=share,
                       met=b['evaluable'] and upper(b) < 0 and share >= 0.6,
                       contradicts=b['evaluable'] and upper(b) >= 0)          # interval contains or exceeds 0
    evaluable = [r for r in rows.values() if r['evaluable']]
    if not evaluable:
        verdict, note = 'NOT_EVALUABLE', 'no evaluable market'
    elif all(r['met'] for r in evaluable):
        verdict, note = 'SUPPORTED', None
    elif all(r['contradicts'] for r in evaluable):
        verdict, note = 'NOT_SUPPORTED', None
    else:
        verdict, note = 'NOT_EVALUABLE', 'markets disagree; the protocol defines no verdict for a mixed outcome (reported per market)'
    return dict(verdict=verdict, note=note, markets=rows)


def h4(p):
    rows = {m: dict(lifecycle_share=p[m]['opportunity']['lifecycle_share_of_all_trades'],
                    by_side=p[m]['opportunity']['lifecycle_share_of_hit_side_trades']) for m in MARKETS}
    for r in rows.values():
        r['met'] = r['lifecycle_share'] is not None and r['lifecycle_share'] >= 0.10
    return dict(verdict='SUPPORTED' if any(r['met'] for r in rows.values()) else 'NOT_SUPPORTED', markets=rows)


def h5(p):
    rows = {}
    for m in MARKETS:
        d = p[m]
        c, x = d['omitted_at_price_vs_through'], d['passive_crosses']
        rows[m] = dict(fills=d['totals']['fills'], through_share=d['through_share'],
                       omitted_minus_through_5s=c['difference'], omitted_ci95=c['ci95'], omitted_evaluable=c['evaluable'],
                       ii=bool(c['evaluable'] and c['ci95'] and c['ci95'][0] > 0),
                       crossed_never_filled_over_filled=x['never_filled_over_filled_orders'],
                       crossed_markout_5s=x['never_filled_markout_5s']['mean'], crossed_ci95=x['never_filled_markout_5s']['ci95'],
                       crossed_evaluable=x['never_filled_markout_5s']['evaluable'],
                       iii=bool(x['never_filled_over_filled_orders'] is not None and x['never_filled_over_filled_orders'] >= 0.1
                                and x['never_filled_markout_5s']['evaluable'] and upper(x['never_filled_markout_5s']) < 0))
    large = [m for m in MARKETS if rows[m]['fills'] >= 30]
    cond_i = all(rows[m]['through_share'] >= 0.8 for m in large)
    cond_ii = any(r['ii'] for r in rows.values())
    cond_iii = any(r['iii'] for r in rows.values())
    if cond_i and (cond_ii or cond_iii):
        verdict = 'SUPPORTED'
    elif not cond_i or all(rows[m]['omitted_evaluable'] and rows[m]['crossed_evaluable'] for m in large):
        verdict = 'NOT_SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    direction = [name for name, flag in (('MODEL_PESSIMISTIC_AT_PRICE', cond_ii), ('MODEL_OPTIMISTIC_PASSIVE_CROSS', cond_iii)) if flag]
    return dict(verdict=verdict, condition_i=cond_i, condition_ii=cond_ii, condition_iii=cond_iii, direction=direction, markets=rows)


def h6(p):
    rows = {m: dict(p[m]['reached_all_markout_5s'], at_price_only=p[m]['at_price_all_markout_5s']) for m in MARKETS}
    evaluable = {m: r for m, r in rows.items() if r['evaluable']}
    if any(lower(r) > 0 for r in evaluable.values()):
        verdict = 'NOT_SUPPORTED'
    elif evaluable and all(upper(r) < 0 for r in evaluable.values()):
        verdict = 'SUPPORTED'
    else:
        verdict = 'NOT_EVALUABLE'
    return dict(verdict=verdict, markets=rows)


def decide(p, verdicts, invariants_ok):
    trace = []
    if not invariants_ok:
        return 'REQUIRE_MODEL_CORRECTION', ['row 1: an invariant FAILED']
    trace.append('row 1: all invariants PASS')
    bounds = {m: dict(static_bound=float(p[m]['omitted_at_price_vs_through']['static_bound_quote'] or 0),
                      total_pnl=float(p[m]['totals']['quote']['total'])) for m in MARKETS}
    material = [m for m, b in bounds.items() if b['total_pnl'] < 0 and b['static_bound'] >= 0.5 * abs(b['total_pnl'])]
    if verdicts['H5']['verdict'] == 'SUPPORTED' and verdicts['H5']['condition_ii'] and material:
        return 'PRIORITIZE_EXECUTION_VALIDATION', trace + [f'row 2: material omitted at-price bound in {material}']
    trace.append(f"row 2: not met (H5 {verdicts['H5']['verdict']}, condition_ii {verdicts['H5']['condition_ii']}, "
                 f"static bound / |P&L| = { {m: round(b['static_bound'] / abs(b['total_pnl']), 4) for m, b in bounds.items()} })")
    if verdicts['H6']['verdict'] == 'SUPPORTED':
        return 'REQUIRE_INDEPENDENT_MARKET_DATA', trace + ['row 3: H6 SUPPORTED']
    trace.append(f"row 3: not met (H6 {verdicts['H6']['verdict']})")
    favourable = [m for m in MARKETS if p[m]['opportunity']['markout_print_5s_lifecycle']['evaluable']
                  and lower(p[m]['opportunity']['markout_print_5s_lifecycle']) > 0]
    if verdicts['H4']['verdict'] == 'SUPPORTED' and favourable:
        return 'PRIORITIZE_ORDER_LIFECYCLE_EXPERIMENT', trace + [f'row 4: H4 SUPPORTED and favourable lifecycle-gap markout in {favourable}']
    trace.append(f"row 4: not met (H4 {verdicts['H4']['verdict']}, favourable {favourable})")
    if verdicts['H1']['verdict'] == 'SUPPORTED':
        return 'PRIORITIZE_INVENTORY_POLICY_EXPERIMENT', trace + ['row 5: H1 SUPPORTED']
    return 'REQUIRE_INDEPENDENT_MARKET_DATA', trace + ['row 6: otherwise']


def robustness(p):
    """Checks reported next to the decision; they never change it."""
    return {m: dict(lifecycle_print=p[m]['opportunity']['markout_print_5s_lifecycle'],
                    lifecycle_touch=p[m]['opportunity']['markout_touch_5s_lifecycle'],
                    lifecycle_by_cause=p[m]['opportunity']['markout_print_5s_lifecycle_by_cause'],
                    no_active_other_causes=p[m]['opportunity']['markout_print_5s_no_active_other'],
                    all_trades_print=p[m]['opportunity']['markout_print_5s_all'],
                    all_trades_touch=p[m]['opportunity']['markout_touch_5s_all'],
                    crossed_never_filled_static_bound_quote=p[m]['passive_crosses']['never_filled_static_bound_quote'])
            for m in MARKETS}


def main(results):
    results = Path(results)
    raw = (HERE / 'PROTOCOL.json').read_bytes()
    all_runs = {(r, m): load(results, r, m) for r in RUNS for m in MARKETS}
    missing = [f'{r}/{m}' for (r, m), d in all_runs.items() if d is None]
    invariants = {f'{r}/{m}': d['invariants'] for (r, m), d in all_runs.items() if d is not None}
    invariants_ok = not missing and all(all(v.values()) for v in invariants.values())
    primary = {m: all_runs[('PRIMARY', m)] for m in MARKETS}
    verdicts = dict(H1=h1(primary), H2=h2(primary), H3=h3(primary), H4=h4(primary), H5=h5(primary), H6=h6(primary))
    decision, trace = decide(primary, verdicts, invariants_ok)
    reexecution = {}
    for m in MARKETS:
        path = results / 'reexecution' / 'PRIMARY' / f'{m}.json'
        if path.exists():
            data = json.loads(path.read_text(encoding='utf-8'))
            reexecution[m] = {k: v for k, v in data.items() if k != 'at_price_rows'}
        else:
            reexecution[m] = dict(instrument='NOT_RUN')
    out = dict(protocol_sha256=hashlib.sha256(raw).hexdigest(), missing_runs=missing,
               invariants={k: 'PASS' if all(v.values()) else 'FAIL' for k, v in invariants.items()},
               invariant_detail=invariants, hypotheses=verdicts, decision=decision, decision_trace=trace,
               robustness=robustness(primary), reexecution=reexecution)
    save(results / 'EVALUATION.json', out)
    print(json.dumps(dict(decision=decision, verdicts={k: v['verdict'] for k, v in verdicts.items()},
                          invariants_ok=invariants_ok, reexecution={m: r.get('instrument') for m, r in reexecution.items()}), sort_keys=True))


if __name__ == '__main__':
    main(sys.argv[1])
