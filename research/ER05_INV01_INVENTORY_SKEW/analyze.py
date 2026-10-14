"""ER05-INV-01 paired analysis: E3B-4 PRIMARY (skew 0) versus SKEW_030, same data and assumptions.

    python -B -s -m research.ER05_INV01_INVENTORY_SKEW.analyze --input D --catalog C --baseline-runs B --skew-runs S --output OUT
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.analyze import compare, write_fills
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.audit import audit_run
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import F, analyse_run, as_str, distribution
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import read_trace, save

HERE = Path(__file__).parent
PARENT = HERE.parent / 'ER05_E3B4_ECONOMIC_DIAGNOSTICS' / 'PROTOCOL.json'
NEAR_MAX = Fraction(85, 100)
BUCKETS = (('ENTRY', Fraction(0), Fraction(1, 4)), ('BALANCED', Fraction(1, 4), Fraction(3, 4)), ('EXCESS', Fraction(3, 4), Fraction(2)))


def bucket(ratio):
    return next(name for name, lo, hi in BUCKETS if lo <= ratio < hi)


def behaviour(run_dir):
    """Per-decision inventory ratio, quote distances by inventory bucket, fill buckets, quarters."""
    decisions, fill_bucket = [], {}
    distance = defaultdict(lambda: defaultdict(list))
    for r in read_trace(Path(run_dir) / 'TRACE.jsonl.gz'):
        if r['kind'] == 'DECISION':
            m, acc = r['view']['market'], r['accounting']
            mid = (F(m['best_bid']) + F(m['best_ask'])) / 2
            base, quote = F(acc['base_quantity']), F(acc['quote_quantity'])
            equity = quote + base * mid
            ratio = base * mid / equity if equity else Fraction(0)
            q = r['decision']['quote_decision'] or {}
            for side, key, touch in (('BID', 'bids', F(m['best_bid'])), ('ASK', 'asks', F(m['best_ask']))):
                levels = q.get(key) or []
                if levels:
                    best = F(levels[0]['price'])
                    distance[bucket(ratio)][side].append(float((touch - best if side == 'BID' else best - touch) / mid * 10000))
            decisions.append((r['cutoff_local_ns'], ratio, equity, base * mid))
        elif r['kind'] == 'FEEDBACK' and r['applied_fill_id'] is not None:
            before = r['accounting_before']
            base, quote = F(before['base_quantity']), F(before['quote_quantity'])
            price = F(r['response']['fill_price'])
            total = base * price + quote
            fill_bucket[r['applied_fill_id']] = bucket(base * price / total if total else Fraction(0))
    n = len(decisions)
    quarters = []
    for i in range(4):
        lo, hi = decisions[i * n // 4], decisions[min(n - 1, (i + 1) * n // 4)]
        quarters.append(as_str(hi[2] - lo[2]))
    ratios = [d[1] for d in decisions]
    return dict(decisions=n,
        near_max_decisions=sum(1 for x in ratios if x >= NEAR_MAX),
        mean_ratio=as_str(sum(ratios, Fraction(0)) / n), max_ratio=as_str(max(ratios)),
        decisions_by_bucket=dict(Counter(bucket(x) for x in ratios)),
        mean_exposure_at_mid=as_str(sum((d[3] for d in decisions), Fraction(0)) / n),
        quote_distance_from_touch_bps={b: {s: distribution(v) for s, v in sides.items()} for b, sides in sorted(distance.items())},
        equity_change_by_quarter=quarters,
        series=[[d[0], as_str(d[1], 6), as_str(d[2], 6)] for d in decisions[::10]]), fill_bucket


def fills_by_bucket(fill_rows, fill_bucket):
    out = {}
    for name, _, _ in BUCKETS:
        rows = [r for r in fill_rows if fill_bucket.get(r['fill_id']) == name]
        out[name] = dict(fills=len(rows), by_side=dict(Counter(r['side'] for r in rows)),
            notional=as_str(sum((Fraction(r['price']) * Fraction(r['quantity']) for r in rows), Fraction(0))),
            markout_5s_bps=distribution([float(r['markout_execution_bps']['5']) for r in rows if r['markout_execution_bps']['5'] is not None],
                                        [float(Fraction(r['price']) * Fraction(r['quantity'])) for r in rows if r['markout_execution_bps']['5'] is not None]))
    return out


def first_fill_s(fill_rows, first_exchange_ms):
    return None if not fill_rows else round((min(r['exchange_ms'] for r in fill_rows) - first_exchange_ms) / 1000)


def evaluate(market, base, skew, base_beh, skew_beh):
    e0, e1 = base['economics'], skew['economics']
    A = (F(e1['residual_exposure_at_mid']) < F(e0['residual_exposure_at_mid'])
         and skew_beh['near_max_decisions'] <= base_beh['near_max_decisions'])
    R = F(e1['max_drawdown']) < F(e0['max_drawdown'])
    E = F(e1['total_pnl']) >= F(e0['total_pnl'])
    reasons0, reasons1 = set(base['inventory']['risk_reasons']), set(skew['inventory']['risk_reasons'])
    hard_stops = skew['inventory']['risk_actions'].get('HARD_STOP', 0) - 1          # one is the final kill
    Fl = hard_stops <= 0 and reasons1 <= reasons0 and skew['execution']['fills'] * 2 >= base['execution']['fills']
    return dict(A_accumulation_improved=A, R_drawdown_improved=R, E_pnl_not_worse=E, F_no_new_failure=Fl,
                new_risk_reasons=sorted(reasons1 - reasons0), extra_hard_stops=max(0, hard_stops))


def decide(evaluations, complete):
    if not complete:
        return 'NOT_EVALUABLE'
    a, p = evaluations['APR'], evaluations['PAID']
    if all(e[k] for e in (a, p) for k in ('A_accumulation_improved', 'R_drawdown_improved', 'E_pnl_not_worse', 'F_no_new_failure')):
        return 'PROMISING'
    if (not a['A_accumulation_improved'] and not p['A_accumulation_improved']) or \
       all(not e['E_pnl_not_worse'] and not e['R_drawdown_improved'] for e in (a, p)):
        return 'NOT_PROMISING'
    return 'MIXED'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('--input', '--catalog', '--baseline-runs', '--skew-runs', '--output'):
        parser.add_argument(name, required=True)
    args = parser.parse_args(argv)
    protocol_raw = (HERE / 'PROTOCOL.json').read_bytes()
    protocol = json.loads(protocol_raw)
    parent = json.loads(PARENT.read_text(encoding='utf-8'))
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    result, complete = dict(protocol_sha256=hashlib.sha256(protocol_raw).hexdigest(), markets={}), True
    for symbol in protocol['cohort']:
        market = symbol.split('/')[0]
        base_dir, skew_dir = Path(args.baseline_runs) / market, Path(args.skew_runs) / market
        expected = protocol['baseline']['runs'][market]['summary_sha256']
        if hashlib.sha256((base_dir / 'SUMMARY.json').read_bytes()).hexdigest() != expected:
            raise ValueError('baseline run differs from the hash frozen in the protocol: ' + market)
        if not (skew_dir / 'SUMMARY.json').exists():
            result['markets'][market] = dict(status='NOT_EVALUABLE', reason='SKEW_030 run missing or failed')
            complete = complete and market not in ('APR', 'PAID')
            continue
        analyses, behaviours, buckets = {}, {}, {}
        for name, run_dir, proto in (('baseline', base_dir, parent), ('skew', skew_dir, protocol)):
            audit = audit_run(run_dir, args.input, proto)
            analysis, fill_rows, _ = analyse_run(run_dir, args.catalog, proto, args.input)
            analysis['audit'] = audit
            beh, fill_bucket = behaviour(run_dir)
            first_ms = (proto['session']['first_publication_exchange_ns'] + proto['timing_scenarios']['T1000']['anchor_offset_ns']
                        + proto['session']['first_decision_offset_ms'] * 1_000_000) // 1_000_000
            beh['first_fill_after_s'] = first_fill_s(fill_rows, first_ms)
            beh['fills_by_inventory_bucket'] = fills_by_bucket(fill_rows, fill_bucket)
            analyses[name], behaviours[name] = analysis, beh
            target = out / 'runs' / name / market
            target.mkdir(parents=True, exist_ok=True)
            save(target / 'ANALYSIS.json', dict(analysis, behaviour={k: v for k, v in beh.items() if k != 'series'}))
            save(target / 'SERIES.json', dict(series=beh['series']))
            write_fills(target / 'FILLS.csv', fill_rows)
            if audit['status'] != 'PASS' and market in ('APR', 'PAID'):
                complete = False
        pair = compare(base_dir, skew_dir, analyses['baseline'], analyses['skew'])
        evaluation = evaluate(market, analyses['baseline'], analyses['skew'], behaviours['baseline'], behaviours['skew'])
        result['markets'][market] = dict(status='COMPLETE', role='primary' if market in ('APR', 'PAID') else 'secondary',
            audits=[analyses['baseline']['audit']['status'], analyses['skew']['audit']['status']],
            comparison=pair, evaluation=evaluation)
        print(json.dumps(dict(market=market, audits=result['markets'][market]['audits'], evaluation=evaluation), sort_keys=True), flush=True)
    evaluations = {m: v['evaluation'] for m, v in result['markets'].items() if v.get('status') == 'COMPLETE'}
    result['decision'] = decide(evaluations, complete and {'APR', 'PAID'} <= set(evaluations))
    save(out / 'PAIRED.json', result)
    print(json.dumps(dict(decision=result['decision']), sort_keys=True))


if __name__ == '__main__':
    main()
