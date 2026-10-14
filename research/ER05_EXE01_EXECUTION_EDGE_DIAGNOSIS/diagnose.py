"""ER05-EXE-01: execution mechanism and economic edge of completed E3B-4 runs.

Read-only over owner outputs (TRACE, ORDERS, SUMMARY) and the venue catalog, used
ex post. Nothing feeds a decision. Money identities use Fraction; floats appear only
in descriptive statistics. No fill is invented and no fill probability is assigned:
unfilled events carry selection evidence (markouts at our price), never P&L.

    python -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose \
        --evidence E --dataset D --output OUT [--runs PRIMARY TIMING_FAST ...]
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import random
import sqlite3
import time

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import (F, as_str, block_bootstrap_mean, ledger,
    mid_at_or_before, mid_before, no_ask_reason, sign)
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import read_trace, save

HERE = Path(__file__).parent
NS = 1_000_000
HORIZONS_S = (1, 5, 30)
BLOCK_MS, RESAMPLES, SEED = 300_000, 2000, 20261015
MIN_EVENTS, MIN_BLOCKS = 30, 3
REACHED = ('FILLED_THROUGH', 'FILLED_AT_PRICE', 'AT_PRICE_UNKNOWN_QUEUE', 'AT_PRICE_QUEUE_AHEAD', 'THROUGH_NOT_FILLED')
OMITTED_AT_PRICE = ('AT_PRICE_UNKNOWN_QUEUE', 'AT_PRICE_QUEUE_AHEAD')
LIFECYCLE = ('IN_FLIGHT', 'MAKER_REJECTED', 'NOT_PLACED:recent_reject_cooldown', 'NOT_PLACED:risk_veto:REJECT_BURST')
RISK_ACTIONS = {0: 'ALLOW', 1: 'DEGRADE', 2: 'VETO_NEW_ORDERS', 3: 'HARD_STOP'}


# ---------------------------------------------------------------------------
# Pure helpers (unit tested)
# ---------------------------------------------------------------------------

def fill_class(side, price, print_price):
    """THROUGH when the print is strictly worse for the taker than our price, AT_PRICE when equal."""
    if print_price == price:
        return 'AT_PRICE'
    through = print_price < price if side == 'BID' else print_price > price
    if not through:
        raise ValueError('print does not reach the order price')
    return 'THROUGH'


def decompose(side, quantity, price, mid_arrival, mid_fill, mid_after, final_mark):
    """Exact per-fill split: A quote edge + B selection + C post-fill + D holding = s*q*(final - price)."""
    s = sign(side)
    return dict(A=s * quantity * (mid_arrival - price), B=s * quantity * (mid_fill - mid_arrival),
                C=s * quantity * (mid_after - mid_fill), D=s * quantity * (final_mark - mid_after))


def distance_bucket(bps):
    if bps < 0:
        return 'INSIDE'
    if bps == 0:
        return 'AT_TOUCH'
    return 'NEAR' if bps <= 10 else 'DEEP'


def age_bucket(ms):
    return '0-500' if ms < 500 else '500-2000' if ms < 2000 else '2000+'


def trend_class(value):
    return 'ADVERSE' if value < 0 else 'NEUTRAL' if value == 0 else 'FAVOURABLE'


def tercile_edges(values):
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[len(ordered) // 3], ordered[2 * len(ordered) // 3]


def tercile(value, edges):
    return 'LOW' if value < edges[0] else 'MID' if value < edges[1] else 'HIGH'


def classify_reach(side, print_price, best_price):
    """Reach of a print relative to our best resting price on the side it hits."""
    if best_price is None:
        return 'NO_ACTIVE_ORDER'
    gap = (best_price - print_price) if side == 'BID' else (print_price - best_price)
    return 'THROUGH' if gap > 0 else 'AT_PRICE' if gap == 0 else 'NOT_REACHED'


def classify_event(side, print_price, best_price, fill_classes, unmodeled):
    """Opportunity class of one native trade (protocol definitions, first match wins)."""
    if fill_classes:
        return 'FILLED_AT_PRICE' if set(fill_classes) == {'AT_PRICE'} else 'FILLED_THROUGH'
    if unmodeled:
        return 'AT_PRICE_UNKNOWN_QUEUE'
    reach = classify_reach(side, print_price, best_price)
    return {'THROUGH': 'THROUGH_NOT_FILLED', 'AT_PRICE': 'AT_PRICE_QUEUE_AHEAD'}.get(reach, reach)


def gap_cause(in_flight, latest, filled_recently):
    """Why no order rested on a side: protocol priority order. latest is the side view of the last decision."""
    if in_flight:
        return 'IN_FLIGHT'
    if latest is None:
        return 'BEFORE_FIRST_ORDER'
    if latest['rejected']:
        return 'MAKER_REJECTED'
    if latest['desired'] and latest['blocked']:
        return 'NOT_PLACED:' + latest['blocked'].most_common(1)[0][0]
    if not latest['desired']:
        return 'NO_DESIRED:' + latest['no_desired_cause']
    if filled_recently:
        return 'FILLED_NOT_REPLACED'
    return 'OTHER'


def first_cross(side, price, start_ms, end_ms, times, bids, asks):
    """First owned top in (start, end] whose opposite touch reaches a resting order's price."""
    i = bisect_right(times, start_ms)
    while i < len(times) and times[i] <= end_ms:
        if (asks[i] <= price) if side == 'BID' else (bids[i] >= price):
            return times[i]
        i += 1
    return None


def bps_markout(side, price, future_mid):
    return None if future_mid is None else float(sign(side) * (future_mid - price) / price * 10000)


def weighted_mean(items):
    den = sum(w for _, _, w in items)
    return None if not items or den == 0 else sum(v * w for _, v, w in items) / den


def group_stats(items):
    """items (time_ms, value, weight): weighted mean, blocks, bootstrap CI when evaluable."""
    blocks = len({t // BLOCK_MS for t, _, _ in items})
    evaluable = len(items) >= MIN_EVENTS and blocks >= MIN_BLOCKS
    out = dict(n=len(items), blocks=blocks, mean=weighted_mean(items), evaluable=evaluable, ci95=None)
    if evaluable:
        boot = block_bootstrap_mean(items, BLOCK_MS, RESAMPLES, SEED)
        out['ci95'] = [boot['p025'], boot['p975']]
    return out


def bootstrap_difference(a, b, block_ms=BLOCK_MS, resamples=RESAMPLES, seed=SEED):
    """Weighted mean(a) - mean(b); joint resampling of the union of time blocks."""
    blocks = defaultdict(lambda: ([], []))
    for t, v, w in a:
        blocks[t // block_ms][0].append((v, w))
    for t, v, w in b:
        blocks[t // block_ms][1].append((v, w))
    keys = sorted(blocks)
    rng = random.Random(seed)
    diffs = []
    for _ in range(resamples):
        na = da = nb = db = 0.0
        for _ in keys:
            xa, xb = blocks[keys[rng.randrange(len(keys))]]
            for v, w in xa:
                na += v * w; da += w
            for v, w in xb:
                nb += v * w; db += w
        if da and db:
            diffs.append(na / da - nb / db)
    diffs.sort()
    if len(diffs) < resamples // 2:
        return None
    return [diffs[int(.025 * len(diffs))], diffs[int(.975 * len(diffs)) - 1]]


def compare_groups(a, b):
    sa, sb = group_stats(a), group_stats(b)
    out = dict(a=sa, b=sb, difference=None if sa['mean'] is None or sb['mean'] is None else sa['mean'] - sb['mean'],
               evaluable=sa['evaluable'] and sb['evaluable'], ci95=None)
    if out['evaluable']:
        out['ci95'] = bootstrap_difference(a, b)
    return out


def matched_difference(a, b, cell):
    """Within-cell difference of weighted means, averaged with weight min(n_a, n_b)."""
    ca, cb = defaultdict(list), defaultdict(list)
    for item in a:
        ca[cell(item)].append(item[:3])
    for item in b:
        cb[cell(item)].append(item[:3])
    num = den = 0.0
    cells = 0
    for key in sorted(set(ca) & set(cb)):        # fixed order: float sums independent of hash seed
        w = min(len(ca[key]), len(cb[key]))
        num += w * (weighted_mean(ca[key]) - weighted_mean(cb[key]))
        den += w
        cells += 1
    return dict(cells=cells, weight=den, difference=None if den == 0 else num / den)


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def reference(catalog_dir, symbol, end_ms):
    """Owned tops (time, bid, ask, mid) and native trades of one symbol, exchange-time order."""
    db = sqlite3.connect(Path(catalog_dir, 'venue.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    times, bids, asks, mids, trades = [], [], [], [], []
    try:
        for (payload,) in db.execute("SELECT payload FROM events WHERE symbol=? AND t<=? AND "
                                     "(priority=0 OR payload LIKE '%OWNED_TOP_PUBLICATION_PROXY%') "
                                     "ORDER BY t,priority,seq,item", (symbol, end_ms)):
            row = json.loads(payload)
            event = row['event']
            if row['provenance'] == 'OWNED_TOP_PUBLICATION_PROXY':
                b, a = F(event['best_bid']), F(event['best_ask'])
                times.append(event['exchange_timestamp_ms']); bids.append(b); asks.append(a); mids.append((b + a) / 2)
            elif row['provenance'] == 'NATIVE_TRADE_EXECUTION_TIME':
                trades.append(dict(time_ms=event['exchange_timestamp_ms'], taker=event['taker_side'], price=F(event['price']),
                                   quantity=F(event['quantity']), trade_id=event['trade_id']))
    finally:
        db.close()
    return dict(times=times, bids=bids, asks=asks, mids=mids, trades=trades, end_ms=end_ms)


def min_notional(dataset, symbol):
    metadata = json.loads((Path(dataset) / 'market_metadata.json').read_text(encoding='utf-8'))
    rows = metadata if isinstance(metadata, list) else metadata.get('markets', metadata)
    rows = rows.values() if isinstance(rows, dict) else rows
    return next(F(r['limits']['cost']['min']) for r in rows if isinstance(r, dict) and r.get('symbol') == symbol)


def side_view(decision, accounting, market, side, max_ratio, minimum):
    """What the decision wanted on one side, what the OMS placed or blocked, and why nothing was desired."""
    d = decision
    desired = {o['side'] for o in ((d['desired_orders'] or {}).get('orders') or [])}
    placed = [c['order']['client_order_id'] for c in d['oms_result']['prepared_commands']
              if c['command']['command_type'] == 'PLACE' and c['order']['side'] == side]
    blocked = Counter()
    for p in d['oms_result']['planned_actions']:
        action = p['action']
        order = action['desired_order'] or action['actual_order'] or {}
        if order.get('side') != side or action['action_type'] not in ('PLACE', 'REPLACE'):
            continue
        if not any(c['command_type'] == 'PLACE' for c in p['plan']['commands']):
            blocked[p['plan']['reason']] += 1
    mid = (F(market['best_bid']) + F(market['best_ask'])) / 2
    base, quote = F(accounting['base_quantity']), F(accounting['quote_quantity'])
    risk = d['risk_result']['risk_decision']
    quoted = d['quote_decision'] or {}
    if side == 'ASK':
        cause = no_ask_reason(base, mid, risk, quoted, minimum)
    elif side in risk['blocked_sides'] or RISK_ACTIONS[risk['action']] in ('VETO_NEW_ORDERS', 'HARD_STOP'):
        cause = 'RISK_' + (risk['primary_reason'] or RISK_ACTIONS[risk['action']])
    elif base * mid / (base * mid + quote) >= max_ratio:
        cause = 'INVENTORY_MAX_RATIO'
    elif not quoted.get('should_quote', False):
        cause = 'QUOTE_ENGINE_' + str(quoted.get('reason'))
    else:
        cause = 'CAPITAL_TRIMMED' if quoted.get('bids') else 'QUOTE_ENGINE_NO_BID'
    return dict(desired=side in desired, placed=placed, blocked=blocked, no_desired_cause=cause)


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------

def analyse_run(run_dir, catalog_dir, dataset, parent, e3b4_analysis=None):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    orders_doc = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    symbol = summary['symbol']
    timing = parent['timing_scenarios'][summary['run']['timing']]
    session = parent['session']
    anchor_local = session['anchor_local_ns']
    anchor_exchange = session['first_publication_exchange_ns'] + timing['anchor_offset_ns']
    to_exchange_ms = lambda local_ns: (anchor_exchange + local_ns - anchor_local) // NS
    maker_rate = F(summary['fee_schedule']['maker_rate'])
    max_ratio = F(parent['policy']['inventory']['max_base_ratio'])
    minimum = min_notional(dataset, symbol)
    end_ms = summary['end_exchange_ms']
    ref = reference(catalog_dir, symbol, end_ms)
    times, mids = ref['times'], ref['mids']
    orders = {o['client_order_id']: o for o in orders_doc['orders']}
    unmodeled = defaultdict(list)
    for u in orders_doc['unmodeled_opportunities']:
        unmodeled[u['trade']['trade_id']].append(u)

    # ---- trace: decisions and applied fills ----------------------------------
    decisions, fills, decision_of = [], [], {}
    for r in read_trace(run_dir / 'TRACE.jsonl.gz'):
        if r['kind'] == 'DECISION':
            m, acc, d = r['view']['market'], r['accounting'], r['decision']
            t = to_exchange_ms(r['cutoff_local_ns'])
            views = {s: side_view(d, acc, m, s, max_ratio, minimum) for s in ('BID', 'ASK')}
            for s, v in views.items():
                for client in v['placed']:
                    decision_of[client] = dict(time_ms=t, mid=(F(m['best_bid']) + F(m['best_ask'])) / 2,
                                               touch=F(m['best_bid']) if s == 'BID' else F(m['best_ask']))
            decisions.append(dict(time_ms=t, mid=(F(m['best_bid']) + F(m['best_ask'])) / 2,
                                  base=F(acc['base_quantity']), quote=F(acc['quote_quantity']), views=views))
        elif r['kind'] == 'FEEDBACK' and r['applied_fill_id'] is not None:
            resp, trade = r['response'], r['cause']['event']
            before = r['accounting_before']
            fills.append(dict(fill_id=r['applied_fill_id'], client_order_id=resp['client_order_id'],
                              quantity=F(resp['fill_quantity']), price=F(resp['fill_price']),
                              time_ms=r['generated_exchange_ns'] // NS, trade_id=trade['trade_id'],
                              print_price=F(trade['price']), print_quantity=F(trade['quantity']), taker=trade['taker_side'],
                              base_before=F(before['base_quantity']), quote_before=F(before['quote_quantity'])))
    decision_times = [d['time_ms'] for d in decisions]
    ladder = defaultdict(set)
    for client, info in decision_of.items():
        ladder[(info['time_ms'], orders[client]['side'])].add(F(orders[client]['price']))
    first_ms = to_exchange_ms(summary['first_decision_local_ns'])
    final_mark, initial_mark = decisions[-1]['mid'], decisions[0]['mid']
    initial_base = F(summary['initial_accounting']['base_quantity'])
    initial_quote = F(summary['initial_accounting']['quote_quantity'])

    # ---- active intervals ------------------------------------------------------
    last_fill = {}
    fills_by_order = defaultdict(list)
    for f in fills:
        last_fill[f['client_order_id']] = max(last_fill.get(f['client_order_id'], 0), f['time_ms'])
        fills_by_order[f['client_order_id']].append(f)
    intervals = []          # (arrival exclusive, end inclusive, side, price, client)
    for o in orders.values():
        if o['status'] == 'REJECTED' or o['arrival_at_ms'] is None:
            continue
        end = o['cancel_effective_at_ms'] if o['cancel_effective_at_ms'] is not None else (
            last_fill[o['client_order_id']] if o['status'] == 'FILLED' else end_ms)
        intervals.append((o['arrival_at_ms'], end, o['side'], F(o['price']), o['client_order_id']))

    # ---- fills -------------------------------------------------------------------
    trade_index = {t['trade_id']: t for t in ref['trades']}
    fill_rows, invariant_notes = [], Counter()
    per_trade_qty = defaultdict(Fraction)
    for f in fills:
        o = orders[f['client_order_id']]
        side, p, q = o['side'], F(o['price']), f['quantity']
        cls = fill_class(side, p, f['print_price'])
        per_trade_qty[f['trade_id']] += q
        arrival = o['arrival_at_ms']
        m_arr = mid_at_or_before(times, mids, arrival, end_ms)
        m_fill = mid_before(times, mids, f['time_ms'])
        m_after = mid_at_or_before(times, mids, min(f['time_ms'] + 5000, end_ms), end_ms)
        parts = decompose(side, q, p, m_arr, m_fill, m_after, final_mark)
        i = bisect_right(times, arrival) - 1
        touch = ref['bids'][i] if side == 'BID' else ref['asks'][i]
        distance = float(((touch - p) if side == 'BID' else (p - touch)) / m_arr * 10000)
        m_300 = mid_at_or_before(times, mids, f['time_ms'] - 300000, end_ms)
        trend = None if m_300 is None else sign(side) * (m_fill - m_300)
        equity_before = f['quote_before'] + f['base_before'] * m_fill
        info = decision_of.get(f['client_order_id'], {})
        level = sorted(ladder[(info['time_ms'], side)], reverse=side == 'BID').index(p) + 1 if info else None
        notional = q * p
        row = dict(symbol=symbol, side=side, fill_id=f['fill_id'], trade_id=f['trade_id'], client_order_id=f['client_order_id'],
                   fill_class=cls, level=level, decision_ms=info.get('time_ms'), submitted_ms=o['submitted_at_ms'],
                   arrival_ms=arrival, fill_ms=f['time_ms'], age_ms=f['time_ms'] - arrival,
                   price=p, quantity=q, notional=notional, touch_at_arrival=touch, mid_at_arrival=m_arr,
                   mid_at_decision=info.get('mid'), distance_from_touch_bps=distance, mid_before_fill=m_fill,
                   print_price=f['print_price'], print_quantity=f['print_quantity'],
                   through_depth_bps=float(sign(side) * (p - f['print_price']) / p * 10000),
                   inventory_ratio_before=(f['base_before'] * m_fill / equity_before) if equity_before else Fraction(0),
                   trend_300s=trend, abs_move_300s_bps=None if m_300 is None else float(abs(m_fill - m_300) / m_fill * 10000),
                   markouts={h: bps_markout(side, p, mid_at_or_before(times, mids, f['time_ms'] + h * 1000, end_ms)) for h in HORIZONS_S},
                   fee=q * p * maker_rate, **parts)
        fill_rows.append(row)
        native = trade_index.get(f['trade_id'])
        if native is None or native['price'] != f['print_price'] or native['quantity'] != f['print_quantity'] or native['taker'] != f['taker']:
            invariant_notes['fill_trade_mismatch'] += 1
        if p != f['price']:
            invariant_notes['fill_price_not_order_price'] += 1
        if not (arrival < f['time_ms'] <= (o['cancel_effective_at_ms'] or end_ms)):
            invariant_notes['fill_outside_active_interval'] += 1
        if o['side'] != ('BID' if f['taker'] == 'SELL' else 'ASK'):
            invariant_notes['fill_side_mismatch'] += 1
    for trade_id, qty in per_trade_qty.items():
        if qty > trade_index[trade_id]['quantity']:
            invariant_notes['fills_exceed_print'] += 1

    # ---- every session trade --------------------------------------------------------
    by_side = {'BID': sorted((iv for iv in intervals if iv[2] == 'BID'), key=lambda x: x[0]),
               'ASK': sorted((iv for iv in intervals if iv[2] == 'ASK'), key=lambda x: x[0])}
    in_flight = {s: sorted((o['submitted_at_ms'], o['arrival_at_ms']) for o in orders.values()
                           if o['side'] == s and o['status'] != 'REJECTED' and o['arrival_at_ms'] is not None) for s in ('BID', 'ASK')}
    filled_ends = {s: sorted(last_fill[c] for c, o in orders.items() if o['side'] == s and o['status'] == 'FILLED') for s in ('BID', 'ASK')}
    fill_classes_by_trade = defaultdict(list)
    for row in fill_rows:
        fill_classes_by_trade[row['trade_id']].append(row['fill_class'])
    session_trades = [t for t in ref['trades'] if first_ms <= t['time_ms'] <= end_ms]
    # Paper processes prints in catalog order: an order completed by an earlier print of
    # the same millisecond (a multi-price sweep) is no longer resting for the later prints.
    position = {t['trade_id']: i for i, t in enumerate(ref['trades'])}
    completed_at = {c: max(position[f['trade_id']] for f in fs) for c, fs in fills_by_order.items()
                    if orders[c]['status'] == 'FILLED'}
    pointer, active = {'BID': 0, 'ASK': 0}, {'BID': {}, 'ASK': {}}
    events, abs_moves = [], []
    for t in session_trades:
        side = 'BID' if t['taker'] == 'SELL' else 'ASK'
        now = t['time_ms']
        lst = by_side[side]
        while pointer[side] < len(lst) and lst[pointer[side]][0] < now:
            iv = lst[pointer[side]]
            active[side][iv[4]] = iv
            pointer[side] += 1
        for key in [k for k, iv in active[side].items() if iv[1] < now]:
            del active[side][key]
        live = [iv for iv in active[side].values() if iv[0] < now <= iv[1]
                and completed_at.get(iv[4], len(position)) >= position[t['trade_id']]]
        best = (max if side == 'BID' else min)(live, key=lambda iv: iv[3]) if live else None
        cls = classify_event(side, t['price'], None if best is None else best[3], fill_classes_by_trade.get(t['trade_id']),
                             t['trade_id'] in unmodeled)
        cause = None
        if cls == 'NO_ACTIVE_ORDER':
            spans = in_flight[side]
            j = bisect_right(spans, (now, float('inf')))
            flying = any(a <= now < b for a, b in spans[max(0, j - 50):j])
            k = bisect_right(decision_times, now) - 1
            latest = None
            if k >= 0:
                view = decisions[k]['views'][side]
                latest = dict(view, rejected=bool(view['placed']) and all(orders[c]['status'] == 'REJECTED' for c in view['placed']))
            ends = filled_ends[side]
            recent = bisect_right(ends, now) - bisect_left(ends, now - 3000) > 0
            cause = gap_cause(flying, latest, recent)
        m0 = mid_before(times, mids, now)
        k_top = bisect_left(times, now) - 1
        touch = None if k_top < 0 else (ref['bids'][k_top] if side == 'BID' else ref['asks'][k_top])
        m300 = mid_at_or_before(times, mids, now - 300000, end_ms)
        if m0 is not None and m300 is not None:
            abs_moves.append(float(abs(m0 - m300) / m0 * 10000))
        p = best[3] if best is not None and cls in REACHED else None
        weight = None if p is None else min(t['quantity'], F(orders[best[4]]['quantity'])) * p
        events.append(dict(time_ms=now, side=side, trade_id=t['trade_id'], print_price=t['price'], print_quantity=t['quantity'],
                           event_class=cls, cause=cause, order_price=p, weight=weight,
                           distance_bps=None if best is None else float(((best[3] - t['price']) if side == 'BID' else (t['price'] - best[3])) / t['price'] * 10000),
                           markout_order={h: None if p is None else bps_markout(side, p, mid_at_or_before(times, mids, now + h * 1000, end_ms)) for h in HORIZONS_S},
                           markout_print={h: bps_markout(side, t['price'], mid_at_or_before(times, mids, now + h * 1000, end_ms)) for h in HORIZONS_S},
                           markout_touch={h: None if touch is None else bps_markout(side, touch, mid_at_or_before(times, mids, now + h * 1000, end_ms)) for h in HORIZONS_S}))
        for u in unmodeled.get(t['trade_id'], ()):
            o = orders[u['client_order_id']]
            end = o['cancel_effective_at_ms'] if o['cancel_effective_at_ms'] is not None else end_ms
            if (F(o['price']) != t['price'] or not o['arrival_at_ms'] < now <= end
                    or any(f['trade_id'] == t['trade_id'] for f in fills_by_order.get(u['client_order_id'], ()))):
                invariant_notes['unmodeled_not_at_price_or_inactive'] += 1
    for trade_id in unmodeled:
        if trade_id in fill_classes_by_trade and all(c == 'AT_PRICE' for c in fill_classes_by_trade[trade_id]):
            invariant_notes['unmodeled_trade_also_filled_at_price'] += 1
    edges = tercile_edges(abs_moves)
    for row in fill_rows:
        row['volatility'] = None if row['abs_move_300s_bps'] is None or edges is None else tercile(row['abs_move_300s_bps'], edges)

    # ---- passive crosses -------------------------------------------------------------
    crosses = []
    for start, end, side, price, client in intervals:
        tc = first_cross(side, price, start, end, times, ref['bids'], ref['asks'])
        if tc is None:
            continue
        o = orders[client]
        after = [f for f in fills_by_order.get(client, []) if f['time_ms'] >= tc]
        before = sum((f['quantity'] for f in fills_by_order.get(client, []) if f['time_ms'] < tc), Fraction(0))
        crosses.append(dict(client_order_id=client, side=side, price=price, cross_ms=tc, arrival_ms=start,
                            cross_class='CROSSED_THEN_FILLED' if after else 'CROSSED_NEVER_FILLED',
                            weight=(F(o['quantity']) - before) * price,
                            markout={h: bps_markout(side, price, mid_at_or_before(times, mids, tc + h * 1000, end_ms)) for h in HORIZONS_S}))

    # ---- money: independent ledger, exact identity ------------------------------------
    led = ledger(initial_base, initial_quote, [dict(side=r['side'], quantity=r['quantity'], price=r['price'], fee=r['fee']) for r in fill_rows])
    acc = summary['accounting']
    equity_change = led['quote'] + led['base'] * final_mark - (initial_quote + initial_base * initial_mark)
    totals = {k: sum((r[k] for r in fill_rows), Fraction(0)) for k in 'ABCD'}
    identity = sum(totals.values()) + initial_base * (final_mark - initial_mark) - led['fees'] - equity_change
    turnover = sum((r['notional'] for r in fill_rows), Fraction(0))
    paper_fills = [r for r in orders_doc['paper_responses'] if r['response_type'] == 'FILL_RECEIVED']
    invariants = dict(
        trace_fills_equal_paper_responses=sorted((r['fill_id'], F(r['fill_quantity']), F(r['fill_price'])) for r in paper_fills)
            == sorted((f['fill_id'], f['quantity'], f['price']) for f in fills),
        fill_matches_native_trade=invariant_notes['fill_trade_mismatch'] == 0 and invariant_notes['fill_side_mismatch'] == 0,
        fill_price_equals_order_price=invariant_notes['fill_price_not_order_price'] == 0,
        fill_inside_active_interval=invariant_notes['fill_outside_active_interval'] == 0,
        fills_per_trade_within_print=invariant_notes['fills_exceed_print'] == 0,
        unmodeled_at_price_active_unfilled=invariant_notes['unmodeled_not_at_price_or_inactive'] == 0
            and invariant_notes['unmodeled_trade_also_filled_at_price'] == 0,
        decomposition_exact=identity == 0,
        ledger_equals_accounting=(led['base'] == F(acc['base_quantity']) and led['quote'] == F(acc['quote_quantity'])
                                  and led['fees'] == F(acc['fees_paid_quote'])))
    if e3b4_analysis is not None:
        eco = e3b4_analysis['economics']
        invariants['turnover_and_pnl_equal_e3b4'] = (as_str(turnover) == eco['turnover_quote']
                                                    and as_str(equity_change) == eco['total_pnl'])
    spreads = [float((a - b) / ((a + b) / 2) * 10000 / 2) for t, b, a in zip(times, ref['bids'], ref['asks']) if first_ms <= t <= end_ms]
    spreads.sort()
    return dict(symbol=symbol, scenario=summary['scenario'], status=summary['status'], end_ms=end_ms, first_ms=first_ms,
                fills=fill_rows, events=events, crosses=crosses, invariants=invariants,
                money=dict(equity_change=equity_change, turnover=turnover, fees=led['fees'], totals=totals,
                           initial_base_movement=initial_base * (final_mark - initial_mark), identity_residual=identity,
                           final_mark=final_mark, initial_mark=initial_mark),
                half_spread_bps=dict(median=spreads[len(spreads) // 2] if spreads else None,
                                     p25=spreads[len(spreads) // 4] if spreads else None, p75=spreads[3 * len(spreads) // 4] if spreads else None),
                orders=dict(accepted=len(intervals), rejected=sum(1 for o in orders.values() if o['status'] == 'REJECTED'),
                            queue_unknown_at_end=sum(1 for o in orders.values() if o['status'] != 'REJECTED' and not o['queue_initialized']),
                            filled_orders=len(fills_by_order)),
                decisions=len(decisions), sessions_trades=len(session_trades))


# ---------------------------------------------------------------------------
# Aggregation of one run
# ---------------------------------------------------------------------------

def median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else None


def bps_of(value, notional):
    return None if not notional else float(value / notional * 10000)


def contribution(rows):
    notional = sum((r['notional'] for r in rows), Fraction(0))
    parts = {k: sum((r[k] for r in rows), Fraction(0)) for k in 'ABCD'}
    fees = sum((r['fee'] for r in rows), Fraction(0))
    return dict(fills=len(rows), notional=as_str(notional),
                quote={k: as_str(v) for k, v in parts.items()} | dict(fees=as_str(fees), total=as_str(sum(parts.values()) - fees)),
                bps={k: bps_of(v, notional) for k, v in parts.items()} | dict(fees=bps_of(fees, notional), total=bps_of(sum(parts.values()) - fees, notional)),
                markout_5s=group_stats([(r['fill_ms'], r['markouts'][5], float(r['notional'])) for r in rows if r['markouts'][5] is not None]),
                B_bps=group_stats([(r['fill_ms'], float(r['B'] / r['notional'] * 10000), float(r['notional'])) for r in rows]),
                B_negative_notional_share=None if not notional else float(sum((r['notional'] for r in rows if r['B'] < 0), Fraction(0)) / notional))


def event_items(events, classes, key='markout_order', h=5):
    return [(e['time_ms'], e[key][h], float(e['weight'] if key == 'markout_order' else e['print_price'] * e['print_quantity']), e)
            for e in events if e['event_class'] in classes and e[key][h] is not None
            and (key != 'markout_order' or e['weight'] is not None)]


def summarise(result):
    fills, events, crosses = result['fills'], result['events'], result['crosses']
    by = lambda key: {str(k): contribution([r for r in fills if r[key] == k]) for k in sorted({r[key] for r in fills}, key=str)}
    for r in fills:
        r['distance_bucket'] = distance_bucket(r['distance_from_touch_bps'])
        r['age_bucket'] = age_bucket(r['age_ms'])
        r['trend'] = None if r['trend_300s'] is None else trend_class(r['trend_300s'])
    sensitivity = {key: by(key) for key in ('fill_class', 'side', 'level', 'age_bucket', 'distance_bucket', 'trend', 'volatility')}
    sensitivity['class_x_side'] = {f'{c}:{s}': contribution([r for r in fills if r['fill_class'] == c and r['side'] == s])
                                   for c in ('THROUGH', 'AT_PRICE') for s in ('BID', 'ASK')
                                   if any(r['fill_class'] == c and r['side'] == s for r in fills)}
    classes = Counter(e['event_class'] for e in events)
    causes = Counter((e['side'], e['cause']) for e in events if e['cause'])
    notional = defaultdict(Fraction)
    for e in events:
        notional[e['event_class']] += e['print_price'] * e['print_quantity']
    hit = Counter(e['side'] for e in events)
    lifecycle_share = {s: (sum(n for (sd, c), n in causes.items() if sd == s and c in LIFECYCLE) / hit[s]) if hit[s] else None for s in ('BID', 'ASK')}
    total_events = len(events)
    opportunity = dict(
        session_trades=total_events, by_class=dict(classes), notional_by_class={k: as_str(v) for k, v in notional.items()},
        by_side_class={f'{s}:{c}': n for (s, c), n in sorted(Counter((e['side'], e['event_class']) for e in events).items())},
        no_active_causes={f'{s}:{c}': n for (s, c), n in sorted(causes.items())},
        lifecycle_share_of_hit_side_trades=lifecycle_share,
        lifecycle_share_of_all_trades=(sum(n for (s, c), n in causes.items() if c in LIFECYCLE) / total_events) if total_events else None,
        markout_order_5s={c: group_stats([i[:3] for i in event_items(events, (c,))]) for c in REACHED},
        markout_order_by_h={c: {h: group_stats([i[:3] for i in event_items(events, (c,), h=h)]) for h in HORIZONS_S} for c in REACHED},
        markout_print_5s_all=group_stats([i[:3] for i in event_items(events, set(classes), key='markout_print')]),
        markout_print_5s_by_side={s: group_stats([i[:3] for i in event_items([e for e in events if e['side'] == s], set(classes), key='markout_print')]) for s in ('BID', 'ASK')},
        markout_print_5s_lifecycle=group_stats([i[:3] for i in event_items([e for e in events if e['cause'] in LIFECYCLE], {'NO_ACTIVE_ORDER'}, key='markout_print')]),
        markout_touch_5s_lifecycle=group_stats([i[:3] for i in event_items([e for e in events if e['cause'] in LIFECYCLE], {'NO_ACTIVE_ORDER'}, key='markout_touch')]),
        markout_print_5s_lifecycle_by_cause={c: group_stats([i[:3] for i in event_items([e for e in events if e['cause'] == c], {'NO_ACTIVE_ORDER'}, key='markout_print')]) for c in LIFECYCLE},
        markout_print_5s_no_active_other=group_stats([i[:3] for i in event_items([e for e in events if e['cause'] and e['cause'] not in LIFECYCLE], {'NO_ACTIVE_ORDER'}, key='markout_print')]),
        markout_touch_5s_all=group_stats([i[:3] for i in event_items(events, set(classes), key='markout_touch')]),
        markout_print_5s_by_class={c: group_stats([i[:3] for i in event_items(events, (c,), key='markout_print')]) for c in sorted(classes)},
        not_reached_median_distance_bps=median([e['distance_bps'] for e in events if e['event_class'] == 'NOT_REACHED']))
    omitted = event_items(events, OMITTED_AT_PRICE)
    through = event_items(events, ('FILLED_THROUGH',))
    comparison = compare_groups([i[:3] for i in omitted], [i[:3] for i in through])
    cell = lambda item: (item[3]['side'], item[0] // BLOCK_MS)
    comparison['matched_side_block'] = matched_difference(omitted, through, cell)
    through_mean = weighted_mean([i[:3] for i in through])
    comparison['static_bound_quote'] = None if through_mean is None else as_str(
        sum((F(i[2]) * (F(i[1]) - F(through_mean)) / 10000 for i in omitted), Fraction(0)))
    comparison['omitted_weight_quote'] = as_str(sum((F(i[2]) for i in omitted), Fraction(0)))
    reached = event_items(events, REACHED)
    at_price_all = event_items(events, ('FILLED_AT_PRICE',) + OMITTED_AT_PRICE)
    cross_items = [(c['cross_ms'], c['markout'][5], float(c['weight'])) for c in crosses
                   if c['cross_class'] == 'CROSSED_NEVER_FILLED' and c['markout'][5] is not None]
    cross_summary = dict(by_class=dict(Counter(c['cross_class'] for c in crosses)),
                         never_filled_markout_5s=group_stats(cross_items),
                         then_filled_markout_5s=group_stats([(c['cross_ms'], c['markout'][5], float(c['weight'])) for c in crosses
                                                             if c['cross_class'] == 'CROSSED_THEN_FILLED' and c['markout'][5] is not None]),
                         never_filled_static_bound_quote=as_str(sum((F(w) * F(v) / 10000 for _, v, w in cross_items), Fraction(0))),
                         never_filled_over_filled_orders=None if not result['orders']['filled_orders'] else
                             Counter(c['cross_class'] for c in crosses)['CROSSED_NEVER_FILLED'] / result['orders']['filled_orders'])
    money = result['money']
    turnover = money['turnover']
    breakeven = dict(
        turnover=as_str(turnover), total_pnl=as_str(money['equity_change']),
        gap_bps=bps_of(-money['equity_change'], turnover),
        per_turnover_bps={k: bps_of(v, turnover) for k, v in money['totals'].items()} | dict(fees=bps_of(-money['fees'], turnover)),
        quote_units={k: as_str(v) for k, v in money['totals'].items()} | dict(fees=as_str(-money['fees'])),
        median_half_spread_bps=result['half_spread_bps']['median'],
        half_spread_iqr_bps=[result['half_spread_bps']['p25'], result['half_spread_bps']['p75']])
    sides = {s: [r for r in fills if r['side'] == s] for s in ('BID', 'ASK')}
    return dict(
        symbol=result['symbol'], scenario=result['scenario'], status=result['status'],
        invariants=result['invariants'], orders=result['orders'], decisions=result['decisions'],
        totals=contribution(fills), sensitivity=sensitivity, opportunity=opportunity,
        omitted_at_price_vs_through=comparison,
        reached_all_markout_5s=group_stats([i[:3] for i in reached]),
        at_price_all_markout_5s=group_stats([i[:3] for i in at_price_all]),
        passive_crosses=cross_summary, breakeven=breakeven,
        fill_side_notional={s: as_str(sum((r['notional'] for r in v), Fraction(0))) for s, v in sides.items()},
        first_fill_side=min(fills, key=lambda r: (r['fill_ms'], r['fill_id']))['side'] if fills else None,
        through_share=None if not fills else sum(1 for r in fills if r['fill_class'] == 'THROUGH') / len(fills),
        inventory_ratio_before_fill=dict(by_side={s: None if not v else float(sum((r['inventory_ratio_before'] for r in v), Fraction(0)) / len(v)) for s, v in sides.items()}),
        half_spread_bps=result['half_spread_bps'])


# ---------------------------------------------------------------------------
# Machine-readable rows
# ---------------------------------------------------------------------------

FILL_COLUMNS = ['fill_id', 'trade_id', 'client_order_id', 'side', 'fill_class', 'level', 'decision_ms', 'submitted_ms', 'arrival_ms',
                'fill_ms', 'age_ms', 'price', 'quantity', 'notional', 'touch_at_arrival', 'mid_at_decision', 'mid_at_arrival',
                'distance_from_touch_bps', 'distance_bucket', 'mid_before_fill', 'print_price', 'print_quantity', 'through_depth_bps',
                'inventory_ratio_before', 'trend', 'volatility', 'A', 'B', 'C', 'D', 'fee', 'markout_1s_bps', 'markout_5s_bps', 'markout_30s_bps']
EVENT_COLUMNS = ['time_ms', 'side', 'trade_id', 'print_price', 'print_quantity', 'event_class', 'cause', 'order_price', 'distance_bps',
                 'markout_order_5s_bps', 'markout_print_5s_bps', 'markout_touch_5s_bps']


def cell_text(value):
    if isinstance(value, Fraction):
        return as_str(value, 10)
    if isinstance(value, float):
        return f'{value:.6f}'
    return '' if value is None else str(value)


def write_rows(path, columns, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(columns)
        for r in rows:
            writer.writerow([cell_text(r.get(c)) for c in columns])


def fill_csv_rows(fills):
    return [dict(r, **{f'markout_{h}s_bps': r['markouts'][h] for h in HORIZONS_S}) for r in fills]


def event_csv_rows(events):
    return [dict(e, markout_order_5s_bps=e['markout_order'][5], markout_print_5s_bps=e['markout_print'][5],
                 markout_touch_5s_bps=e['markout_touch'][5]) for e in events]


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True, help='stark_evidence/er05_e3b4')
    parser.add_argument('--dataset', required=True, help='stark_evidence/er05_e2a/run_20261014_102759')
    parser.add_argument('--output', required=True)
    parser.add_argument('--runs', nargs='+', default=['PRIMARY', 'TIMING_FAST', 'TIMING_SLOW', 'FEE_STRESS'])
    parser.add_argument('--markets', nargs='+', default=['APR', 'PAID', 'SMART', 'ETH'])
    args = parser.parse_args(argv)
    raw = (HERE / 'PROTOCOL.json').read_bytes()
    protocol = json.loads(raw)
    parent_path = HERE.parent.parent / protocol['parent_protocol']['path']
    if sha256(parent_path) != protocol['parent_protocol']['sha256']:
        raise ValueError('parent protocol hash mismatch')
    parent = json.loads(parent_path.read_text(encoding='utf-8'))
    evidence, out = Path(args.evidence), Path(args.output)
    catalog = evidence / 'catalog'
    if sha256(catalog / 'CATALOG.json') != protocol['evidence']['catalog_json_sha256']:
        raise ValueError('catalog hash mismatch')
    e3b4_results = HERE.parent / 'ER05_E3B4_ECONOMIC_DIAGNOSTICS' / 'results' / 'runs'
    for run in args.runs:
        for market in args.markets:
            started = time.time()
            run_dir = evidence / 'runs_seed0' / run / market
            expected = protocol['evidence']['runs'][run][market]
            for name, file in (('summary', 'SUMMARY.json'), ('orders', 'ORDERS.json'), ('trace', 'TRACE.jsonl.gz')):
                if sha256(run_dir / file) != expected[name]:
                    raise ValueError(f'{run}/{market}/{file} differs from the protocol hash')
            e3b4_path = e3b4_results / run / market / 'ANALYSIS.json'
            e3b4 = json.loads(e3b4_path.read_text(encoding='utf-8')) if e3b4_path.exists() else None
            result = analyse_run(run_dir, catalog, args.dataset, parent, e3b4)
            target = out / 'runs' / run / market
            target.mkdir(parents=True, exist_ok=True)
            summary = summarise(result)
            summary['protocol_sha256'] = hashlib.sha256(raw).hexdigest()
            summary['e3b4_analysis_available'] = e3b4 is not None
            save(target / 'DIAGNOSIS.json', summary)
            write_rows(target / 'FILLS_CLASSIFIED.csv', FILL_COLUMNS, fill_csv_rows(result['fills']))
            if run == 'PRIMARY':
                write_rows(target / 'EVENTS.csv', EVENT_COLUMNS, event_csv_rows(result['events']))
                write_rows(target / 'PASSIVE_CROSSES.csv', ['client_order_id', 'side', 'price', 'arrival_ms', 'cross_ms', 'cross_class', 'weight', 'markout_5s_bps'],
                           [dict(c, markout_5s_bps=c['markout'][5]) for c in result['crosses']])
            print(json.dumps(dict(run=run, market=market, fills=len(result['fills']), events=len(result['events']),
                                  invariants=all(summary['invariants'].values()), seconds=round(time.time() - started, 1)), sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
