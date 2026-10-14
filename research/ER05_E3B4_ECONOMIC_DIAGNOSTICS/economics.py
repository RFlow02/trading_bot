"""ER05-E3B-4 research-only economic measurements of one completed run.

Inputs are owner outputs (trace, Paper orders/responses, summary) and the venue
catalog as an ex-post reference. Nothing here feeds a decision or changes a run.
Money identities use Fraction; floats appear only in descriptive statistics.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import json
import random
import sqlite3
from pathlib import Path

from .runner import read_trace

NS = 1_000_000
RISK_ACTIONS = {0: 'ALLOW', 1: 'DEGRADE', 2: 'VETO_NEW_ORDERS', 3: 'HARD_STOP'}
HORIZONS_S = (1, 5, 30)


def F(value):
    return Fraction(Decimal(str(value)))


def as_str(value, digits=10):
    return None if value is None else str(round(float(value), digits))


# ---------------------------------------------------------------------------
# Pure helpers (unit tested)
# ---------------------------------------------------------------------------

def sign(side):
    if side not in ('BID', 'ASK'):
        raise ValueError('side must be BID or ASK')
    return 1 if side == 'BID' else -1


def mid_before(times, mids, t_ms):
    """Mid of the last top strictly before t (a same-ms top is processed after the trade)."""
    i = bisect_left(times, t_ms) - 1
    return None if i < 0 else mids[i]


def mid_at_or_before(times, mids, t_ms, end_ms):
    """Mid known at t (top time <= t); None beyond the observed coverage, never extrapolated."""
    if t_ms > end_ms:
        return None
    i = bisect_right(times, t_ms) - 1
    return None if i < 0 else mids[i]


def markouts(fill, times, mids, end_ms, horizons=HORIZONS_S):
    """Per-unit signed quantities in quote; identity: execution = spread + movement."""
    s, price, t = sign(fill['side']), fill['price'], fill['time_ms']
    mid0 = mid_before(times, mids, t)
    out = dict(mid_at_fill=mid0, spread_capture=None if mid0 is None else s * (mid0 - price), horizons={})
    for h in horizons:
        future = mid_at_or_before(times, mids, t + h * 1000, end_ms)
        if future is None or mid0 is None:
            out['horizons'][h] = None
            continue
        execution = s * (future - price)
        out['horizons'][h] = dict(execution=execution, movement=s * (future - mid0),
                                  net=execution - fill['fee'] / fill['quantity'])
    return out


def ledger(initial_base, initial_quote, fills):
    """Exact cash/base/fees from fills (side, quantity, price, fee)."""
    base, quote, fees = Fraction(initial_base), Fraction(initial_quote), Fraction(0)
    for f in fills:
        notional = f['quantity'] * f['price']
        fees += f['fee']
        if f['side'] == 'BID':
            base += f['quantity']; quote -= notional + f['fee']
        else:
            base -= f['quantity']; quote += notional - f['fee']
        if base < 0 or quote < 0:
            raise ValueError('negative balance in fill ledger')
    return dict(base=base, quote=quote, fees=fees)


def pnl_decomposition(initial_base, initial_quote, initial_mark, fills, final_mark):
    """Exact: equity change = spread capture + inventory movement - fees.

    spread capture uses mid at each fill; movement revalues each fill from its
    mid to the final mark; initial inventory is revalued from the initial mark.
    """
    spread = sum((sign(f['side']) * f['quantity'] * (f['mid_at_fill'] - f['price']) for f in fills), Fraction(0))
    movement = sum((sign(f['side']) * f['quantity'] * (final_mark - f['mid_at_fill']) for f in fills), Fraction(0))
    movement += Fraction(initial_base) * (final_mark - initial_mark)
    fees = sum((f['fee'] for f in fills), Fraction(0))
    end = ledger(initial_base, initial_quote, fills)
    change = end['quote'] + end['base'] * final_mark - (Fraction(initial_quote) + Fraction(initial_base) * initial_mark)
    return dict(equity_change=change, spread_capture=spread, inventory_movement=movement, fees=fees,
                residual=change - (spread + movement - fees), gross_before_fees=change + fees)


def recycle_cycles(sides):
    """ER05-C automaton: BUY fill -> SELL fill -> later BUY fill counts one cycle."""
    state, cycles = 'START', 0
    for side in sides:
        if state == 'START' and side == 'BID':
            state = 'BOUGHT'
        elif state == 'BOUGHT' and side == 'ASK':
            state = 'SOLD'
        elif state == 'SOLD' and side == 'BID':
            cycles += 1
            state = 'BOUGHT'
    return cycles


def fifo_round_trips(fills):
    """Analytical FIFO lot matching (Accounting keeps average cost). Fees allocated pro rata."""
    lots, trips = [], []
    for f in fills:
        if f['side'] == 'BID':
            lots.append(dict(quantity=f['quantity'], price=f['price'], time_ms=f['time_ms'],
                             fee_per_unit=f['fee'] / f['quantity']))
            continue
        remaining, sell_fee_unit = f['quantity'], f['fee'] / f['quantity']
        while remaining > 0:
            if not lots:
                raise ValueError('sell without inventory lot')
            lot = lots[0]
            q = min(remaining, lot['quantity'])
            trips.append(dict(quantity=q, buy_price=lot['price'], sell_price=f['price'],
                              holding_ms=f['time_ms'] - lot['time_ms'],
                              pnl=q * (f['price'] - lot['price']) - q * (lot['fee_per_unit'] + sell_fee_unit)))
            lot['quantity'] -= q
            remaining -= q
            if lot['quantity'] == 0:
                lots.pop(0)
    return trips, lots


def distribution(values, weights=None):
    if not values:
        return None
    pairs = sorted(zip(values, weights or [1] * len(values)))
    total = sum(w for _, w in pairs)
    def quantile(p):
        acc = 0
        for v, w in pairs:
            acc += w
            if acc >= p * total:
                return float(v)
        return float(pairs[-1][0])
    mean = sum(v * w for v, w in pairs) / total
    return dict(n=len(values), mean=float(mean), p05=quantile(.05), p25=quantile(.25), median=quantile(.5),
                p75=quantile(.75), p95=quantile(.95), unfavourable_share=float(sum(w for v, w in pairs if v < 0) / total))


def block_bootstrap_mean(items, block_ms, resamples, seed):
    """items: (time_ms, value, weight). Weighted mean over resampled fixed time blocks."""
    if not items:
        return None
    blocks = defaultdict(list)
    for t, v, w in items:
        blocks[t // block_ms].append((v, w))
    keys = sorted(blocks)
    rng = random.Random(seed)
    means = []
    for _ in range(resamples):
        num = den = 0.0
        for _ in keys:
            for v, w in blocks[keys[rng.randrange(len(keys))]]:
                num += v * w; den += w
        means.append(float(num / den))
    means.sort()
    return dict(blocks=len(keys), resamples=resamples, p025=means[int(.025 * resamples)], p975=means[int(.975 * resamples) - 1])


def max_drawdown(values):
    peak, worst = None, Fraction(0)
    for v in values:
        peak = v if peak is None or v > peak else peak
        worst = max(worst, peak - v)
    return worst


def liquidation(bids, base, taker_rate):
    """Sell base into visible bids (price desc). None when visible depth is insufficient."""
    remaining, proceeds = base, Fraction(0)
    for price, quantity in sorted(bids, reverse=True):
        if remaining <= 0:
            break
        q = min(remaining, quantity)
        proceeds += q * price
        remaining -= q
    if remaining > 0:
        return None
    return proceeds * (1 - taker_rate)


def coverage(intervals, side, start_ms, end_ms):
    """Share of [start, end] with at least one active order on the side (interval union)."""
    spans = sorted((max(s, start_ms), min(e, end_ms)) for s, e, sd, _ in intervals if sd == side and e > start_ms and s < end_ms)
    covered, current_start, current_end = 0, None, None
    for s, e in spans:
        if current_end is None or s > current_end:
            if current_end is not None:
                covered += current_end - current_start
            current_start, current_end = s, e
        else:
            current_end = max(current_end, e)
    if current_end is not None:
        covered += current_end - current_start
    return Fraction(covered, end_ms - start_ms) if end_ms > start_ms else None


def active_side_classification(trades, intervals):
    """For each trade, the best active order on the side it hits, and the reach class.

    intervals: (start_ms exclusive, end_ms inclusive, side, price). A trade at the
    arrival ms precedes the arrival; at the cancel-effective ms it precedes the cancel.
    """
    events = sorted([(s, 1, i) for i, (s, e, _, _) in enumerate(intervals)]
                    + [(e, 2, i) for i, (s, e, _, _) in enumerate(intervals)])
    active, j, out = set(), 0, []
    for t, taker, price in sorted(trades):
        # Starts strictly before t become active; ends strictly before t are removed.
        while j < len(events) and events[j][0] < t:
            ts, kind, i = events[j]
            if kind == 1:
                active.add(i)
            else:
                active.discard(i)
            j += 1
        hit = 'BID' if taker == 'SELL' else 'ASK'
        candidates = [intervals[i][3] for i in active if intervals[i][2] == hit and intervals[i][0] < t <= intervals[i][1]]
        if not candidates:
            out.append(dict(time_ms=t, side=hit, status='NO_ACTIVE_ORDER', distance_bps=None))
            continue
        best = max(candidates) if hit == 'BID' else min(candidates)
        gap = (best - price) if hit == 'BID' else (price - best)
        status = 'THROUGH' if gap > 0 else 'AT_PRICE' if gap == 0 else 'NOT_REACHED'
        out.append(dict(time_ms=t, side=hit, status=status, distance_bps=float(gap / price * 10000)))
    return out


# ---------------------------------------------------------------------------
# Venue reference (ex post, owner catalog)
# ---------------------------------------------------------------------------

def venue_reference(catalog_dir, symbol, end_exchange_ms):
    db = sqlite3.connect(Path(catalog_dir, 'venue.sqlite').resolve().as_uri() + '?mode=ro', uri=True)
    times, mids, trades, book = [], [], [], {'BID': {}, 'ASK': {}}
    try:
        for (payload,) in db.execute('SELECT payload FROM events WHERE symbol=? AND t<=? ORDER BY t,priority,seq,item',
                                      (symbol, end_exchange_ms)):
            row = json.loads(payload)
            event = row['event']
            if row['provenance'] == 'OWNED_TOP_PUBLICATION_PROXY':
                times.append(event['exchange_timestamp_ms'])
                mids.append((F(event['best_bid']) + F(event['best_ask'])) / 2)
            elif 'taker_side' in event:
                trades.append((event['exchange_timestamp_ms'], event['taker_side'], F(event['price']),
                               F(event['quantity']), event['trade_id']))
            elif 'displayed_quantity' in event:
                side = book[event['side']]
                price = F(event['price'])
                if event['displayed_quantity'] == 0:
                    side.pop(price, None)
                else:
                    side[price] = F(event['displayed_quantity'])
    finally:
        db.close()
    return dict(times=times, mids=mids, trades=trades, final_bids=list(book['BID'].items()),
                final_asks=list(book['ASK'].items()), end_ms=end_exchange_ms)


# ---------------------------------------------------------------------------
# One run
# ---------------------------------------------------------------------------

def no_ask_reason(base, mid, risk, quoted, min_notional):
    """Why a decision has no ASK quote: ownership first, then venue minimum, Risk, quote engine."""
    if base == 0:
        return 'NO_BASE_INVENTORY'
    if base * mid < min_notional:
        return 'BASE_BELOW_MIN_ORDER_NOTIONAL'
    if 'ASK' in risk['blocked_sides'] or RISK_ACTIONS[risk['action']] in ('VETO_NEW_ORDERS', 'HARD_STOP'):
        return 'RISK_' + (risk['primary_reason'] or RISK_ACTIONS[risk['action']])
    if not quoted.get('should_quote', False):
        return 'QUOTE_ENGINE_' + str(quoted.get('reason'))
    if base * mid < 3 * min_notional:
        # Inferred: three ask levels would each fall below the venue minimum notional.
        return 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED'
    return 'QUOTE_ENGINE_NO_ASK_' + str(quoted.get('reason'))


def analyse_run(run_dir, catalog_dir, protocol, dataset):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    metadata = json.loads((Path(dataset) / 'market_metadata.json').read_text(encoding='utf-8'))
    rows = metadata if isinstance(metadata, list) else metadata.get('markets', metadata)
    rows = rows.values() if isinstance(rows, dict) else rows
    min_notional = next(F(r['limits']['cost']['min']) for r in rows if isinstance(r, dict) and r.get('symbol') == summary['symbol'])
    orders_doc = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    symbol, fees = summary['symbol'], summary['fee_schedule']
    maker_rate, taker_rate = F(fees['maker_rate']), F(fees['taker_rate'])
    initial_base = F(summary['initial_accounting']['base_quantity'])
    initial_quote = F(summary['initial_accounting']['quote_quantity'])
    timing = protocol['timing_scenarios'][summary['run']['timing']]
    session = protocol['session']
    anchor_local, anchor_exchange = session['anchor_local_ns'], session['first_publication_exchange_ns'] + timing['anchor_offset_ns']
    to_exchange_ms = lambda local_ns: (anchor_exchange + local_ns - anchor_local) // NS
    venue = venue_reference(catalog_dir, symbol, summary['end_exchange_ms'])
    orders = {o['client_order_id']: o for o in orders_doc['orders']}
    arrivals = {a['client_order_id']: a for a in orders_doc['maker_arrivals']}

    decisions, fills, placed = [], [], {}
    plan_reasons, commands, risk_actions, risk_reasons = Counter(), Counter(), Counter(), Counter()
    projected = Counter()
    no_ask = Counter()
    quote_distance = {'BID': [], 'ASK': []}
    for record in read_trace(run_dir / 'TRACE.jsonl.gz'):
        if record['kind'] == 'DECISION':
            d, m, acc = record['decision'], record['view']['market'], record['accounting']
            mid = (F(m['best_bid']) + F(m['best_ask'])) / 2
            base = F(acc['base_quantity'])
            budget = d['capital_snapshot']['pre_trade_capital_budget']
            risk = d['risk_result']['risk_decision']
            action = RISK_ACTIONS[risk['action']]
            risk_actions[action] += 1
            for reason in risk['reason_codes']:
                risk_reasons[reason] += 1
            for p in d['oms_result']['planned_actions']:
                plan_reasons[(p['action']['action_type'], p['plan']['reason'])] += 1
            for c in d['oms_result']['prepared_commands']:
                commands[c['command']['command_type'] + '_' + c['order']['side']] += 1
                if c['command']['command_type'] == 'PLACE':
                    placed[c['order']['client_order_id']] = dict(cutoff_local_ns=record['cutoff_local_ns'],
                        scheduled_arrival_ns=record['scheduled_arrival_ns'], mid=mid)
            report = d['oms_result'].get('projected_inventory')
            projected[report['status'] if report else 'NO_INTERVENTION'] += 1
            quoted = d['quote_decision'] or {}
            asks, bids = quoted.get('asks') or [], quoted.get('bids') or []
            if not asks:
                no_ask[no_ask_reason(base, mid, risk, quoted, min_notional)] += 1
            for side, levels in (('BID', bids), ('ASK', asks)):
                if levels:
                    best = F(levels[0]['price'])
                    touch = F(m['best_bid']) if side == 'BID' else F(m['best_ask'])
                    quote_distance[side].append(float((touch - best if side == 'BID' else best - touch) / mid * 10000))
            decisions.append(dict(cutoff_local_ns=record['cutoff_local_ns'], mid=mid, base=base, quote=quote_total(acc),
                                  available_quote=F(budget['quote_quantity']), available_base=F(budget['base_quantity']),
                                  equity=quote_total(acc) + base * mid, risk=action, realized=F(acc['realized_pnl'])))
        elif record['kind'] == 'FEEDBACK' and record['applied_fill_id'] is not None:
            r = record['response']
            order = orders[r['client_order_id']]
            q, p = F(r['fill_quantity']), F(r['fill_price'])
            trade = record['cause']['event']
            fills.append(dict(fill_id=record['applied_fill_id'], trade_id=trade['trade_id'], side=order['side'],
                quantity=q, price=p, fee=q * p * maker_rate, time_ms=record['generated_exchange_ns'] // NS,
                trade_price=F(trade['price']), client_order_id=r['client_order_id'],
                available_local_ns=record['available_local_ns'],
                base_before=F(record['accounting_before']['base_quantity']),
                base_after=F(record['accounting_after']['base_quantity'])))

    # ---- fills enriched -----------------------------------------------------
    levels = order_levels(orders, placed)
    for f in fills:
        info = placed[f['client_order_id']]
        order = orders[f['client_order_id']]
        f['decision_local_ns'] = info['cutoff_local_ns']
        f['decision_exchange_ms'] = to_exchange_ms(info['cutoff_local_ns'])
        f['arrival_ms'] = order['arrival_at_ms']
        f['lifetime_ms'] = f['time_ms'] - order['arrival_at_ms']
        f['matching'] = 'AT_PRICE' if f['trade_price'] == f['price'] else 'THROUGH'
        f['maker_assessment'] = arrivals.get(f['client_order_id'], {}).get('status')
        f['level'] = levels.get(f['client_order_id'])
        mk = markouts(f, venue['times'], venue['mids'], venue['end_ms'])
        f['mid_at_fill'], f['spread_capture_per_unit'], f['markouts'] = mk['mid_at_fill'], mk['spread_capture'], mk['horizons']
    missing_mid = [f for f in fills if f['mid_at_fill'] is None]

    # ---- equity, P&L and reconciliation -------------------------------------
    acc = summary['accounting']
    final_base, final_quote = F(acc['base_quantity']), F(acc['quote_quantity'])
    final_mark = decisions[-1]['mid'] if decisions else None
    initial_mark = decisions[0]['mid'] if decisions else None
    venue_final_mid = mid_at_or_before(venue['times'], venue['mids'], venue['end_ms'], venue['end_ms'])
    realized = F(acc['realized_pnl'])
    average = None if acc['average_cost'] is None else F(acc['average_cost'])
    unrealized = Fraction(0) if final_base == 0 else final_base * (final_mark - average)
    equity_final = final_quote + final_base * final_mark if final_mark is not None else initial_quote
    led = ledger(initial_base, initial_quote, fills)
    decomposition = None
    if fills and not missing_mid and final_mark is not None:
        decomposition = pnl_decomposition(initial_base, initial_quote, initial_mark, fills, final_mark)
    liq = liquidation(venue['final_bids'], final_base, taker_rate) if final_base > 0 else Fraction(0)
    equity_series = [d['equity'] for d in decisions]
    turnover = sum((f['quantity'] * f['price'] for f in fills), Fraction(0))
    economics = dict(
        initial_equity=as_str(initial_quote + initial_base * (initial_mark or 0)),
        final_equity_at_mid=as_str(equity_final), final_mark_agent_mid=as_str(final_mark),
        final_mark_venue_mid=as_str(venue_final_mid),
        total_pnl=as_str(equity_final - initial_quote), return_pct=as_str((equity_final - initial_quote) / initial_quote * 100),
        realized_pnl=as_str(realized), unrealized_pnl=as_str(unrealized),
        fees_paid=as_str(led['fees']), gross_before_fees=as_str(equity_final - initial_quote + led['fees']),
        max_drawdown=as_str(max_drawdown(equity_series)) if equity_series else None,
        residual_base=str(final_base), residual_quote=as_str(final_quote),
        residual_exposure_at_mid=as_str(final_base * final_mark) if final_mark is not None else None,
        liquidation_value=None if liq is None else as_str(final_quote + liq),
        liquidation_pnl=None if liq is None else as_str(final_quote + liq - initial_quote),
        liquidation_status='NOT_EVALUABLE: visible bids insufficient' if liq is None else
                           'conditional: immediate sale into reconstructed visible bids at drain end, taker ' + str(taker_rate),
        turnover_quote=as_str(turnover), turnover_over_capital=as_str(turnover / initial_quote),
        notional_by_side={s: as_str(sum((f['quantity'] * f['price'] for f in fills if f['side'] == s), Fraction(0))) for s in ('BID', 'ASK')},
    )
    reconciliation = dict(
        ledger_equals_accounting=(led['base'] == final_base and led['quote'] == final_quote and led['fees'] == F(acc['fees_paid_quote'])),
        equity_change_minus_realized_unrealized=as_str(equity_final - initial_quote - realized - unrealized, 14),
        explanation='Accounting average cost and realized P&L use the documented Decimal division boundary; cash/base/fees are exact',
        decomposition=None if decomposition is None else {k: as_str(v) for k, v in decomposition.items()},
        decomposition_exact=None if decomposition is None else decomposition['residual'] == 0,
        fills_without_reference_mid=len(missing_mid))

    # ---- execution ----------------------------------------------------------
    filled_orders = defaultdict(Fraction)
    for f in fills:
        filled_orders[f['client_order_id']] += f['quantity']
    partial_orders = sum(1 for c, q in filled_orders.items() if q < F(orders[c]['quantity']))
    session_end_ms = summary['end_exchange_ms']
    last_fill = {}
    for f in fills:
        last_fill[f['client_order_id']] = max(last_fill.get(f['client_order_id'], 0), f['time_ms'])
    intervals = []
    exposure = {'BID': Fraction(0), 'ASK': Fraction(0)}
    for o in orders.values():
        if o['status'] == 'REJECTED' or o['arrival_at_ms'] is None:
            continue
        end = o['cancel_effective_at_ms'] if o['cancel_effective_at_ms'] is not None else (
            last_fill[o['client_order_id']] if o['status'] == 'FILLED' else session_end_ms)
        intervals.append((o['arrival_at_ms'], end, o['side'], F(o['price'])))
        exposure[o['side']] += Fraction(end - o['arrival_at_ms']) * F(o['price']) * F(o['quantity'])
    first_ms = to_exchange_ms(summary['first_decision_local_ns'])
    duration_ms = session_end_ms - first_ms
    session_trades = [t for t in venue['trades'] if first_ms <= t[0] <= session_end_ms]
    reach = active_side_classification([(t[0], t[1], t[2]) for t in session_trades], intervals)
    reach_counts = Counter((r['side'], r['status']) for r in reach)
    not_reached = [r['distance_bps'] for r in reach if r['status'] == 'NOT_REACHED']
    execution = dict(
        fills=len(fills), fills_by_side=dict(Counter(f['side'] for f in fills)),
        distinct_native_trades=len({f['trade_id'] for f in fills}),
        fills_by_matching=dict(Counter(f['matching'] for f in fills)),
        fills_by_level=dict(Counter(str(f['level']) for f in fills)),
        maker_assessment_of_filled_orders=dict(Counter(str(f['maker_assessment']) for f in fills)),
        orders_placed=len(placed), orders_with_fills=len(filled_orders), orders_partially_filled=partial_orders,
        partial_fill_frequency=as_str(Fraction(partial_orders, len(filled_orders))) if filled_orders else None,
        maker_arrivals=summary['maker_arrival_counts'], unknown_queue_opportunities=summary['unknown_queue_opportunities'],
        commands=dict(commands), planned_actions={f'{a}:{r}': n for (a, r), n in sorted(plan_reasons.items())},
        mean_resting_notional={s: as_str(v / duration_ms) for s, v in exposure.items()} if duration_ms > 0 else None,
        fill_latency_from_arrival_ms=distribution([f['lifetime_ms'] for f in fills]),
        fill_latency_from_decision_ms=distribution([f['time_ms'] - f['decision_exchange_ms'] for f in fills]),
        session_native_trades=len(session_trades), session_trade_reach=dict(sorted((f'{a}:{b}', n) for (a, b), n in reach_counts.items())),
        not_reached_distance_bps=distribution(not_reached),
        quote_distance_behind_touch_bps={s: distribution(v) for s, v in quote_distance.items()},
        active_order_time_share={s: as_str(coverage(intervals, s, first_ms, session_end_ms), 4) for s in ('BID', 'ASK')},
        fill_time_span_s=None if not fills else [round((min(f['time_ms'] for f in fills) - first_ms) / 1000),
                                                 round((max(f['time_ms'] for f in fills) - first_ms) / 1000)],
        fill_300s_blocks=len({(f['time_ms'] - first_ms) // 300000 for f in fills}),
    )
    economics['market_drift_bps'] = (None if initial_mark is None or final_mark is None
                                     else as_str((final_mark - initial_mark) / initial_mark * 10000, 2))
    economics['session_mid_first_last'] = [as_str(initial_mark), as_str(final_mark)]

    # ---- markouts -----------------------------------------------------------
    adverse = {}
    for h in HORIZONS_S:
        rows = [f for f in fills if f['markouts'].get(h)]
        unavailable = len(fills) - len(rows)
        weights = [float(f['quantity'] * f['price']) for f in rows]
        bps = lambda key: [float(f['markouts'][h][key] / f['price'] * 10000) for f in rows]
        clusters = defaultdict(lambda: [Fraction(0), Fraction(0)])
        for f in rows:
            c = clusters[f['trade_id']]
            c[0] += f['markouts'][h]['execution'] * f['quantity']; c[1] += f['quantity'] * f['price']
        adverse[str(h)] = dict(
            available=len(rows), unavailable=unavailable,
            execution_bps=distribution(bps('execution'), weights), movement_bps=distribution(bps('movement'), weights),
            net_bps=distribution(bps('net'), weights),
            execution_quote_total=as_str(sum((f['markouts'][h]['execution'] * f['quantity'] for f in rows), Fraction(0))),
            native_trade_clusters=len(clusters),
            cluster_execution_bps=distribution([float(c[0] / c[1] * 10000) for c in clusters.values()]),
            block_bootstrap_execution_bps=block_bootstrap_mean(
                [(f['time_ms'], float(f['markouts'][h]['execution'] / f['price'] * 10000), float(f['quantity'] * f['price'])) for f in rows],
                300000, 2000, 20261015))
    spread_rows = [f for f in fills if f['spread_capture_per_unit'] is not None]
    adverse['spread_capture_bps'] = distribution([float(f['spread_capture_per_unit'] / f['price'] * 10000) for f in spread_rows],
                                                 [float(f['quantity'] * f['price']) for f in spread_rows])

    # ---- inventory and capital ----------------------------------------------
    trips, open_lots = fifo_round_trips(fills) if fills else ([], [])
    exposures = [d['base'] * d['mid'] for d in decisions]
    reserved = [d['quote'] - d['available_quote'] for d in decisions]
    inventory = dict(
        decisions=len(decisions), decisions_holding_base=sum(1 for d in decisions if d['base'] > 0),
        max_base=as_str(max((d['base'] for d in decisions), default=0)), max_exposure_at_mid=as_str(max(exposures, default=0)),
        max_inventory_ratio=as_str(max((e / d['equity'] for e, d in zip(exposures, decisions) if d['equity'] > 0), default=0)),
        mean_inventory_ratio=as_str(sum((e / d['equity'] for e, d in zip(exposures, decisions)), Fraction(0)) / len(decisions)) if decisions else None,
        mean_reserved_quote=as_str(sum(reserved, Fraction(0)) / len(reserved)) if reserved else None,
        max_reserved_quote=as_str(max(reserved, default=0)),
        mean_reserved_share_of_quote=as_str(sum((r / d['quote'] for r, d in zip(reserved, decisions) if d['quote'] > 0), Fraction(0)) / len(decisions)) if decisions else None,
        min_available_quote=as_str(min((d['available_quote'] for d in decisions), default=0)),
        recycle_cycles=recycle_cycles([f['side'] for f in fills]),
        fifo_round_trips=len(trips), fifo_round_trip_quantity=as_str(sum((t['quantity'] for t in trips), Fraction(0))),
        fifo_round_trip_pnl=as_str(sum((t['pnl'] for t in trips), Fraction(0))),
        fifo_holding_ms=distribution([t['holding_ms'] for t in trips]),
        unfinished_lots=len(open_lots), unfinished_quantity=as_str(sum((l['quantity'] for l in open_lots), Fraction(0))),
        decisions_without_ask_quotes=dict(no_ask), projected_inventory=dict(projected),
        risk_actions=dict(risk_actions), risk_reasons=dict(risk_reasons),
        agent_censored_cutoffs=summary['agent_censored_cutoffs'])
    fill_rows = [dict(fill_id=f['fill_id'], trade_id=f['trade_id'], side=f['side'], level=f['level'],
        price=str(f['price']), quantity=str(f['quantity']), fee=as_str(f['fee'], 12), exchange_ms=f['time_ms'],
        decision_local_ns=f['decision_local_ns'], decision_exchange_ms=f['decision_exchange_ms'], arrival_ms=f['arrival_ms'],
        lifetime_ms=f['lifetime_ms'], maker_assessment=f['maker_assessment'], matching=f['matching'],
        feedback_available_local_ns=f['available_local_ns'], base_before=str(f['base_before']), base_after=str(f['base_after']),
        mid_at_fill=as_str(f['mid_at_fill']),
        markout_execution_bps={str(h): None if f['markouts'][h] is None else as_str(f['markouts'][h]['execution'] / f['price'] * 10000, 6) for h in HORIZONS_S})
        for f in fills]
    return dict(symbol=symbol, scenario=summary['scenario'], run=summary['run'], status=summary['status'],
                economics=economics, reconciliation=reconciliation, execution=execution,
                adverse_selection=adverse, inventory=inventory), fill_rows, \
           dict(equity=[[d['cutoff_local_ns'], as_str(d['equity'], 6), as_str(d['base'], 8), as_str(d['quote'], 6),
                         as_str(d['available_quote'], 6)] for d in decisions[::10]])


def quote_total(acc):
    return F(acc['quote_quantity'])


def order_levels(orders, placed):
    """Rank of each placed order's price among same-side PLACEs of its decision (1 = nearest touch)."""
    groups = defaultdict(list)
    for client, info in placed.items():
        o = orders[client]
        groups[(info['cutoff_local_ns'], o['side'])].append((F(o['price']), client))
    result = {}
    for (_, side), members in groups.items():
        prices = sorted({p for p, _ in members}, reverse=side == 'BID')
        for price, client in members:
            result[client] = prices.index(price) + 1
    return result
