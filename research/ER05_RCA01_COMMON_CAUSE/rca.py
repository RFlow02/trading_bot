"""ER05-RCA-01: temporal-causal reconstruction of every decision and order of completed
E3B-4 runs, quote deterioration and common-cause hypothesis tests.

Read-only over owner outputs and the venue catalog, ex post. Reuses EXE-01
(analyse_run: fills with A/B/C/D, native-trade events) and E3B-4 helpers. No replay,
no fill invented, no probability assigned. Money in Fraction; floats only in statistics.

    python -B -s -m research.ER05_RCA01_COMMON_CAUSE.rca --evidence E --dataset D --output OUT
"""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import time

from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import F, as_str, mid_at_or_before, mid_before, sign
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import read_trace, save
from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import (BLOCK_MS, LIFECYCLE, analyse_run, bootstrap_difference,
    group_stats, matched_difference, reference, sha256, tercile, tercile_edges)

HERE = Path(__file__).parent
NS = 1_000_000
RUNS = ('PRIMARY', 'TIMING_FAST', 'TIMING_SLOW')
MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
COVERED = ('FILLED_THROUGH', 'FILLED_AT_PRICE', 'AT_PRICE_UNKNOWN_QUEUE', 'AT_PRICE_QUEUE_AHEAD', 'NOT_REACHED')
GAP_WINDOW_MS = 1000


# ---------------------------------------------------------------------------
# Pure definitions (unit tested)
# ---------------------------------------------------------------------------

def bps(value, price):
    return float(value / price * 10000)


def quote_metrics(side, price, mid_dec, mid_arr, touch_dec_same, touch_arr_same, touch_arr_opposite):
    """Signed decision-to-arrival metrics of one order (protocol order_metrics)."""
    s = sign(side)
    out = dict(edge_dec_bps=bps(s * (mid_dec - price), price), edge_arr_bps=bps(s * (mid_arr - price), price),
               displacement_bps=bps(s * (mid_arr - mid_dec), price))
    out['deterioration_bps'] = out['edge_dec_bps'] - out['edge_arr_bps']
    out['touch_gap_dec_bps'] = bps(s * (price - touch_dec_same), price)
    out['touch_gap_arr_bps'] = None if touch_arr_same is None else bps(s * (price - touch_arr_same), price)
    out['competitiveness_change_bps'] = None if touch_arr_same is None else out['touch_gap_arr_bps'] - out['touch_gap_dec_bps']
    out['cross_margin_arr_bps'] = None if touch_arr_opposite is None else bps(s * (price - touch_arr_opposite), price)
    return out


def timing_terms(cutoff_local_ns, depth_received_ms, depth_timestamp_ms, anchor_local_ns, first_publication_ns):
    """Identified local information age and the R-S term relative to the session anchor (ms)."""
    return dict(information_age_ms=cutoff_local_ns // NS - depth_received_ms,
                rs_raw_ms=(depth_received_ms - anchor_local_ns // NS) - (depth_timestamp_ms - first_publication_ns // NS))


def venue_age_identity_error(venue_age_ms, anchor_offset_ms, decision_to_arrival_ms, information_age_ms, rs_raw_ms):
    """venue age at arrival = anchor offset + decision-to-arrival + local age + R-S term (ms rounding only)."""
    return venue_age_ms - (anchor_offset_ms + decision_to_arrival_ms + information_age_ms + rs_raw_ms)


def resting_deterioration(side, price, mid_arr, mid_end):
    """Exact per-unit (Fraction) and bps: edge at arrival minus edge at the end mid."""
    exact = sign(side) * (mid_arr - mid_end)
    return exact, bps(exact, price)


def outcome(status, filled_quantity, quantity):
    if status == 'REJECTED':
        return 'REJECTED'
    if status == 'FILLED':
        return 'FILLED'
    if filled_quantity > 0:
        return 'PARTIAL_CANCELLED'
    return 'UNFILLED_CANCELLED' if status == 'REMOVED' else 'UNFILLED_AT_END'


def gap_index(spans):
    """spans: same-side accepted (arrival, end). Returns sorted arrivals and the running max of ends."""
    spans = sorted(spans)
    arrivals, prefix, top = [], [], None
    for a, e in spans:
        top = e if top is None else max(top, e)
        arrivals.append(a)
        prefix.append(top)
    return arrivals, prefix


def first_after_gap(index, arrival_ms, window_ms=GAP_WINDOW_MS):
    """True if no same-side order arrived strictly before arrival_ms and was still active
    (end > arrival_ms - window) during the window before this arrival."""
    arrivals, prefix = index
    i = bisect_left(arrivals, arrival_ms)
    return i == 0 or prefix[i - 1] <= arrival_ms - window_ms


def blind_flags(fills):
    """fills: (generated_local_ns, available_local_ns, key) in generation order. A fill is blind
    if an earlier fill was generated before it and became available only after it."""
    flags, pending_max = {}, None
    for generated, available, key in fills:
        flags[key] = pending_max is not None and pending_max > generated
        pending_max = available if pending_max is None else max(pending_max, available)
    return flags


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    out = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            out[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return out


def spearman(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a is not None and b is not None]
    if len(pairs) < 3 or len({a for a, _ in pairs}) < 3 or len({b for _, b in pairs}) < 3:
        return None             # too few points or distinct values: a rank correlation would be degenerate
    rx, ry = ranks([a for a, _ in pairs]), ranks([b for _, b in pairs])
    n = len(pairs)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = (sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry)) ** 0.5
    return None if den == 0 else dict(rho=num / den, n=n)


def rate_items(rows, flag):
    """(time, 1.0/0.0, 1.0) items: block-bootstrap of a rate."""
    return [(r['decision_ms'], 1.0 if flag(r) else 0.0, 1.0) for r in rows]


def compare(a, b):
    """mean(a) - mean(b) with the EXE-01 joint block bootstrap; evaluable as in the protocol."""
    sa, sb = group_stats(a), group_stats(b)
    evaluable = sa['evaluable'] and sb['evaluable']
    diff = None if sa['mean'] is None or sb['mean'] is None else sa['mean'] - sb['mean']
    return dict(a=sa, b=sb, difference=diff, evaluable=evaluable, ci95=bootstrap_difference(a, b) if evaluable else None)


# ---------------------------------------------------------------------------
# Reconstruction of one run
# ---------------------------------------------------------------------------

def reconstruct(run_dir, catalog_dir, dataset, parent):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    orders_doc = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    timing = parent['timing_scenarios'][summary['run']['timing']]
    session = parent['session']
    anchor_local = session['anchor_local_ns']
    first_pub = session['first_publication_exchange_ns']
    anchor_exchange = first_pub + timing['anchor_offset_ns']
    to_e_ms = lambda local_ns: (anchor_exchange + local_ns - anchor_local) // NS
    to_l_ns = lambda e_ms: e_ms * NS - anchor_exchange + anchor_local
    end_ms = summary['end_exchange_ms']
    exe = analyse_run(run_dir, catalog_dir, dataset, parent)
    ref = reference(catalog_dir, summary['symbol'], end_ms)
    times, mids = ref['times'], ref['mids']
    orders = {o['client_order_id']: o for o in orders_doc['orders']}
    assessments = {a['client_order_id']: a for a in orders_doc['maker_arrivals']}

    decisions, placed, feedback = [], {}, []
    for r in read_trace(run_dir / 'TRACE.jsonl.gz'):
        if r['kind'] == 'DECISION':
            m, acc, d = r['view']['market'], r['accounting'], r['decision']
            cutoff_ms = r['cutoff_local_ns'] // NS
            bid, ask = F(m['best_bid']), F(m['best_ask'])
            mid = (bid + ask) / 2
            base, quote = F(acc['base_quantity']), F(acc['quote_quantity'])
            ratio = base * mid / (base * mid + quote)
            reasons = {}
            for p in d['oms_result']['planned_actions']:
                desired = p['action']['desired_order']
                if desired and any(c['command_type'] == 'PLACE' for c in p['plan']['commands']):
                    reasons[(desired['side'], desired['price'], desired['quantity'])] = p['plan']['reason']
            dec = dict(cutoff_local_ns=r['cutoff_local_ns'], decision_ms=to_e_ms(r['cutoff_local_ns']), mid=mid, bid=bid, ask=ask,
                       ratio=ratio, base=base, exposure=base * mid, ticker_age_ms=cutoff_ms - m['ticker_received_ms'],
                       **timing_terms(r['cutoff_local_ns'], m['depth_received_ms'], m['depth_timestamp_ms'], anchor_local, first_pub),
                       depth_timestamp_ms=m['depth_timestamp_ms'], depth_received_ms=m['depth_received_ms'],
                       commands=Counter(c['command']['command_type'] for c in d['oms_result']['prepared_commands']))
            decisions.append(dec)
            for c in d['oms_result']['prepared_commands']:
                if c['command']['command_type'] == 'PLACE':
                    o = c['order']
                    placed[o['client_order_id']] = dict(decision=len(decisions) - 1,
                        oms_reason=reasons.get((o['side'], o['price'], o['original_quantity']), 'UNMATCHED'))
        elif r['kind'] == 'FEEDBACK' and r['applied_fill_id'] is not None:
            feedback.append(dict(fill_id=r['applied_fill_id'], generated_ns=r['generated_exchange_ns'],
                                 available_local_ns=r['available_local_ns'],
                                 before=r['accounting_before'], after=r['accounting_after']))
    median_rs = sorted(d['rs_raw_ms'] for d in decisions)[len(decisions) // 2]
    for d in decisions:
        d['rs_variation_ms'] = d['rs_raw_ms'] - median_rs

    # ---- intervals, first-after-gap ----------------------------------------------
    fills_by_order = defaultdict(list)
    for f in exe['fills']:
        fills_by_order[f['client_order_id']].append(f)
    def end_of(o):
        if o['cancel_effective_at_ms'] is not None:
            return o['cancel_effective_at_ms']
        if o['status'] == 'FILLED':
            return max(f['fill_ms'] for f in fills_by_order[o['client_order_id']])
        return end_ms
    side_spans = {s: gap_index([(o['arrival_at_ms'], end_of(o)) for o in orders.values()
                                if o['side'] == s and o['status'] != 'REJECTED']) for s in ('BID', 'ASK')}

    # ---- orders -------------------------------------------------------------------
    rows, excluded, invariants = [], Counter(), Counter()
    for client, info in placed.items():
        o = orders.get(client)
        if o is None:
            invariants['placed_missing_in_orders'] += 1
            continue
        d = decisions[info['decision']]
        side, p = o['side'], F(o['price'])
        arrival = o['arrival_at_ms']
        m_arr = mid_at_or_before(times, mids, arrival, end_ms)
        a = assessments.get(client, {})
        top_bid, top_ask = a.get('top_best_bid'), a.get('top_best_ask')
        if m_arr is None:
            excluded['no_arrival_mid'] += 1
            continue
        same_arr = None if top_bid is None else F(top_bid if side == 'BID' else top_ask)
        opp_arr = None if top_bid is None else F(top_ask if side == 'BID' else top_bid)
        q = quote_metrics(side, p, d['mid'], m_arr, d['bid'] if side == 'BID' else d['ask'], same_arr, opp_arr)
        filled = sum((f['quantity'] for f in fills_by_order.get(client, [])), Fraction(0))
        out = outcome(o['status'], filled, F(o['quantity']))
        row = dict(client_order_id=client, side=side, price=p, quantity=F(o['quantity']), decision_ms=d['decision_ms'],
                   submitted_ms=o['submitted_at_ms'], arrival_ms=arrival, oms_reason=info['oms_reason'],
                   maker_status=a.get('status'), maker_reason=a.get('reason'), outcome=out,
                   information_age_ms=d['information_age_ms'], ticker_age_ms=d['ticker_age_ms'], rs_variation_ms=d['rs_variation_ms'],
                   venue_information_age_at_arrival_ms=arrival - d['depth_timestamp_ms'],
                   decision_to_arrival_ms=arrival - d['decision_ms'], ratio_at_decision=d['ratio'], **q)
        if row['information_age_ms'] < 0:
            invariants['negative_information_age'] += 1
        if row['decision_to_arrival_ms'] != timing['outbound_ns'] // NS:
            invariants['decision_to_arrival_not_declared'] += 1
        if abs(venue_age_identity_error(row['venue_information_age_at_arrival_ms'], timing['anchor_offset_ns'] // NS,
                                        row['decision_to_arrival_ms'], d['information_age_ms'], d['rs_raw_ms'])) > 1:
            invariants['venue_age_identity_violation'] += 1
        if out == 'REJECTED':
            if not ((q['cross_margin_arr_bps'] is not None and q['cross_margin_arr_bps'] >= 0) or a.get('reason') in ('NEWER_OPPOSITE_LEVEL',)):
                invariants['reject_without_cross'] += 1
        else:
            end = end_of(o)
            fl = sorted(fills_by_order.get(client, []), key=lambda f: (f['fill_ms'], f['fill_id']))
            m_end = mid_before(times, mids, fl[0]['fill_ms']) if fl else mid_before(times, mids, end)
            exact, rd = resting_deterioration(side, p, m_arr, m_end) if m_end is not None else (None, None)
            row.update(end_ms=end, resting_age_ms=end - arrival, resting_deterioration_bps=rd,
                       first_after_gap=first_after_gap(side_spans[side], arrival))
            if fl:
                first = fl[0]
                row.update(first_fill_class=first['fill_class'], first_fill_ms=first['fill_ms'], fill_age_ms=first['fill_ms'] - arrival,
                           markout_5s_bps=first['markouts'][5], volatility=first['volatility'], fill_notional=float(first['notional']),
                           B_first=first['B'])
                if exact is not None and exact * first['quantity'] != -first['B']:
                    invariants['resting_deterioration_not_minus_B'] += 1
        rows.append(row)
    invariants['orders_not_placed_in_trace'] = len(set(orders) - set(placed))

    # ---- feedback and blind fills ---------------------------------------------------
    fill_side = {f['fill_id']: f for f in exe['fills']}
    fb = sorted(feedback, key=lambda x: (x['generated_ns'], x['fill_id']))
    blind = blind_flags([(to_l_ns(x['generated_ns'] // NS), x['available_local_ns'], x['fill_id']) for x in fb])
    decision_cutoffs = [d['cutoff_local_ns'] for d in decisions]
    for x in fb:
        f = fill_side[x['fill_id']]
        k = bisect_left(decision_cutoffs, x['available_local_ns'])
        x.update(side=f['side'], notional=float(f['notional']), blind=blind[x['fill_id']],
                 next_decision_after_ms=None if k >= len(decisions) else (decisions[k]['cutoff_local_ns'] - x['available_local_ns']) / NS,
                 feedback_delay_ms=(x['available_local_ns'] - to_l_ns(x['generated_ns'] // NS)) / NS)

    # ---- blocks ----------------------------------------------------------------------
    first_ms = (anchor_exchange + summary['first_decision_local_ns'] - anchor_local) // NS
    blocks = defaultdict(lambda: dict(mids=[], trades_sell=0.0, trades_all=0.0, spreads=[]))
    for t, b, a_, m in zip(times, ref['bids'], ref['asks'], mids):
        if first_ms <= t <= end_ms:
            blk = blocks[(t - first_ms) // BLOCK_MS]
            blk['mids'].append(m)
            blk['spreads'].append(float((a_ - b) / m * 10000))
    for e in exe['events']:
        blk = blocks[(e['time_ms'] - first_ms) // BLOCK_MS]
        n = float(e['print_price'] * e['print_quantity'])
        blk['trades_all'] += n
        if e['side'] == 'BID':
            blk['trades_sell'] += n
    block_rows = []
    for k in sorted(blocks):
        blk = blocks[k]
        ms = blk['mids']
        if len(ms) < 2:
            continue
        lo, hi = first_ms + k * BLOCK_MS, first_ms + (k + 1) * BLOCK_MS
        dec_in = [d for d in decisions if lo <= d['decision_ms'] < hi]
        ord_in = [r for r in rows if lo <= r['decision_ms'] < hi]
        fills_in = [f for f in exe['fills'] if lo <= f['fill_ms'] < hi]
        ev_in = [e for e in exe['events'] if lo <= e['time_ms'] < hi]
        notional = sum((f['notional'] for f in fills_in), Fraction(0))
        block_rows.append(dict(
            block=k, start_ms=lo, drift_bps=float((ms[-1] - ms[0]) / ms[0] * 10000),
            realized_variation_bps=float(sum(abs(b - a) for a, b in zip(ms, ms[1:])) / ms[0] * 10000),
            median_spread_bps=sorted(blk['spreads'])[len(blk['spreads']) // 2],
            taker_sell_share=blk['trades_sell'] / blk['trades_all'] if blk['trades_all'] else None,
            exposure_change=float(dec_in[-1]['exposure'] - dec_in[0]['exposure']) if dec_in else None,
            orders=len(ord_in), reject_rate=(sum(1 for r in ord_in if r['outcome'] == 'REJECTED') / len(ord_in)) if ord_in else None,
            cancels=sum(d['commands'].get('CANCEL', 0) for d in dec_in),
            mean_abs_displacement_bps=(sum(abs(r['displacement_bps']) for r in ord_in) / len(ord_in)) if ord_in else None,
            fills=len(fills_in), B_bps=None if not notional else float(sum((f['B'] for f in fills_in), Fraction(0)) / notional * 10000),
            CD_quote=float(sum((f['C'] + f['D'] for f in fills_in), Fraction(0))),
            lifecycle_share=(sum(1 for e in ev_in if e['cause'] in LIFECYCLE) / len(ev_in)) if ev_in else None,
            ask_base_gap_share=(sum(1 for e in ev_in if e['side'] == 'ASK' and e['cause'] and
                                    (e['cause'] == 'NO_DESIRED:NO_BASE_INVENTORY' or e['cause'].startswith('NO_DESIRED:BASE_BELOW_')))
                                / max(1, sum(1 for e in ev_in if e['side'] == 'ASK')))))
    return dict(symbol=summary['symbol'], run=summary['scenario'], orders=rows, decisions=decisions, feedback=fb, blocks=block_rows,
                exe=exe, excluded=dict(excluded), invariants={k: v for k, v in invariants.items()}, first_ms=first_ms)


# ---------------------------------------------------------------------------
# Per-run analysis (stages B and D)
# ---------------------------------------------------------------------------

def items(rows, key, weight=None):
    return [(r['decision_ms'], r[key], 1.0 if weight is None else r[weight]) for r in rows if r.get(key) is not None]


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def analyse(rec):
    rows, exe = rec['orders'], rec['exe']
    accepted = [r for r in rows if r['outcome'] != 'REJECTED']
    filled = [r for r in accepted if r.get('first_fill_class')]
    edges = tercile_edges([r['information_age_ms'] for r in rows])
    for r in rows:
        r['age_tercile'] = tercile(r['information_age_ms'], edges)
    det_edges = tercile_edges([r['deterioration_bps'] for r in accepted])
    for r in accepted:
        r['deterioration_tercile'] = tercile(r['deterioration_bps'], det_edges)
    by_outcome = {}
    for name in ('REJECTED', 'FILLED', 'PARTIAL_CANCELLED', 'UNFILLED_CANCELLED', 'UNFILLED_AT_END'):
        group = [r for r in rows if r['outcome'] == name]
        by_outcome[name] = dict(n=len(group), deterioration_bps=mean([r['deterioration_bps'] for r in group]),
                                abs_displacement_bps=mean([abs(r['displacement_bps']) for r in group]),
                                edge_dec_bps=mean([r['edge_dec_bps'] for r in group]), edge_arr_bps=mean([r['edge_arr_bps'] for r in group]),
                                competitiveness_change_bps=mean([r['competitiveness_change_bps'] for r in group]),
                                touch_gap_dec_bps=mean([r['touch_gap_dec_bps'] for r in group]),
                                resting_deterioration_bps=mean([r.get('resting_deterioration_bps') for r in group]),
                                resting_age_ms=mean([r.get('resting_age_ms') for r in group]),
                                information_age_ms=mean([r['information_age_ms'] for r in group]))
    hi = [r for r in rows if r['age_tercile'] == 'HIGH']
    lo = [r for r in rows if r['age_tercile'] == 'LOW']
    reject = lambda r: r['outcome'] == 'REJECTED'
    h1 = dict(age_tercile_edges_ms=edges,
              reject_rate=compare(rate_items(hi, reject), rate_items(lo, reject)),
              deterioration=compare(items(hi, 'deterioration_bps'), items(lo, 'deterioration_bps')))
    fresh = [r for r in filled if r['age_tercile'] == 'LOW']
    wf = lambda rr, key: [(r['first_fill_ms'], r[key], r['fill_notional']) for r in rr if r.get(key) is not None]
    h2 = dict(fresh_fills=len(fresh), resting_deterioration=group_stats(wf(fresh, 'resting_deterioration_bps')),
              markout_5s=group_stats(wf(fresh, 'markout_5s_bps')),
              all_fills_resting_deterioration=group_stats(wf(filled, 'resting_deterioration_bps')))
    # H3: lifecycle-gap vs covered trades, print-level 5 s maker markout, matched by side x block
    ev = exe['events']
    gap = [(e['time_ms'], e['markout_print'][5], float(e['print_price'] * e['print_quantity']), e) for e in ev
           if e['cause'] in LIFECYCLE and e['markout_print'][5] is not None]
    cov = [(e['time_ms'], e['markout_print'][5], float(e['print_price'] * e['print_quantity']), e) for e in ev
           if e['event_class'] in COVERED and e['markout_print'][5] is not None]
    lifecycle = compare([g[:3] for g in gap], [c[:3] for c in cov])
    lifecycle['matched'] = matched_difference(gap, cov, lambda it: (it[3]['side'], it[0] // BLOCK_MS))
    lifecycle['share'] = sum(1 for e in ev if e['cause'] in LIFECYCLE) / len(ev) if ev else None
    lifecycle['replace_gap_share'] = sum(1 for e in ev if e['cause'] == 'NOT_PLACED:replace_cancel_required') / len(ev) if ev else None
    rej = [r for r in rows if r['outcome'] == 'REJECTED']
    acc_rows = accepted
    h3 = dict(lifecycle=lifecycle,
              reject_vs_accepted_deterioration=compare(items(rej, 'deterioration_bps'), items(acc_rows, 'deterioration_bps')),
              first_after_gap_vs_continuous_fills=compare(wf([r for r in filled if r['first_after_gap']], 'resting_deterioration_bps'),
                                                          wf([r for r in filled if not r['first_after_gap']], 'resting_deterioration_bps')),
              first_after_gap_share_of_accepted=mean([1.0 if r['first_after_gap'] else 0.0 for r in accepted]))
    # H4: feedback delay channel and adaptiveness
    fb = rec['feedback']
    bid_fb = [x for x in fb if x['side'] == 'BID']
    bid_notional = sum(x['notional'] for x in bid_fb)
    bids = [r for r in rows if r['side'] == 'BID']
    exposed = [r['edge_dec_bps'] for r in bids if r['ratio_at_decision'] >= Fraction(1, 4)]
    flat = [r['edge_dec_bps'] for r in bids if r['ratio_at_decision'] < Fraction(1, 10)]
    med = lambda v: sorted(v)[len(v) // 2] if v else None
    totals = {k: sum((f[k] for f in exe['fills']), Fraction(0)) for k in 'BCD'}
    negative = sum((-v for v in totals.values() if v < 0), Fraction(0))
    h4 = dict(blind_bid_notional_share=None if not bid_notional else sum(x['notional'] for x in bid_fb if x['blind']) / bid_notional,
              feedback_delay_ms=med([x['feedback_delay_ms'] for x in fb]),
              feedback_to_next_decision_ms=med([x['next_decision_after_ms'] for x in fb if x['next_decision_after_ms'] is not None]),
              bid_edge_exposed_minus_flat_bps=None if med(exposed) is None or med(flat) is None else med(exposed) - med(flat),
              bid_orders_exposed=len(exposed), bid_orders_flat=len(flat),
              D_share_of_negative=None if not negative else float(max(Fraction(0), -totals['D']) / negative),
              totals_quote={k: as_str(v) for k, v in totals.items()})
    # H5/H6: volatility terciles of fills (EXE-01) and best-conditions fills
    by_vol = {v: group_stats(wf([r for r in filled if r.get('volatility') == v], 'markout_5s_bps')) for v in ('LOW', 'MID', 'HIGH')}
    blocks = rec['blocks']
    h5 = dict(markout_5s_by_volatility=by_vol,
              drift_vs_exposure_change=spearman([b['drift_bps'] for b in blocks], [b['exposure_change'] for b in blocks]),
              blocks=len(blocks))
    best = [r for r in filled if r['age_tercile'] == 'LOW' and not r['first_after_gap'] and r.get('volatility') in ('LOW', 'MID')]
    h6 = dict(best_conditions_fills=len(best), markout_5s=group_stats(wf(best, 'markout_5s_bps')),
              resting_deterioration=group_stats(wf(best, 'resting_deterioration_bps')))
    # Stage D: cross-mechanism associations (descriptive)
    fill_rate_by_det = {t: dict(n=len(g), fill_rate=mean([1.0 if r.get('first_fill_class') else 0.0 for r in g]),
                                through_share=mean([1.0 if r.get('first_fill_class') == 'THROUGH' else 0.0 for r in g if r.get('first_fill_class')]))
                        for t in ('LOW', 'MID', 'HIGH') for g in [[r for r in accepted if r['deterioration_tercile'] == t]]}
    age_edges = tercile_edges([r['fill_age_ms'] for r in filled]) if filled else None
    markout_by_quote_age = None if not age_edges else {
        t: group_stats(wf([r for r in filled if tercile(r['fill_age_ms'], age_edges) == t], 'markout_5s_bps')) for t in ('LOW', 'MID', 'HIGH')}
    # inventory ratio at decision -> BID share of fills in the next 60 s (temporal order: ratio precedes fills)
    fill_times = sorted((f['fill_ms'], f['side']) for f in exe['fills'])
    ft = [t for t, _ in fill_times]
    ratio_rows = []
    for d in rec['decisions'][::10]:
        i, j = bisect_right(ft, d['decision_ms']), bisect_right(ft, d['decision_ms'] + 60000)
        sides = [s for _, s in fill_times[i:j]]
        if sides:
            ratio_rows.append((float(d['ratio']), sides.count('BID') / len(sides)))
    stage_d = dict(
        age_vs_deterioration=spearman([r['information_age_ms'] for r in rows], [r['deterioration_bps'] for r in rows]),
        age_vs_reject=spearman([r['information_age_ms'] for r in rows], [1.0 if r['outcome'] == 'REJECTED' else 0.0 for r in rows]),
        deterioration_tercile_vs_fill=fill_rate_by_det, markout_by_quote_age=markout_by_quote_age,
        realized_variation_vs_cancels=spearman([b['realized_variation_bps'] for b in blocks], [b['cancels'] for b in blocks]),
        reject_rate_vs_lifecycle_share=spearman([b['reject_rate'] for b in blocks], [b['lifecycle_share'] for b in blocks]),
        ask_base_gap_vs_exposure_change=spearman([b['ask_base_gap_share'] for b in blocks], [b['exposure_change'] for b in blocks]),
        ratio_vs_next60s_bid_fill_share=spearman([a for a, _ in ratio_rows], [b for _, b in ratio_rows]),
        realized_variation_vs_B=spearman([b['realized_variation_bps'] for b in blocks], [b['B_bps'] for b in blocks]),
        realized_variation_vs_reject_rate=spearman([b['realized_variation_bps'] for b in blocks], [b['reject_rate'] for b in blocks]),
        drift_vs_B=spearman([b['drift_bps'] for b in blocks], [b['B_bps'] for b in blocks]))
    sensitivity = dict(orders=len(rows), reject_rate=mean([1.0 if r['outcome'] == 'REJECTED' else 0.0 for r in rows]),
                       mean_abs_displacement_bps=mean([abs(r['displacement_bps']) for r in rows]),
                       mean_deterioration_bps=mean([r['deterioration_bps'] for r in rows]),
                       median_venue_information_age_at_arrival_ms=med([r['venue_information_age_at_arrival_ms'] for r in rows]),
                       median_information_age_ms=med([r['information_age_ms'] for r in rows]),
                       lifecycle_share=lifecycle['share'], replace_gap_share=lifecycle['replace_gap_share'],
                       fills=len(exe['fills']), B_bps=None if not exe['money']['turnover'] else float(totals['B'] / exe['money']['turnover'] * 10000),
                       pnl=as_str(exe['money']['equity_change']))
    timing = dict(information_age_ms=dict(median=med([r['information_age_ms'] for r in rows]), p90=sorted(r['information_age_ms'] for r in rows)[9 * len(rows) // 10]),
                  ticker_age_ms=med([r['ticker_age_ms'] for r in rows]),
                  rs_variation_ms=dict(p10=sorted(r['rs_variation_ms'] for r in rows)[len(rows) // 10], p90=sorted(r['rs_variation_ms'] for r in rows)[9 * len(rows) // 10]),
                  venue_information_age_at_arrival_ms=med([r['venue_information_age_at_arrival_ms'] for r in rows]),
                  decision_to_arrival_ms=sorted({r['decision_to_arrival_ms'] for r in rows}),
                  resting_age_ms=med([r['resting_age_ms'] for r in accepted]),
                  feedback_delay_ms=h4['feedback_delay_ms'], feedback_to_next_decision_ms=h4['feedback_to_next_decision_ms'])
    return dict(symbol=rec['symbol'], run=rec['run'], invariants=rec['invariants'], excluded=rec['excluded'], timing=timing,
                by_outcome=by_outcome, H1=h1, H2=h2, H3=h3, H4=h4, H5=h5, H6=h6, stage_d=stage_d, sensitivity=sensitivity,
                pnl_components_quote={k: as_str(v) for k, v in totals.items()})


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

ORDER_COLUMNS = ['client_order_id', 'side', 'price', 'decision_ms', 'arrival_ms', 'oms_reason', 'maker_status', 'maker_reason', 'outcome',
                 'information_age_ms', 'ticker_age_ms', 'rs_variation_ms', 'venue_information_age_at_arrival_ms', 'decision_to_arrival_ms',
                 'ratio_at_decision', 'edge_dec_bps', 'edge_arr_bps', 'displacement_bps', 'deterioration_bps', 'touch_gap_dec_bps',
                 'touch_gap_arr_bps', 'competitiveness_change_bps', 'cross_margin_arr_bps', 'resting_age_ms', 'resting_deterioration_bps',
                 'first_after_gap', 'first_fill_class', 'fill_age_ms', 'markout_5s_bps']
DECISION_COLUMNS = ['decision_ms', 'information_age_ms', 'ticker_age_ms', 'rs_variation_ms', 'mid', 'ratio', 'exposure', 'placed', 'cancelled']
BLOCK_COLUMNS = ['block', 'start_ms', 'drift_bps', 'realized_variation_bps', 'median_spread_bps', 'taker_sell_share', 'exposure_change', 'orders',
                 'reject_rate', 'cancels', 'mean_abs_displacement_bps', 'fills', 'B_bps', 'CD_quote', 'lifecycle_share', 'ask_base_gap_share']


def cell(value):
    if isinstance(value, Fraction):
        return f'{float(value):.8g}'
    if isinstance(value, float):
        return f'{value:.4f}'
    return '' if value is None else str(value)


def write_rows(path, columns, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(columns)
        for r in rows:
            w.writerow([cell(r.get(c)) for c in columns])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True)
    parser.add_argument('--dataset', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--runs', nargs='+', default=list(RUNS))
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
    if sha256(evidence / 'catalog' / 'CATALOG.json') != protocol['data']['catalog_json_sha256']:
        raise ValueError('catalog hash mismatch')
    for run in args.runs:
        for market in args.markets:
            started = time.time()
            run_dir = evidence / 'runs_seed0' / run / market
            for name, file in (('summary', 'SUMMARY.json'), ('orders', 'ORDERS.json'), ('trace', 'TRACE.jsonl.gz')):
                if sha256(run_dir / file) != exe_protocol['evidence']['runs'][run][market][name]:
                    raise ValueError(f'{run}/{market}/{file} hash mismatch')
            rec = reconstruct(run_dir, evidence / 'catalog', args.dataset, parent)
            result = analyse(rec)
            result['protocol_sha256'] = hashlib.sha256(raw).hexdigest()
            target = out / 'runs' / run / market
            target.mkdir(parents=True, exist_ok=True)
            save(target / 'RCA.json', result)
            write_rows(target / 'BLOCKS.csv', BLOCK_COLUMNS, rec['blocks'])
            if run == 'PRIMARY':
                write_rows(target / 'ORDERS_RECON.csv', ORDER_COLUMNS, rec['orders'])
                write_rows(target / 'DECISIONS.csv', DECISION_COLUMNS,
                           [dict(d, placed=d['commands'].get('PLACE', 0), cancelled=d['commands'].get('CANCEL', 0)) for d in rec['decisions']])
            print(json.dumps(dict(run=run, market=market, orders=len(rec['orders']), invariants=rec['invariants'],
                                  excluded=rec['excluded'], seconds=round(time.time() - started, 1)), sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
