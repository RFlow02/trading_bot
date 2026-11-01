"""Read-only audit of a continuous Paper run, independent of its accounting and of the verdict criteria
(docs/HL_CONTINUOUS_PAPER_V1.md, "End-of-run audit"). From each pair journal it rebuilds the book from the fills and
checks every fill against the orders and trades; with a public dataset it also compares the trades and mids with
the candles. It never changes a verdict: anomalies say that the verdict cannot be trusted until they are explained.
"""
from decimal import Decimal as D
import json
from pathlib import Path
import sqlite3

from research.research_files.grid_strategy_lab import load_bars

BAR_MS = 300_000
BOOK_TOLERANCE = D('1e-9')
PRICE_TOLERANCE = 1e-9
MAX_VOLUME_MISSING_PCT = 1.


def _same_side_batch(recent, side):
    """The latest trades that could fill `side` and carry the same exchange time: one sweep arrives as a batch."""
    hitting = [t for t in recent if (t['side'] == 'BUY') == (side == 'ASK')]
    return [t for t in hitting if t['ms'] == hitting[-1]['ms']]


def audit_records(records, maker_fee):
    """`records`: (event_type, payload) in journal order. Returns the audit of one pair and its tape per 5m bar,
    {bar: [volume, high, low, last mid]}. A resting order is taken to be the nth order of the wire actions."""
    wire, active, accepted_ms, cancelling, anomalies = [], {}, {}, set(), {}
    base = quote = fees = journal_fees = last_ms = previous_ms = None
    pending, seen_trades, recent, tape = [], set(), [], {}
    fills, largest_gap_ms = dict(ASK=0, BID=0), 0

    def flag(name):
        anomalies[name] = anomalies.get(name, 0) + 1

    for event, p in records:
        if event == 'cycle':
            if base is None:
                base, quote, fees = D(p['base']), D(p['quote']), D(p['fees'])
            elif D(p['base']) != base or D(p['quote']) != quote:
                flag('CYCLE_DIFFERS_FROM_REBUILT_BOOK')
                base, quote = D(p['base']), D(p['quote'])
            journal_fees = D(p['fees'])
        elif event == 'snapshot':
            last_ms = p['exchange_ms']
            if previous_ms is not None:
                largest_gap_ms = max(largest_gap_ms, last_ms - previous_ms)
                if last_ms < previous_ms:
                    flag('SNAPSHOT_TIME_WENT_BACK')
            previous_ms = last_ms
            bid, ask = D(p['bbo'][0]), D(p['bbo'][1])
            if bid >= ask:
                flag('CROSSED_BOOK')
            tape.setdefault(last_ms - last_ms % BAR_MS, [0., None, None, None])[3] = (bid + ask)/2
        elif event == 'wire_action_unsigned':
            wire.extend(dict(side='BID' if o['b'] else 'ASK', px=D(o['p']), left=D(o['s'])) for o in p['action']['orders'])
        elif event == 'ledger':
            row = p['ledger']
            event_id, attempt = row.get('event_id', ''), row.get('attempt_id', '')
            if '/cancel' in attempt:
                cancelling.add(attempt.split('/')[0])
            elif event_id.startswith('order:ORDER_ACCEPTED:'):
                client_id = event_id.split(':')[2]
                number = int(client_id.rsplit('-', 1)[1])
                if number > len(wire):
                    flag('ACCEPTED_ORDER_NOT_ON_THE_WIRE')
                else:
                    active[client_id], accepted_ms[client_id] = wire[number - 1], last_ms
            elif event_id.startswith('cancel:CANCEL_CONFIRMED:'):
                active.pop(event_id.split(':')[2].split('/')[0], None)
        elif event == 'trade':
            ms, px, sz = int(p['trade_id'].split(':')[0]), D(p['px']), D(p['sz'])
            if p['trade_id'] in seen_trades:
                flag('DUPLICATE_TRADE')
            seen_trades.add(p['trade_id'])
            recent = (recent + [dict(ms=ms, px=px, sz=sz, side=p['side'])])[-40:]
            bar = tape.setdefault(ms - ms % BAR_MS, [0., None, None, None])
            bar[0] += float(sz)
            bar[1] = float(px) if bar[1] is None else max(bar[1], float(px))
            bar[2] = float(px) if bar[2] is None else min(bar[2], float(px))
            for client_id, order in active.items():
                through = (px > order['px'] and p['side'] == 'BUY') if order['side'] == 'ASK' \
                    else (px < order['px'] and p['side'] == 'SELL')
                if through and ms >= (accepted_ms[client_id] or 0):
                    pending.append(client_id)
        elif event == 'fill':
            side, px, sz, fee, value = p['side'], D(p['px']), D(p['sz']), D(p['fee']), D(p['fee_quote_value'])
            fills[side] += 1
            matching = [c for c, o in active.items() if o['side'] == side and o['px'] == px]
            if not matching:
                flag('FILL_WITHOUT_ACTIVE_ORDER')
            else:
                order = active[matching[0]]
                order['left'] -= sz
                if order['left'] < 0:
                    flag('ORDER_OVERFILLED')
                batch = _same_side_batch(recent, side)
                if not batch:
                    flag('FILL_WITHOUT_TRADE')
                else:
                    if not any(t['px'] >= px if side == 'ASK' else t['px'] <= px for t in batch):
                        flag('TRADE_DOES_NOT_REACH_THE_ORDER')
                    if batch[-1]['ms'] < (accepted_ms[matching[0]] or 0):
                        flag('TRADE_OLDER_THAN_THE_ORDER')
                    if sz > sum(t['sz'] for t in batch):
                        flag('FILL_LARGER_THAN_THE_TRADES')
                pending = [c for c in pending if c != matching[0]]
                if order['left'] <= 0:
                    active.pop(matching[0])
            if abs(value/(px*sz) - D(maker_fee)) > D('1e-6'):
                flag('FEE_RATE_DIFFERS')
            if p['fee_token'] == 'USDC':
                base += sz if side == 'BID' else -sz
                quote += -(px*sz + fee) if side == 'BID' else px*sz - fee
            else:
                base += sz - fee
                quote -= px*sz
            accounting = p['accounting']
            if abs(D(accounting['base']) - base) > BOOK_TOLERANCE or abs(D(accounting['quote']) - quote) > BOOK_TOLERANCE:
                flag('FILL_ACCOUNTING_DIFFERS')
                base, quote = D(accounting['base']), D(accounting['quote'])
            fees += value
    if fees is not None and abs(fees - journal_fees) > BOOK_TOLERANCE:
        flag('FEES_DIFFER')
    in_flight = sorted({c for c in pending if c in cancelling})
    missed = sorted({c for c in pending if c not in cancelling})
    if missed:
        anomalies['TRADE_THROUGH_NEVER_FILLED'] = len(missed)
    return dict(anomalies=anomalies, fills=fills, orders=len(wire), trades=len(seen_trades), missed_orders=missed,
                trade_through_while_cancelling=len(in_flight), largest_snapshot_gap_s=largest_gap_ms/1000), tape


def audit_candles(tape, bars):
    """The journal tape against the public 5m candles of the same coin, on the whole bars inside the tape."""
    first = min(tape) + BAR_MS
    last = max(tape)
    bars = [b for b in bars if first <= b.t < last]
    missing = total = 0.
    extremes, differences = 0, []
    for b in bars:
        volume, high, low, mid = tape.get(b.t, [0., None, None, None])
        total += b.v
        missing += max(0., b.v - volume)
        if b.v > 0 and (high is None or abs(high - b.h) > PRICE_TOLERANCE or abs(low - b.l) > PRICE_TOLERANCE):
            extremes += 1
        if mid is not None:
            differences.append(abs(float(mid)/b.c - 1)*10000)
    differences.sort()
    return dict(bars=len(bars), volume_missing_pct=100*missing/total if total else None,
                bars_with_unseen_extreme=extremes,
                median_mid_vs_close_bp=differences[len(differences)//2] if differences else None)


def audit_run(run_dir, maker_fee, archive=None):
    """Every pair journal of `run_dir`, read-only; `clean` is False on any anomaly or when no journal is found."""
    run_dir = Path(run_dir)
    journals = sorted((run_dir/'runtime').glob('pair-*.sqlite3')) or sorted(run_dir.glob('pair-*.sqlite3'))  # replay: no runtime/
    if not journals:
        return dict(clean=False, reason='NO_PAIR_JOURNALS', pairs={})
    coins = {}
    if archive is not None:
        coins = {row['pair_index']: row['coin'] for row in json.loads((Path(archive)/'universe.json').read_bytes())}
    pairs = {}
    for journal in journals:
        con = sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)
        try:
            rows = con.execute('select event_type,payload_json from journal_records order by sequence')
            pair, tape = audit_records(((event, json.loads(raw)) for event, raw in rows), maker_fee)
        finally:
            con.close()
        index = int(journal.stem.split('-')[1])
        if archive is None:
            pair['candles'] = 'NOT_CHECKED'
        elif index not in coins or not tape:
            pair['candles'] = 'COIN_NOT_IN_DATASET'
        else:
            pair['candles'] = candles = audit_candles(tape, load_bars(Path(archive), index, '5m'))
            if candles['bars'] == 0:
                pair['anomalies']['NO_CANDLES_OVERLAP'] = 1
            if candles['bars_with_unseen_extreme']:
                pair['anomalies']['CANDLE_EXTREME_NOT_SEEN'] = candles['bars_with_unseen_extreme']
            if (candles['volume_missing_pct'] or 0.) > MAX_VOLUME_MISSING_PCT:
                pair['anomalies']['TRADES_MISSING'] = candles['volume_missing_pct']
        pairs[journal.stem] = pair
    return dict(clean=not any(pair['anomalies'] for pair in pairs.values()), pairs=pairs)
