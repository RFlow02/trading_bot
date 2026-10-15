"""ER05-SIM-02: venue book time alignment and its effect on the existing E3B-4 orders.

    python -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align validate --evidence E --output OUT
    python -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align curve    --evidence E --output OUT
    python -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align run      --evidence E --dataset D --market M --delta MS --output OUT
    python -B -s -m research.ER05_SIM02_BOOK_ALIGNMENT.align evaluate --output OUT

Alignment acts on the venue side only: depth and top events get time = publication - delta;
native trades keep their execution time; delta = 0 is the original catalog. The open-loop
instrument is the EXE-01 logic (unmodified PaperExchange, recorded PLACE/CANCEL times).
"""
import argparse
from bisect import bisect_left
from collections import Counter
import csv
import hashlib
import heapq
from fractions import Fraction
import json
from pathlib import Path
import re
import sqlite3
import time

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.oms_paper_adapter import create_paper_exchange
from paper_execution.paper_files.paper_models import (AggressiveTradeEvent, BookLevelUpdate, PaperEventType, PaperOrderStatus,
    PlaceArrivalPolicy, TopOfBookUpdate)
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import owner_constraints
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.driver import VenueObservation, event_kind
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.native import catalog_events
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import F, mid_at_or_before, mid_before, sign
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import save
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import first_cross, reference, sha256
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.reexecute import Observer, plain, recorded_commands
from research.ER05_SIM01_SIMULATOR_CONSISTENCY.audit import hit_side, print_position

HERE = Path(__file__).parent
MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
NS = 1_000_000


# ---------------------------------------------------------------------------
# Aligned venue stream (reusable; delta 0 = original catalog_events)
# ---------------------------------------------------------------------------

CONSECUTIVE_X0 = re.compile(r'(\d+)X0_(\d+)X0')


def is_consecutive_x0(trade_id):
    """Native print between two consecutively created orders (suffix X0): ADDENDUM-01 class."""
    m = CONSECUTIVE_X0.fullmatch(trade_id or '')
    return m is not None and int(m[2]) == int(m[1]) + 1


def _observations(db, sql, args, delta_ms, exclude_consecutive_x0=False):
    for (payload,) in db.execute(sql, args):
        row = json.loads(payload)
        event = row.pop('event')
        if exclude_consecutive_x0 and 'taker_side' in event and is_consecutive_x0(event['trade_id']):
            continue
        kind = AggressiveTradeEvent if 'taker_side' in event else BookLevelUpdate if 'side' in event else TopOfBookUpdate
        if kind is not AggressiveTradeEvent:
            event = dict(event, exchange_timestamp_ms=event['exchange_timestamp_ms'] - delta_ms)
        row['lineage'] = tuple(row['lineage'])
        item = VenueObservation(kind(**event), **row)
        yield item.key, item


def aligned_catalog_events(path, symbol, *, end_exchange_ms, delta_ms=0, exclude_consecutive_x0=False):
    """Exchange-sorted venue observations with book/top time = publication - delta_ms.
    Trades keep their execution time; consecutive-X0 prints are dropped when requested.
    delta_ms = 0 and exclude_consecutive_x0 = False yield exactly catalog_events()."""
    if type(delta_ms) is not int or delta_ms < 0:
        raise ValueError('delta_ms must be a non-negative integer')
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    try:
        trades = _observations(db, 'SELECT payload FROM events WHERE symbol=? AND priority=0 AND t<=? ORDER BY t,priority,seq,item',
                               (symbol, end_exchange_ms), 0, exclude_consecutive_x0)
        book = _observations(db, 'SELECT payload FROM events WHERE symbol=? AND priority=1 AND t<=? ORDER BY t,priority,seq,item',
                             (symbol, end_exchange_ms + delta_ms), delta_ms)
        for _, item in heapq.merge(trades, book, key=lambda pair: pair[0]):
            yield item
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Alignment curve (pure helpers unit tested)
# ---------------------------------------------------------------------------

def classify_prints(trades, top_times, bids, asks, delta_ms):
    """trades: (time, taker, price); tops in processing order with ORIGINAL times. Paper top for a
    print at T is the last top whose aligned time (t - delta) is strictly before T."""
    counts = Counter()
    for t, taker, price in trades:
        i = bisect_left(top_times, t + delta_ms) - 1
        counts['NO_TOP' if i < 0 else print_position(hit_side(taker), price, bids[i], asks[i])] += 1
    return counts


def delta_star(curve):
    """curve: {delta: OPPOSITE share}; argmin with ties to the smaller delta; EDGE if at the grid edge."""
    deltas = sorted(curve)
    best = min(deltas, key=lambda d: (curve[d], d))
    return best, ('EDGE' if best in (deltas[0], deltas[-1]) else 'INTERIOR')


def curve_market(catalog_dir, symbol, end_ms, grid):
    db = sqlite3.connect(Path(catalog_dir, 'venue.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    trades, times, bids, asks = [], [], [], []
    try:
        for (payload,) in db.execute("SELECT payload FROM events WHERE symbol=? AND t<=? AND (priority=0 OR payload LIKE '%OWNED_TOP_PUBLICATION_PROXY%' "
                                     "OR payload LIKE '%NATIVE_TICKER_PUBLICATION_PROXY%') ORDER BY t,priority,seq,item",
                                     (symbol, end_ms + max(grid))):
            row = json.loads(payload)
            e = row['event']
            if 'taker_side' in e:
                if e['exchange_timestamp_ms'] <= end_ms:
                    trades.append((e['exchange_timestamp_ms'], e['taker_side'], F(e['price'])))
            elif 'best_bid' in e:
                times.append(e['exchange_timestamp_ms']); bids.append(F(e['best_bid'])); asks.append(F(e['best_ask']))
    finally:
        db.close()
    out = {}
    for d in grid:
        c = classify_prints(trades, times, bids, asks, d)
        n = sum(c.values())
        out[d] = dict(counts=dict(c), opposite_share=c['OPPOSITE_SIDE'] / n, inside_share=c['INSIDE_SPREAD'] / n,
                      inconsistent_share=(c['OPPOSITE_SIDE'] + c['INSIDE_SPREAD']) / n)
    best, kind = delta_star({d: v['opposite_share'] for d, v in out.items()})
    return dict(symbol=symbol, prints=len(trades), tops=len(times), curve=out, delta_star=best, delta_star_kind=kind,
                lag_identified=kind == 'INTERIOR' and out[best]['opposite_share'] <= 0.5 * out[0]['opposite_share'])


# ---------------------------------------------------------------------------
# Open-loop sensitivity run
# ---------------------------------------------------------------------------

class FillObserver(Observer):
    """EXE-01 observer plus the native trade behind every fill (read-only)."""
    def __init__(self, paper):
        super().__init__(paper)
        self.fill_trade = {}

    def __call__(self, event, responses):
        if event.event_type is PaperEventType.MARKET_TRADE:
            for r in responses:
                if r.fill_id is not None:
                    self.fill_trade[r.fill_id] = (event.trade.trade_id, F(event.trade.price))
        super().__call__(event, responses)


def reexecute_aligned(run_dir, catalog_dir, dataset, parent, delta_ms, exclude_consecutive_x0=False):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    original = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    symbol, scenario = summary['symbol'], summary['scenario']
    metadata = json.loads((Path(dataset) / 'market_metadata.json').read_text(encoding='utf-8'))
    rows = metadata if isinstance(metadata, list) else metadata.get('markets', metadata)
    rows = rows.values() if isinstance(rows, dict) else rows
    _, constraints = owner_constraints(next(r for r in rows if isinstance(r, dict) and r.get('symbol') == symbol))
    timing = parent['timing_scenarios'][summary['run']['timing']]
    session_id = 'E3B4-' + hashlib.sha256(f'{scenario}:{symbol}'.encode()).hexdigest()[:12]
    paper = create_paper_exchange(SimulatedClock(0), EventQueue(), {symbol: constraints}, session_id,
                                  place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
    observer = FillObserver(paper)
    end_ms = summary['end_exchange_ms']
    venue = aligned_catalog_events(Path(catalog_dir) / 'venue.sqlite', symbol, end_exchange_ms=end_ms, delta_ms=delta_ms,
                                   exclude_consecutive_x0=exclude_consecutive_x0)
    pending = None

    def schedule_until(target):
        nonlocal pending
        while True:
            if pending is None:
                pending = next(venue, None)
            if pending is None or pending.event.exchange_timestamp_ms > target:
                return
            _, kind, field = event_kind(pending.event)
            paper.event_queue.schedule(pending.event.exchange_timestamp_ms, kind, None, paper.current_time_ms, **{field: pending.event})
            pending = None

    cancel_effective_ms = (timing['outbound_ns'] + timing['cancel_effective_delay_ns']) // NS
    skipped = Counter()
    by_price = {}
    live = (PaperOrderStatus.PENDING_ARRIVAL, PaperOrderStatus.RESTING, PaperOrderStatus.CANCEL_PENDING)
    try:
        for when, _, client, c in recorded_commands(original['orders'], cancel_effective_ms):
            schedule_until(when)
            paper.advance_to(when, on_event=observer)
            if c['kind'] == 'PLACE':
                key = (c['side'], c['price'])
                # Open loop: in a variant an older order at the same price may still be live where the
                # original had already removed it; Paper has no shared queue model, so the recorded
                # replacement is skipped and counted, never merged or invented.
                if any(paper.get_order(other).status in live for other in by_price.get(key, ())):
                    skipped['PLACE_SAME_PRICE_STILL_LIVE'] += 1
                    continue
                by_price.setdefault(key, []).append(client)
                paper.submit_place(client, c['symbol'], c['side'], c['price'], c['quantity'], c['arrival_latency_ms'], c['ack_latency_ms'])
                continue
            order = paper.get_order(client)
            if order is None:
                skipped['CANCEL_OF_SKIPPED_PLACE'] += 1
                continue
            # Open loop: a variant can reject an order at arrival that originally rested; its recorded
            # cancel no longer applies. Skipped and counted, never invented.
            if order.status not in (PaperOrderStatus.RESTING, PaperOrderStatus.FILLED) or order.cancel_submitted_at_ms is not None:
                skipped[order.status.value] += 1
                continue
            paper.submit_cancel(client, c['arrival_latency_ms'], c['effective_latency_ms'])
        schedule_until(end_ms)
        paper.advance_to(end_ms, on_event=observer)
    finally:
        venue.close()
    observer.cancels_skipped = dict(skipped)
    return summary, original, paper, observer


def fill_key(r):
    return (r['client_order_id'], r['exchange_timestamp_ms'], r['fill_quantity'])


def compare_fill_sets(original, replayed):
    a, b = Counter(fill_key(r) for r in original), Counter(fill_key(r) for r in replayed)
    common = sum((a & b).values())
    lost, new = sum((a - b).values()), sum((b - a).values())
    return dict(original=sum(a.values()), replayed=sum(b.values()), common=common, lost=lost, new=new,
                change=(lost + new) / sum(a.values()) if a else None)


def fill_quality(fills, orders, times, mids, end_ms):
    num5 = numsc = den5 = densc = 0.0
    for r in fills:
        o = orders[r['client_order_id']]
        s, p, q = sign(o['side']), F(r['fill_price']), F(r['fill_quantity'])
        t = r['exchange_timestamp_ms']
        w = float(p * q)
        m0 = mid_before(times, mids, t)
        m5 = mid_at_or_before(times, mids, t + 5000, end_ms)
        if m0 is not None:
            numsc += w * float(s * (m0 - p) / p * 10000); densc += w
        if m5 is not None:
            num5 += w * float(s * (m5 - p) / p * 10000); den5 += w
    return dict(markout_5s_bps=num5 / den5 if den5 else None, spread_capture_bps=numsc / densc if densc else None,
                notional=densc)


def passive_crosses(orders_snapshot, fills, times, bids, asks, end_ms):
    last, fill_times = {}, {}
    for r in fills:
        last[r['client_order_id']] = max(last.get(r['client_order_id'], 0), r['exchange_timestamp_ms'])
        fill_times.setdefault(r['client_order_id'], []).append(r['exchange_timestamp_ms'])
    never = then = 0
    for o in orders_snapshot:
        if o['status'] == 'REJECTED' or o['arrival_at_ms'] is None:
            continue
        end = o['cancel_effective_at_ms'] if o['cancel_effective_at_ms'] is not None else (last.get(o['client_order_id'], end_ms) if o['status'] == 'FILLED' else end_ms)
        tc = first_cross(o['side'], F(o['price']), o['arrival_at_ms'], end, times, bids, asks)
        if tc is None:
            continue
        if any(t >= tc for t in fill_times.get(o['client_order_id'], ())):
            then += 1
        else:
            never += 1
    return dict(crossed_never_filled=never, crossed_then_filled=then)


def run_market(run_dir, catalog_dir, dataset, parent, delta_ms, exclude_consecutive_x0=False):
    summary, original, paper, observer = reexecute_aligned(run_dir, catalog_dir, dataset, parent, delta_ms, exclude_consecutive_x0)
    replayed = [plain(r) for r in paper.execution_responses_snapshot() if r.fill_id is not None]
    original_fills = [r for r in original['paper_responses'] if r['fill_id'] is not None]
    orders_now = plain(paper.orders_snapshot())
    orders = {o['client_order_id']: o for o in orders_now}
    status_now = {a['client_order_id']: a['status'] for a in plain(paper.maker_arrival_assessments())}
    status_then = {a['client_order_id']: a['status'] for a in original['maker_arrivals']}
    changed = sum(1 for k, v in status_then.items() if status_now.get(k) != v)
    ref = reference(catalog_dir, summary['symbol'], summary['end_exchange_ms'] + delta_ms)
    times = [t - delta_ms for t in ref['times']]
    end_ms = summary['end_exchange_ms']
    classes = Counter('AT_PRICE' if observer.fill_trade[r['fill_id']][1] == F(r['fill_price']) else 'THROUGH' for r in replayed)
    return dict(symbol=summary['symbol'], delta_ms=delta_ms, exclude_consecutive_x0=exclude_consecutive_x0,
                fills=compare_fill_sets(original_fills, replayed), fill_classes=dict(classes),
                maker_status=dict(Counter(status_now.values())), maker_status_original=dict(Counter(status_then.values())),
                maker_status_changed_share=changed / len(status_then) if status_then else None,
                unmodeled=len(paper.unmodeled_fill_opportunities()), unmodeled_original=len(original['unmodeled_opportunities']),
                recorded_commands_skipped=observer.cancels_skipped,
                queue_at_arrival=dict(Counter('KNOWN' if a['initialized'] else 'UNKNOWN' for a in observer.arrival.values())),
                passive=passive_crosses(orders_now, replayed, times, ref['bids'], ref['asks'], end_ms),
                quality=fill_quality(replayed, orders, times, ref['mids'], end_ms),
                quality_original_reference=fill_quality(original_fills, {o['client_order_id']: o for o in original['orders']},
                                                        ref['times'], ref['mids'], end_ms))


# ---------------------------------------------------------------------------
# ADDENDUM-01 evidence: consecutive-X0 prints versus standard prints
# ---------------------------------------------------------------------------

def consumption(q0, q_after, print_quantity):
    """Did the visible level at the print price drop by at least the print quantity?"""
    drop = q0 - q_after
    return 'CONSUMED_GE_PRINT' if drop >= print_quantity else 'DROP_LT_PRINT' if drop > 0 else 'NO_DROP'


def x0_evidence(catalog_dir, symbol, end_ms, window_ms=300):
    db = sqlite3.connect(Path(catalog_dir, 'venue.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    levels, top, pending = {'BID': {}, 'ASK': {}}, None, {}
    kinds = {}
    result = {k: Counter() for k in ('X0', 'STANDARD')}
    position = {k: Counter() for k in ('X0', 'STANDARD')}
    notional = Counter()
    try:
        for (payload,) in db.execute('SELECT payload FROM events WHERE symbol=? AND t<=? ORDER BY t,priority,seq,item', (symbol, end_ms + window_ms)):
            row = json.loads(payload)
            e, t = row['event'], row['event']['exchange_timestamp_ms']
            if 'taker_side' in e:
                if t > end_ms:
                    continue
                k = 'X0' if is_consecutive_x0(e['trade_id']) else 'STANDARD'
                kinds[e['trade_id']] = k
                price, q = F(e['price']), F(e['quantity'])
                notional[k] += float(price * q)
                position[k]['NO_TOP' if top is None else print_position(hit_side(e['taker_side']), price, top[0], top[1])] += 1
                sides = [s for s in ('BID', 'ASK') if price in levels[s]]
                if not sides:
                    result[k]['NO_VISIBLE_LEVEL_AT_PRICE'] += 1
                for s in sides:
                    pending.setdefault((s, price), []).append((t, levels[s][price], q, k))
            elif 'displayed_quantity' in e:
                s, price, q = e['side'], F(e['price']), F(e['displayed_quantity'])
                for t0, q0, pq, k in pending.pop((s, price), []):
                    result[k][consumption(q0, q, pq) if t - t0 <= window_ms else 'NO_UPDATE_IN_WINDOW'] += 1
                if q == 0:
                    levels[s].pop(price, None)
                else:
                    levels[s][price] = q
            elif row['provenance'] == 'OWNED_TOP_PUBLICATION_PROXY':
                top = (F(e['best_bid']), F(e['best_ask']))
    finally:
        db.close()
    for left in pending.values():
        for _, _, _, k in left:
            result[k]['NO_UPDATE_IN_WINDOW'] += 1
    total = sum(notional.values())
    out = {}
    for k in ('X0', 'STANDARD'):
        n = sum(result[k].values())
        out[k] = dict(prints=sum(position[k].values()), notional_share=notional[k] / total if total else None,
                      position=dict(position[k]), consumption=dict(result[k]),
                      consumed_rate=result[k]['CONSUMED_GE_PRINT'] / n if n else None)
    return out, kinds


# ---------------------------------------------------------------------------
# ADDENDUM-02 price-priority test of every simulated fill
# ---------------------------------------------------------------------------

def priority_class(better_exists, better_decreased, at_price_dropped_ge_print):
    if better_exists:
        return 'CONSUMED_BETTER' if better_decreased else 'BYPASS'
    return 'CONSUMED_AT_PRICE' if at_price_dropped_ge_print else 'UNDETERMINED'


def priority_test(catalog_dir, symbol, end_ms, fills, window_ms=300, placebo_offset_ms=2000):
    """fills: dicts with trade_id, side (our order side), print_price, print_quantity. One record per
    distinct print; REAL evaluated just before the print, PLACEBO at print time - offset."""
    groups = {}
    for f in fills:
        groups.setdefault(f['trade_id'], dict(side=f['side'], price=f['print_price'], quantity=f['print_quantity']))
    levels = {'BID': {}, 'ASK': {}}
    pending, records = {}, {}

    def open_check(key, kind, now):
        g = groups[key]
        side, price = g['side'], g['price']
        better = [lv for lv in levels[side] if (lv > price if side == 'BID' else lv < price)]
        record = dict(better_exists=bool(better), better_decreased=False, at_price_drop=Fraction(0),
                      quantity=g['quantity'], deadline=now + window_ms)
        records[(key, kind)] = record
        for lv in better:
            pending.setdefault((side, lv), []).append((record, levels[side][lv], 'better'))
        if price in levels[side]:
            pending.setdefault((side, price), []).append((record, levels[side][price], 'at'))

    db = sqlite3.connect(Path(catalog_dir, 'venue.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    try:
        times = {}
        for (payload,) in db.execute('SELECT payload FROM events WHERE symbol=? AND priority=0 AND t<=?', (symbol, end_ms)):
            e = json.loads(payload)['event']
            if e['trade_id'] in groups:
                times[e['trade_id']] = e['exchange_timestamp_ms']
        placebo_queue = sorted((t - placebo_offset_ms, key) for key, t in times.items())
        qi = 0
        for (payload,) in db.execute('SELECT payload FROM events WHERE symbol=? AND t<=? ORDER BY t,priority,seq,item',
                                     (symbol, end_ms + window_ms)):
            e = json.loads(payload)['event']
            t = e['exchange_timestamp_ms']
            while qi < len(placebo_queue) and placebo_queue[qi][0] < t:
                open_check(placebo_queue[qi][1], 'PLACEBO', placebo_queue[qi][0])
                qi += 1
            if 'taker_side' in e:
                if e['trade_id'] in groups and t <= end_ms:
                    open_check(e['trade_id'], 'REAL', t)
            elif 'displayed_quantity' in e:
                side, price, q = e['side'], F(e['price']), F(e['displayed_quantity'])
                for record, q0, role in pending.get((side, price), []):
                    if t > record['deadline']:
                        continue
                    if role == 'better' and q < q0:
                        record['better_decreased'] = True
                    if role == 'at':
                        record['at_price_drop'] = max(record['at_price_drop'], q0 - q)
                if q == 0:
                    levels[side].pop(price, None)
                else:
                    levels[side][price] = q
    finally:
        db.close()
    out = {}
    for (key, kind), r in records.items():
        out.setdefault(key, {})[kind] = priority_class(r['better_exists'], r['better_decreased'], r['at_price_drop'] >= r['quantity'])
    return out


# ---------------------------------------------------------------------------
# Verdicts
# ---------------------------------------------------------------------------

def market_verdict(curve, runs):
    """curve: curve_market output; runs: {delta: run_market output} including the chosen delta."""
    chosen = curve['delta_star'] if curve['delta_star_kind'] == 'INTERIOR' else 100
    r = runs.get(chosen)
    if r is None:
        return dict(chosen_delta=chosen, verdict='NOT_EVALUABLE')
    base = r['quality_original_reference']['markout_5s_bps']
    mk = r['quality']['markout_5s_bps']
    markout_change = None if base is None or mk is None else mk - base
    robust = (r['fills']['change'] is not None and r['fills']['change'] <= 0.10 and r['maker_status_changed_share'] <= 0.02
              and markout_change is not None and abs(markout_change) <= 0.25 * abs(base))
    return dict(chosen_delta=chosen, lag_identified=curve['lag_identified'], fill_set_change=r['fills']['change'],
                maker_status_changed_share=r['maker_status_changed_share'], markout_change_bps=markout_change,
                original_markout_bps=base, verdict='ROBUST' if robust else 'SENSITIVE')


def overall(validation_ok, verdicts):
    if not validation_ok:
        return 'NOT_EVALUABLE'
    if any(v['verdict'] == 'SENSITIVE' for v in verdicts.values()):
        return 'ADOPT_ALIGNED_BOOK_AS_RESEARCH_DEFAULT'
    return 'KEEP_AS_DOCUMENTED_BIAS'


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def load_inputs(evidence):
    raw = (HERE / 'PROTOCOL.json').read_bytes()
    protocol = json.loads(raw)
    root = HERE.parent.parent
    for key, ref in protocol['references'].items():
        if sha256(root / ref['path']) != ref['sha256']:
            raise ValueError(f'{key} hash mismatch')
    exe = json.loads((root / protocol['references']['exe01_protocol']['path']).read_text(encoding='utf-8'))
    parent = json.loads((root / protocol['references']['e3b4_protocol']['path']).read_text(encoding='utf-8'))
    if evidence is not None and sha256(Path(evidence) / 'catalog' / 'CATALOG.json') != exe['evidence']['catalog_json_sha256']:
        raise ValueError('catalog hash mismatch')
    return raw, protocol, exe, parent


def run_dir_checked(evidence, exe, market):
    run_dir = Path(evidence) / 'runs_seed0' / 'PRIMARY' / market
    for name, file in (('summary', 'SUMMARY.json'), ('orders', 'ORDERS.json'), ('trace', 'TRACE.jsonl.gz')):
        if sha256(run_dir / file) != exe['evidence']['runs']['PRIMARY'][market][name]:
            raise ValueError(f'{market}/{file} hash mismatch')
    return run_dir


def end_of(run_dir):
    return json.loads((Path(run_dir) / 'SUMMARY.json').read_text(encoding='utf-8'))['end_exchange_ms']


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('validate', 'curve', 'x0', 'priority', 'run', 'evaluate'):
        p = sub.add_parser(name)
        p.add_argument('--output', required=True)
        if name != 'evaluate':
            p.add_argument('--evidence', required=True)
        if name == 'run':
            p.add_argument('--dataset', required=True)
            p.add_argument('--market', required=True)
            p.add_argument('--delta', type=int, required=True)
            p.add_argument('--exclude-x0', action='store_true', help='drop consecutive-X0 prints (ADDENDUM-01)')
    args = parser.parse_args(argv)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    raw, protocol, exe, parent = load_inputs(getattr(args, 'evidence', None))
    sha = hashlib.sha256(raw).hexdigest()
    if args.command == 'validate':
        result = {}
        for m in MARKETS:
            run_dir = run_dir_checked(args.evidence, exe, m)
            path, end = Path(args.evidence) / 'catalog' / 'venue.sqlite', end_of(run_dir)
            n, equal = 0, True
            a, b = catalog_events(path, f'{m}/USDT', end_exchange_ms=end), aligned_catalog_events(path, f'{m}/USDT', end_exchange_ms=end, delta_ms=0)
            for x, y in zip(a, b):
                n += 1
                if x != y:
                    equal = False
                    break
            leftover = next(a, None) is not None or next(b, None) is not None
            result[m] = dict(events=n, identical=equal and not leftover)
            print(json.dumps(dict(market=m, **result[m])), flush=True)
        save(out / 'VALIDATION.json', dict(protocol_sha256=sha, markets=result, status='PASS' if all(v['identical'] for v in result.values()) else 'FAIL'))
    elif args.command == 'curve':
        result = {}
        for m in MARKETS:
            run_dir = run_dir_checked(args.evidence, exe, m)
            result[m] = curve_market(Path(args.evidence) / 'catalog', f'{m}/USDT', end_of(run_dir), protocol['alignment_model']['grid_ms'])
            print(json.dumps(dict(market=m, delta_star=result[m]['delta_star'], kind=result[m]['delta_star_kind'],
                                  opposite={d: round(v['opposite_share'], 4) for d, v in result[m]['curve'].items()})), flush=True)
        save(out / 'CURVE.json', dict(protocol_sha256=sha, markets=result))
    elif args.command == 'x0':
        result = {}
        exe_results = HERE.parent / 'ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS' / 'results' / 'runs' / 'PRIMARY'
        for m in MARKETS:
            run_dir = run_dir_checked(args.evidence, exe, m)
            evidence, kinds = x0_evidence(Path(args.evidence) / 'catalog', f'{m}/USDT', end_of(run_dir))
            fills = {k: dict(fills=0, notional=0.0, abcd_quote=0.0) for k in ('X0', 'STANDARD')}
            with open(exe_results / m / 'FILLS_CLASSIFIED.csv', encoding='utf-8') as f:
                for r in csv.DictReader(f):
                    k = kinds.get(r['trade_id'], 'STANDARD')
                    fills[k]['fills'] += 1
                    fills[k]['notional'] += float(r['notional'])
                    fills[k]['abcd_quote'] += sum(float(r[x]) for x in 'ABCD')
            both = [evidence[k] for k in ('X0', 'STANDARD') if evidence[k]['prints'] >= 30]
            rule = (None if len(both) < 2 or evidence['STANDARD']['consumed_rate'] in (None, 0)
                    else evidence['X0']['consumed_rate'] <= 0.5 * evidence['STANDARD']['consumed_rate'])
            result[m] = dict(evidence, exe01_fills=fills, adoption_rule_met=rule)
            print(json.dumps(dict(market=m, x0_prints=evidence['X0']['prints'], x0_consumed=evidence['X0']['consumed_rate'],
                                  standard_consumed=evidence['STANDARD']['consumed_rate'], rule=rule)), flush=True)
        evaluable = [v['adoption_rule_met'] for v in result.values() if v['adoption_rule_met'] is not None]
        save(out / 'X0_EVIDENCE.json', dict(protocol_sha256=sha, addendum_sha256=sha256(HERE / 'PROTOCOL_ADDENDUM.json'), markets=result,
                                            exclusion_adopted=bool(evaluable) and all(evaluable)))
    elif args.command == 'priority':
        exe_results = HERE.parent / 'ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS' / 'results' / 'runs' / 'PRIMARY'
        result = {}
        for m in MARKETS:
            run_dir = run_dir_checked(args.evidence, exe, m)
            with open(exe_results / m / 'FILLS_CLASSIFIED.csv', encoding='utf-8') as f:
                rows = list(csv.DictReader(f))
            fills = [dict(trade_id=r['trade_id'], side=r['side'], print_price=F(r['print_price']),
                          print_quantity=F(r['print_quantity'])) for r in rows]
            classes = priority_test(Path(args.evidence) / 'catalog', f'{m}/USDT', end_of(run_dir), fills)
            kind_of = lambda r: 'X0' if is_consecutive_x0(r['trade_id']) else 'STANDARD'
            table = {}
            for r in rows:
                c = classes.get(r['trade_id'], {}).get('REAL', 'MISSING')
                cell = table.setdefault(kind_of(r), {}).setdefault(c, dict(fills=0, notional=0.0, abcd_quote=0.0))
                cell['fills'] += 1
                cell['notional'] += float(r['notional'])
                cell['abcd_quote'] += sum(float(r[x]) for x in 'ABCD')
            placebo = {k: Counter(classes.get(r['trade_id'], {}).get('PLACEBO', 'MISSING') for r in rows if kind_of(r) == k)
                       for k in ('X0', 'STANDARD')}
            std = table.get('STANDARD', {})
            n_std = sum(v['fills'] for v in std.values())
            bypass_std = std.get('BYPASS', {}).get('fills', 0) / n_std if n_std else None
            consumed_std = ((std.get('CONSUMED_BETTER', {}).get('fills', 0) + std.get('CONSUMED_AT_PRICE', {}).get('fills', 0)) / n_std
                            if n_std else None)
            n_pl = sum(placebo['STANDARD'].values())
            placebo_consumed = (placebo['STANDARD']['CONSUMED_BETTER'] + placebo['STANDARD']['CONSUMED_AT_PRICE']) / n_pl if n_pl else None
            informative = (n_std >= 30 and bypass_std <= 0.20 and placebo_consumed is not None and placebo_consumed < consumed_std)
            plausible = sum(v['abcd_quote'] for t in table.values() for c, v in t.items() if c in ('CONSUMED_BETTER', 'CONSUMED_AT_PRICE'))
            result[m] = dict(table=table, placebo={k: dict(v) for k, v in placebo.items()}, standard_bypass_share=bypass_std,
                             standard_consumed_share=consumed_std, placebo_standard_consumed_share=placebo_consumed,
                             informative=informative,
                             static_abcd_quote=dict(all=sum(v['abcd_quote'] for t in table.values() for v in t.values()),
                                                    standard_only=sum(v['abcd_quote'] for v in std.values()), plausible_only=plausible))
            print(json.dumps(dict(market=m, informative=informative,
                                  classes={k: {c: v['fills'] for c, v in t.items()} for k, t in table.items()})), flush=True)
        save(out / 'PRIORITY.json', dict(protocol_sha256=sha, addendum_02_sha256=sha256(HERE / 'PROTOCOL_ADDENDUM_02.json'), markets=result))
    elif args.command == 'run':
        started = time.time()
        run_dir = run_dir_checked(args.evidence, exe, args.market)
        result = run_market(run_dir, Path(args.evidence) / 'catalog', args.dataset, parent, args.delta, args.exclude_x0)
        result['protocol_sha256'] = sha
        target = out / 'runs' / args.market
        target.mkdir(parents=True, exist_ok=True)
        save(target / f"DELTA_{args.delta}{'_X0EX' if args.exclude_x0 else ''}.json", result)
        print(json.dumps(dict(market=args.market, delta=args.delta, fills=result['fills'], status_changed=result['maker_status_changed_share'],
                              seconds=round(time.time() - started, 1)), sort_keys=True), flush=True)
    else:
        validation = json.loads((out / 'VALIDATION.json').read_text(encoding='utf-8'))
        curves = json.loads((out / 'CURVE.json').read_text(encoding='utf-8'))['markets']
        verdicts = {}
        for m in MARKETS:
            runs = {}
            for path in sorted((out / 'runs' / m).glob('DELTA_*.json')):
                data = json.loads(path.read_text(encoding='utf-8'))
                if not data.get('exclude_consecutive_x0'):
                    runs[data['delta_ms']] = data
            curve = dict(curves[m], curve={int(k): v for k, v in curves[m]['curve'].items()})
            verdicts[m] = market_verdict(curve, runs)
        result = dict(protocol_sha256=sha, validation=validation['status'], markets=verdicts, overall=overall(validation['status'] == 'PASS', verdicts))
        save(out / 'EVALUATION.json', result)
        print(json.dumps(dict(overall=result['overall'], markets={m: v['verdict'] for m, v in verdicts.items()})), flush=True)


if __name__ == '__main__':
    main()
