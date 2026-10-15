"""ER05-SIM-01: consistency audit of the offline simulator inputs and conventions.

A book-vs-trade time alignment, B market impact of our fills, C trade-stream
completeness, D maker-only reject coherence. One streaming pass over the venue
catalog per market, in Paper's processing order; read-only; no replay.

    python -B -s -m research.ER05_SIM01_SIMULATOR_CONSISTENCY.audit --evidence E --dataset D --output OUT
"""
import argparse
from collections import Counter, defaultdict, deque
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import F, as_str
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import save
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import analyse_run, sha256

HERE = Path(__file__).parent
MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
FRESH_MS = 1000
REFLECTION_WINDOW_MS = 2000
PICKOFF_MS = 100


# ---------------------------------------------------------------------------
# Pure definitions (unit tested)
# ---------------------------------------------------------------------------

def hit_side(taker):
    return 'BID' if taker == 'SELL' else 'ASK'


def print_position(side, price, bid, ask):
    """Where a print on the hit side falls relative to a top (bid, ask)."""
    touch, opposite = (bid, ask) if side == 'BID' else (ask, bid)
    if price == touch:
        return 'AT_TOUCH'
    if (price >= opposite) if side == 'BID' else (price <= opposite):
        return 'OPPOSITE_SIDE'
    if (price < touch) if side == 'BID' else (price > touch):
        return 'BEYOND_TOUCH'
    return 'INSIDE_SPREAD'


def reflection(q0, new_quantity):
    return 'REFLECTED' if new_quantity < q0 else 'NOT_DECREASED'


def crosses(side, price, bid, ask):
    """A maker order would take liquidity: BID at or above the ask, ASK at or below the bid."""
    return price >= ask if side == 'BID' else price <= bid


def sweep_shift(prints, absorbed, our_price):
    """prints: [(price, quantity)] of one sweep in execution order (best to worst for the taker).
    Remove the quantity our orders absorbed from the deepest prints; return (historical end,
    counterfactual end, shift in bps of our price). Static arithmetic, no re-simulation."""
    historical = prints[-1][0]
    remaining = absorbed
    cf_end = None
    for price, quantity in reversed(prints):
        if remaining >= quantity:
            remaining -= quantity
            continue
        cf_end = price
        break
    if cf_end is None:                 # the whole sweep would have traded against us
        cf_end = our_price
    return historical, cf_end, float(abs(cf_end - historical) / our_price * 10000)


def quantile(values, q):
    values = sorted(v for v in values if v is not None)
    return None if not values else values[min(len(values) - 1, int(q * len(values)))]


# ---------------------------------------------------------------------------
# One market
# ---------------------------------------------------------------------------

def audit_market(run_dir, catalog_dir, dataset, parent):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    orders_doc = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    symbol, end_ms = summary['symbol'], summary['end_exchange_ms']
    exe = analyse_run(run_dir, catalog_dir, dataset, parent)
    fills = exe['fills']
    fills_by_trade = defaultdict(list)
    for f in fills:
        fills_by_trade[f['trade_id']].append(f)
    assessments = {a['client_order_id']: a for a in orders_doc['maker_arrivals']}
    arrivals = sorted(((o['arrival_at_ms'], o['client_order_id']) for o in orders_doc['orders'] if o['arrival_at_ms'] is not None))
    orders = {o['client_order_id']: o for o in orders_doc['orders']}

    levels = {'BID': {}, 'ASK': {}}
    tops = dict(OWNED=None, TICKER=None, PAPER=None)       # (time, bid, ask)
    pending = defaultdict(list)                             # (side, price) -> [trade record]
    expiry = deque()
    trades, arrival_rows, fill_rows = [], [], {}
    depth_pub = []
    a_index = 0

    def answer_arrivals(before_ms):
        nonlocal a_index
        while a_index < len(arrivals) and arrivals[a_index][0] < before_ms:
            t, client = arrivals[a_index]
            a_index += 1
            o = orders[client]
            side, price = o['side'], F(o['price'])
            row = dict(client_order_id=client, side=side, arrival_ms=t, status=assessments.get(client, {}).get('status'),
                       reason=assessments.get(client, {}).get('reason'), displayed_at_price=levels[side].get(price, Fraction(0)),
                       quantity=F(o['quantity']))
            for name in ('OWNED', 'TICKER'):
                top = tops[name]
                fresh = top is not None and 0 <= t - top[0] <= FRESH_MS
                row[f'{name.lower()}_fresh'] = fresh
                row[f'{name.lower()}_crosses'] = crosses(side, price, top[1], top[2]) if fresh else None
            a = assessments.get(client, {})
            used = 'UNKNOWN'
            for name in ('OWNED', 'TICKER'):
                top = tops[name]
                if top and a.get('top_exchange_ms') == top[0] and a.get('top_best_bid') is not None \
                        and F(a['top_best_bid']) == top[1] and F(a['top_best_ask']) == top[2]:
                    used = name
                    break
            row['paper_top_source'] = used
            arrival_rows.append(row)

    def expire(now_ms):
        while expiry and expiry[0][0] < now_ms:
            _, record = expiry.popleft()
            if record['reflection'] is None:
                record['reflection'] = 'NO_UPDATE'

    db = sqlite3.connect(Path(catalog_dir, 'venue.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    try:
        for (payload,) in db.execute('SELECT payload FROM events WHERE symbol=? AND t<=? ORDER BY t,priority,seq,item', (symbol, end_ms)):
            row = json.loads(payload)
            event, provenance = row['event'], row['provenance']
            t = event['exchange_timestamp_ms']
            expire(t)
            answer_arrivals(t)          # arrivals strictly before t saw every market event up to their own ms
            if provenance == 'NATIVE_TRADE_EXECUTION_TIME':
                side, price, qty = hit_side(event['taker_side']), F(event['price']), F(event['quantity'])
                record = dict(time_ms=t, trade_id=event['trade_id'], side=side, taker=event['taker_side'], price=price, quantity=qty,
                              publication_delay_ms=row['publication_exchange_ns'] // 1_000_000 - t, reflection=None, lag_ms=None)
                for name in ('PAPER', 'OWNED', 'TICKER'):
                    top = tops[name]
                    record[f'{name.lower()}_position'] = None if top is None else print_position(side, price, top[1], top[2])
                record['paper_top_age_ms'] = None if tops['PAPER'] is None else t - tops['PAPER'][0]
                q0 = levels[side].get(price)
                if q0 is None:
                    record['reflection'] = 'LEVEL_ABSENT'
                else:
                    record['q0'] = q0
                    pending[(side, price)].append(record)
                    expiry.append((t + REFLECTION_WINDOW_MS, record))
                if event['trade_id'] in fills_by_trade:
                    own = fills_by_trade[event['trade_id']][0]
                    ours = own['side']
                    touch = tops['OWNED'][1] if ours == 'BID' else tops['OWNED'][2]
                    fill_rows[event['trade_id']] = dict(touch_quantity=levels[ours].get(touch, Fraction(0)) if tops['OWNED'] else None)
                trades.append(record)
            elif provenance in ('ORIGINAL_NATIVE_DEPTH_LEVEL_PUBLICATION_PROXY', 'FIRST_ACTIVE_OWNED_SNAPSHOT_PUBLICATION_PROXY_FINITE_SEED'):
                side, price, qty = event['side'], F(event['price']), F(event['displayed_quantity'])
                for record in pending.pop((side, price), []):
                    if record['reflection'] is None and t - record['time_ms'] <= REFLECTION_WINDOW_MS:
                        record['reflection'] = reflection(record['q0'], qty)
                        record['lag_ms'] = t - record['time_ms']
                if qty == 0:
                    levels[side].pop(price, None)
                else:
                    levels[side][price] = qty
            else:
                top = (t, F(event['best_bid']), F(event['best_ask']))
                tops['PAPER'] = top
                if provenance == 'OWNED_TOP_PUBLICATION_PROXY':
                    if tops['OWNED'] is not None and t > tops['OWNED'][0]:
                        depth_pub.append(t - tops['OWNED'][0])
                    tops['OWNED'] = top
                else:
                    tops['TICKER'] = top
        answer_arrivals(end_ms + 1)
        expire(end_ms + REFLECTION_WINDOW_MS + 1)
    finally:
        db.close()
    for record in trades:
        if record['reflection'] is None:
            record['reflection'] = 'CENSORED_AT_END'

    # ---- sweeps (B2) -----------------------------------------------------------------------
    groups, current = [], []
    for record in trades:
        if current and (record['time_ms'] != current[-1]['time_ms'] or record['taker'] != current[-1]['taker']):
            groups.append(current)
            current = []
        current.append(record)
    if current:
        groups.append(current)
    fill_impact = []
    for group in groups:
        ours = [f for r in group for f in fills_by_trade.get(r['trade_id'], [])]
        if not ours:
            continue
        absorbed = sum((f['quantity'] for f in ours), Fraction(0))
        best = max(f['price'] for f in ours) if ours[0]['side'] == 'BID' else min(f['price'] for f in ours)
        hist, cf, shift = sweep_shift([(r['price'], r['quantity']) for r in group], absorbed, best)
        for f in ours:
            fill_impact.append(dict(fill_id=f['fill_id'], trade_id=f['trade_id'], side=f['side'], fill_ms=f['fill_ms'],
                                    notional=f['notional'], fill_over_print=f['quantity'] / f['print_quantity'],
                                    order_over_touch=None if not fill_rows.get(f['trade_id'], {}).get('touch_quantity') else
                                        F(orders[f['client_order_id']]['quantity']) / fill_rows[f['trade_id']]['touch_quantity'],
                                    sweep_prints=len(group), historical_end=hist, counterfactual_end=cf, shift_bps=shift,
                                    age_ms=f['age_ms'], pnl=f['A'] + f['B'] + f['C'] + f['D'] - f['fee'], C=f['C']))
    return dict(symbol=symbol, trades=trades, arrivals=arrival_rows, fills=fill_impact, exe=exe, depth_publication_intervals=depth_pub,
                orders=orders, assessments=assessments)


# ---------------------------------------------------------------------------
# Aggregation and verdicts
# ---------------------------------------------------------------------------

def share(rows, predicate):
    rows = list(rows)
    return None if not rows else sum(1 for r in rows if predicate(r)) / len(rows)


def summarise_market(result):
    trades, arrivals, fills, exe = result['trades'], result['arrivals'], result['fills'], result['exe']
    positions = {name: dict(Counter(r[f'{name}_position'] for r in trades)) for name in ('paper', 'owned', 'ticker')}
    stale_spread = share(trades, lambda r: r['paper_position'] in ('INSIDE_SPREAD', 'OPPOSITE_SIDE'))
    reflected = [r for r in trades if r['reflection'] == 'REFLECTED']
    with_level = [r for r in trades if r['reflection'] in ('REFLECTED', 'NOT_DECREASED', 'NO_UPDATE')]
    lags = [r['lag_ms'] for r in reflected]
    A = dict(trades=len(trades), positions=positions, inside_or_opposite_vs_paper_top=stale_spread,
             paper_top_stale_share=share(trades, lambda r: r['paper_top_age_ms'] is None or r['paper_top_age_ms'] > FRESH_MS),
             reflection=dict(Counter(r['reflection'] for r in trades)), reflected=len(reflected),
             reflection_lag_ms=dict(p10=quantile(lags, .1), median=quantile(lags, .5), p90=quantile(lags, .9), max=quantile(lags, 1.0)),
             no_update_share_of_existing_level=share(with_level, lambda r: r['reflection'] == 'NO_UPDATE'),
             trade_publication_delay_ms=dict(median=quantile([r['publication_delay_ms'] for r in trades], .5),
                                             p90=quantile([r['publication_delay_ms'] for r in trades], .9)),
             depth_publication_interval_ms=dict(median=quantile(result['depth_publication_intervals'], .5),
                                                p90=quantile(result['depth_publication_intervals'], .9)))
    notional = sum((f['notional'] for f in fills), Fraction(0))
    shortened = [f for f in fills if f['shift_bps'] > 0]
    B = dict(fills=len(fills), notional=as_str(notional),
             fill_over_print_median=quantile([float(f['fill_over_print']) for f in fills], .5),
             whole_print_absorbed_share=share(fills, lambda f: f['fill_over_print'] == 1),
             order_over_touch_median=quantile([float(f['order_over_touch']) for f in fills if f['order_over_touch'] is not None], .5),
             order_over_level_at_arrival_median=quantile([float(r['quantity'] / r['displayed_at_price']) for r in arrivals
                                                          if r['displayed_at_price'] > 0], .5),
             arrivals_at_empty_level_share=share(arrivals, lambda r: r['displayed_at_price'] == 0),
             sweep_shortened_notional_share=None if not notional else float(sum((f['notional'] for f in shortened), Fraction(0)) / notional),
             sweep_shortened_fills=len(shortened),
             shift_bps_weighted_mean=None if not notional else float(sum((f['notional'] * F(f['shift_bps']) for f in fills), Fraction(0)) / notional),
             C_of_shortened_fills_quote=as_str(sum((f['C'] for f in shortened), Fraction(0))),
             static_C_bias_bound_quote=as_str(sum((f['notional'] * F(f['shift_bps']) / 10000 for f in shortened), Fraction(0))))
    both = [r for r in arrivals if r['owned_fresh'] and r['ticker_fresh']]
    def disagrees(r):
        other = 'ticker' if r['paper_top_source'] == 'OWNED' else 'owned' if r['paper_top_source'] == 'TICKER' else None
        if other is None or r['status'] not in ('CROSSED', 'PASSIVE'):
            return False
        return (r['status'] == 'CROSSED') != bool(r[f'{other}_crosses'])
    pick = [f for f in fills if f['age_ms'] <= PICKOFF_MS]
    total_pnl = exe['money']['equity_change']
    D = dict(arrivals=len(arrivals), status=dict(Counter(r['status'] for r in arrivals)),
             paper_top_source=dict(Counter(r['paper_top_source'] for r in arrivals)), both_sources_fresh=len(both),
             disagree=sum(1 for r in both if disagrees(r)), disagree_share=share(both, disagrees),
             disagree_detail=dict(Counter(f"{r['status']}:{r['paper_top_source']}" for r in both if disagrees(r))),
             owned_vs_ticker_cross_mismatch=share(both, lambda r: r['owned_crosses'] != r['ticker_crosses']),
             pickoff_fills=len(pick), pickoff_notional=as_str(sum((f['notional'] for f in pick), Fraction(0))),
             pickoff_pnl_quote=as_str(sum((f['pnl'] for f in pick), Fraction(0))), total_pnl_quote=as_str(total_pnl),
             pickoff_share_of_abs_pnl=None if total_pnl == 0 else float(abs(sum((f['pnl'] for f in pick), Fraction(0))) / abs(total_pnl)))
    return dict(symbol=result['symbol'], A=A, B=B, D=D)


def verdicts(markets, capture):
    A = {}
    for m, s in markets.items():
        a = s['A']
        A[m] = dict(evaluable=a['reflected'] >= 30, material=(a['reflection_lag_ms']['median'] is not None and a['reflection_lag_ms']['median'] >= 150)
                    or (a['inside_or_opposite_vs_paper_top'] or 0) >= 0.05)
    a_verdict = ('NOT_EVALUABLE' if not any(x['evaluable'] for x in A.values())
                 else 'MATERIAL' if any(x['material'] for x in A.values()) else 'MINOR')
    B = {m: dict(evaluable=s['B']['fills'] >= 30,
                 material=s['B']['fills'] >= 30 and ((s['B']['sweep_shortened_notional_share'] or 0) >= 0.25
                                                    or (s['B']['order_over_touch_median'] or 0) >= 1)) for m, s in markets.items()}
    b_verdict = 'NOT_EVALUABLE' if not any(x['evaluable'] for x in B.values()) else 'MATERIAL' if any(x['material'] for x in B.values()) else 'MINOR'
    transport = 'PASS' if (capture['status'] == 'COMPLETE' and capture['recovery_attempts'] == 0 and capture['dropped'] == 0
                           and capture['rejected'] == 0) else 'FAIL'
    content = 'MATERIAL' if any((s['A']['no_update_share_of_existing_level'] or 0) >= 0.10 for s in markets.values()) else 'NOT_EVALUABLE'
    D = {m: dict(material=(s['D']['disagree_share'] or 0) >= 0.10 or (float(s['D']['total_pnl_quote']) < 0 and (s['D']['pickoff_share_of_abs_pnl'] or 0) >= 0.25))
         for m, s in markets.items()}
    d_verdict = 'MATERIAL' if any(x['material'] for x in D.values()) else 'MINOR'
    if transport == 'FAIL':
        overall = 'NOT_EVALUABLE'
    elif a_verdict == 'MATERIAL' or d_verdict == 'MATERIAL' or content == 'MATERIAL':
        overall = 'REQUIRES_MODEL_CORRECTION'
    else:
        overall = 'FIT_WITH_DOCUMENTED_BIASES'
    return dict(A=dict(verdict=a_verdict, markets=A), B=dict(verdict=b_verdict, markets=B),
                C=dict(transport=transport, content=content, capture=capture), D=dict(verdict=d_verdict, markets=D), overall=overall)


def capture_health(dataset):
    s = json.loads((Path(dataset) / 'SUMMARY.json').read_text(encoding='utf-8'))
    cap = s['capture']
    return dict(status=cap['status'], recovery_attempts=sum(cap['recovery_attempts'].values()),
                breaker_trips=sum(cap['breaker_trips'].values()), dropped=cap['recorder_health']['dropped_event_count'],
                rejected=cap['recorder_health']['rejected_event_count'], feed_completeness=s.get('feed_completeness'))


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def cell(v):
    if isinstance(v, Fraction):
        return f'{float(v):.10g}'
    if isinstance(v, float):
        return f'{v:.4f}'
    return '' if v is None else str(v)


def write_rows(path, columns, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(columns)
        for r in rows:
            w.writerow([cell(r.get(c)) for c in columns])


TRADE_COLUMNS = ['time_ms', 'trade_id', 'side', 'price', 'quantity', 'paper_position', 'owned_position', 'ticker_position',
                 'paper_top_age_ms', 'reflection', 'lag_ms', 'publication_delay_ms']
FILL_COLUMNS = ['fill_id', 'trade_id', 'side', 'fill_ms', 'notional', 'fill_over_print', 'order_over_touch', 'sweep_prints',
                'historical_end', 'counterfactual_end', 'shift_bps', 'age_ms', 'pnl', 'C']
ARRIVAL_COLUMNS = ['client_order_id', 'side', 'arrival_ms', 'status', 'reason', 'paper_top_source', 'owned_fresh', 'owned_crosses',
                   'ticker_fresh', 'ticker_crosses', 'displayed_at_price', 'quantity']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('--evidence', '--dataset', '--output'):
        parser.add_argument(name, required=True)
    parser.add_argument('--markets', nargs='+', default=list(MARKETS))
    args = parser.parse_args(argv)
    raw = (HERE / 'PROTOCOL.json').read_bytes()
    protocol = json.loads(raw)
    root = HERE.parent.parent
    for key in ('exe01_protocol', 'e3b4_protocol'):
        if sha256(root / protocol['references'][key]['path']) != protocol['references'][key]['sha256']:
            raise ValueError(f'{key} hash mismatch')
    exe_protocol = json.loads((root / protocol['references']['exe01_protocol']['path']).read_text(encoding='utf-8'))
    parent = json.loads((root / protocol['references']['e3b4_protocol']['path']).read_text(encoding='utf-8'))
    evidence, out = Path(args.evidence), Path(args.output)
    if sha256(evidence / 'catalog' / 'CATALOG.json') != exe_protocol['evidence']['catalog_json_sha256']:
        raise ValueError('catalog hash mismatch')
    markets = {}
    for market in args.markets:
        started = time.time()
        run_dir = evidence / 'runs_seed0' / 'PRIMARY' / market
        for name, file in (('summary', 'SUMMARY.json'), ('orders', 'ORDERS.json'), ('trace', 'TRACE.jsonl.gz')):
            if sha256(run_dir / file) != exe_protocol['evidence']['runs']['PRIMARY'][market][name]:
                raise ValueError(f'{market}/{file} hash mismatch')
        result = audit_market(run_dir, evidence / 'catalog', args.dataset, parent)
        markets[market] = summarise_market(result)
        target = out / 'runs' / market
        target.mkdir(parents=True, exist_ok=True)
        save(target / 'SIM.json', markets[market])
        write_rows(target / 'TRADES_ALIGNMENT.csv', TRADE_COLUMNS, result['trades'])
        write_rows(target / 'FILLS_IMPACT.csv', FILL_COLUMNS, result['fills'])
        write_rows(target / 'ARRIVALS.csv', ARRIVAL_COLUMNS, result['arrivals'])
        print(json.dumps(dict(market=market, trades=len(result['trades']), fills=len(result['fills']), arrivals=len(result['arrivals']),
                              seconds=round(time.time() - started, 1)), sort_keys=True), flush=True)
    if set(markets) == set(MARKETS):
        result = dict(protocol_sha256=hashlib.sha256(raw).hexdigest(), **verdicts(markets, capture_health(args.dataset)))
        save(out / 'EVALUATION.json', result)
        print(json.dumps(dict(overall=result['overall'], A=result['A']['verdict'], B=result['B']['verdict'],
                              C=[result['C']['transport'], result['C']['content']], D=result['D']['verdict']), sort_keys=True))


if __name__ == '__main__':
    main()
