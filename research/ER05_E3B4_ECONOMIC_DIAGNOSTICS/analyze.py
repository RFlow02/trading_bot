"""Audit, measure and compare every ER05-E3B-4 run; write compact results.

    python -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.analyze --protocol P --input D --catalog C --runs R --output OUT
"""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path

from .audit import audit_run
from .economics import analyse_run, F, as_str
from .runner import load_protocol, read_trace, save
from .tables import tables

MARKETS = ('APR', 'PAID', 'SMART', 'ETH')


def run_dirs(root, protocol):
    for scenario in protocol['runs']:
        for market in MARKETS:
            path = Path(root) / scenario / market
            yield scenario, market, path


def decisions_and_fills(run_dir):
    decisions, fills = [], []
    for record in read_trace(Path(run_dir) / 'TRACE.jsonl.gz'):
        if record['kind'] == 'DECISION':
            commands = tuple((c['command']['command_type'], c['order']['side'], c['order']['price'], c['order']['original_quantity'])
                             for c in record['decision']['oms_result']['prepared_commands'])
            acc = record['accounting']
            decisions.append((record['cutoff_local_ns'], commands, (acc['base_quantity'], acc['quote_quantity'])))
        elif record['kind'] == 'FEEDBACK' and record['applied_fill_id'] is not None:
            r = record['response']
            fills.append((record['cause']['event']['trade_id'], r['fill_price'], r['fill_quantity'], record['generated_exchange_ns']))
    return decisions, fills


def compare(a_dir, b_dir, a_analysis, b_analysis):
    """Paired comparison: where programs diverge and through which mechanism."""
    a_dec, a_fills = decisions_and_fills(a_dir)
    b_dec, b_fills = decisions_and_fills(b_dir)
    first = dict(commands=None, accounting=None)
    common_cutoffs = 0
    b_map = {c: (cmd, acc) for c, cmd, acc in b_dec}
    for cutoff, cmd, acc in a_dec:
        if cutoff not in b_map:
            continue
        common_cutoffs += 1
        if first['commands'] is None and b_map[cutoff][0] != cmd:
            first['commands'] = cutoff
        if first['accounting'] is None and b_map[cutoff][1] != acc:
            first['accounting'] = cutoff
    key = lambda f: (f[0], f[1], f[2])
    a_keys, b_keys = Counter(map(key, a_fills)), Counter(map(key, b_fills))
    common = sum((a_keys & b_keys).values())
    first_fill = next((i for i, (x, y) in enumerate(zip(a_fills, b_fills)) if key(x) != key(y)), None)
    if first_fill is None and len(a_fills) != len(b_fills):
        first_fill = min(len(a_fills), len(b_fills))
    def decomposition(analysis):
        d = analysis['reconciliation']['decomposition'] or {}
        return {k: d.get(k) for k in ('equity_change', 'spread_capture', 'inventory_movement', 'fees')}
    da, db = decomposition(a_analysis), decomposition(b_analysis)
    delta = {k: None if da.get(k) is None or db.get(k) is None else as_str(F(db[k]) - F(da[k])) for k in da}
    return dict(common_decision_cutoffs=common_cutoffs, first_divergent_command_cutoff=first['commands'],
                first_divergent_accounting_cutoff=first['accounting'], fills=[len(a_fills), len(b_fills)],
                common_fills_by_trade_price_quantity=common, first_divergent_fill_index=first_fill,
                decomposition=dict(a=da, b=db, b_minus_a=delta),
                commands=dict(a=a_analysis['execution']['commands'], b=b_analysis['execution']['commands']),
                mean_reserved_quote=[a_analysis['inventory']['mean_reserved_quote'], b_analysis['inventory']['mean_reserved_quote']],
                max_exposure=[a_analysis['inventory']['max_exposure_at_mid'], b_analysis['inventory']['max_exposure_at_mid']],
                risk=[a_analysis['inventory']['risk_actions'], b_analysis['inventory']['risk_actions']])


def write_fills(path, rows):
    if not rows:
        return
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f, lineterminator='\n')
        header = [k for k in rows[0] if k != 'markout_execution_bps'] + ['markout_1s_bps', 'markout_5s_bps', 'markout_30s_bps']
        writer.writerow(header)
        for r in rows:
            m = r['markout_execution_bps']
            writer.writerow([r[k] for k in header[:-3]] + [m['1'], m['5'], m['30']])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('--protocol', '--input', '--catalog', '--runs', '--output'):
        parser.add_argument(name, required=True)
    args = parser.parse_args(argv)
    protocol, protocol_sha = load_protocol(args.protocol)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    analyses, audits, statuses = {}, {}, {}
    for scenario, market, path in run_dirs(args.runs, protocol):
        target = out / 'runs' / scenario / market
        target.mkdir(parents=True, exist_ok=True)
        summary_path = path / 'SUMMARY.json'
        if not summary_path.exists():
            failure = path / 'PARTIAL_FAILURE.json'
            statuses[(scenario, market)] = json.loads(failure.read_text(encoding='utf-8')) if failure.exists() else dict(status='MISSING')
            save(target / 'STATUS.json', statuses[(scenario, market)] if not failure.exists() else
                 {k: v for k, v in statuses[(scenario, market)].items() if k != 'evidence'})
            continue
        summary = json.loads(summary_path.read_text(encoding='utf-8'))
        if summary['protocol_sha256'] != protocol_sha:
            raise ValueError('run produced under another protocol: ' + str(path))
        audit = audit_run(path, args.input, protocol)
        analysis, fill_rows, series = analyse_run(path, args.catalog, protocol, args.input)
        analysis['audit'] = audit
        analysis['run_hashes'] = dict(trace_sha256=summary['trace_sha256'],
            summary_sha256=hashlib.sha256(summary_path.read_bytes()).hexdigest(),
            orders_sha256=hashlib.sha256((path / 'ORDERS.json').read_bytes()).hexdigest())
        analysis['counts'] = summary['counts']
        save(target / 'ANALYSIS.json', analysis)
        save(target / 'EQUITY_SERIES.json', series)
        write_fills(target / 'FILLS.csv', fill_rows)
        analyses[(scenario, market)] = analysis
        audits[(scenario, market)] = audit['status']
        statuses[(scenario, market)] = dict(status=summary['status'])
        print(json.dumps(dict(scenario=scenario, market=market, audit=audit['status'],
                              fills=analysis['execution']['fills'], pnl=analysis['economics']['total_pnl']), sort_keys=True), flush=True)
    comparisons = {}
    for name, (a, b) in dict(fees=('PRIMARY', 'FEE_STRESS'), timing_fast=('PRIMARY', 'TIMING_FAST'),
                             timing_slow=('PRIMARY', 'TIMING_SLOW')).items():
        for market in MARKETS:
            if (a, market) in analyses and (b, market) in analyses:
                comparisons[f'{name}:{market}'] = compare(Path(args.runs) / a / market, Path(args.runs) / b / market,
                                                          analyses[(a, market)], analyses[(b, market)])
    save(out / 'COMPARISONS.json', comparisons)
    save(out / 'RUN_STATUS.json', {f'{s}:{m}': dict(run=v.get('status'), audit=audits.get((s, m)),
         error=v.get('error')) for (s, m), v in statuses.items()})
    (out / 'TABLES.md').write_text(tables(analyses, comparisons, statuses), encoding='utf-8', newline='\n')
    print(json.dumps(dict(protocol_sha256=protocol_sha, runs=len(statuses), analysed=len(analyses)), sort_keys=True))


if __name__ == '__main__':
    main()
