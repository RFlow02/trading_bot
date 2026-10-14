"""Independent audit of one E3B-4 run against the original native bytes.

Independence: native frames are parsed here directly with the pinned protobuf
descriptor (not the E3B source/decoder/catalog); the ledger is rebuilt from the
raw Paper responses (not from OMS-applied fills); feedback barriers are recomputed
from the protocol arithmetic. Nothing here feeds a decision.
"""
import base64
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path

from market_data.market_files.mexc_d1_decoder import MexcD1Decoder

from .runner import read_trace

NS = 1_000_000


def native_symbol(symbol):
    return symbol.replace('/', '')


def raw_market(dataset, symbol, processing_ns):
    """Trades by ID plus (receive+processing, sendTime, version, top) of depth/ticker frames."""
    message_class = MexcD1Decoder()._message_class
    target = native_symbol(symbol)
    trades, tickers, depth_versions = {}, [], []
    with open(Path(dataset) / 'frames.ndjson', 'rb') as f:
        for line in f:
            frame = json.loads(line)
            message = message_class()
            message.ParseFromString(base64.b64decode(frame['frame_base64']))
            if message.symbol != target:
                continue
            available = frame['receipt']['clock']['monotonic_after_ns'] + processing_ns
            body = message.WhichOneof('body')
            if body == 'publicAggreDeals':
                for deal in message.publicAggreDeals.deals:
                    if deal.tradeId in trades:
                        raise AssertionError('duplicate native trade id ' + deal.tradeId)
                    trades[deal.tradeId] = dict(price=Decimal(deal.price), quantity=Decimal(deal.quantity),
                        taker='BUY' if deal.tradeType == 1 else 'SELL', time_ms=deal.time,
                        publication_ms=message.sendTime, available_local_ns=available)
            elif body == 'publicAggreBookTicker':
                t = message.publicAggreBookTicker
                tickers.append((available, int(t.version), Decimal(t.bidPrice), Decimal(t.askPrice)))
            else:
                depth_versions.append((available, int(message.publicAggreDepths.toVersion)))
    return trades, tickers, depth_versions


def check(condition, failures, name, detail):
    if not condition:
        failures[name] += 1
        if failures[name] <= 5:
            failures.setdefault('_examples', []).append(dict(check=name, detail=detail))


def audit_run(run_dir, dataset, protocol):
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / 'SUMMARY.json').read_text(encoding='utf-8'))
    orders_doc = json.loads((run_dir / 'ORDERS.json').read_text(encoding='utf-8'))
    timing = protocol['timing_scenarios'][summary['run']['timing']]
    session = protocol['session']
    anchor_local, anchor_exchange = session['anchor_local_ns'], session['first_publication_exchange_ns'] + timing['anchor_offset_ns']
    processing = timing['processing_ns']
    trades, tickers, depth_versions = raw_market(dataset, summary['symbol'], processing)
    maker_rate = Fraction(Decimal(summary['fee_schedule']['maker_rate']))
    orders = {o['client_order_id']: o for o in orders_doc['orders']}
    arrivals = {a['client_order_id']: a for a in orders_doc['maker_arrivals']}
    failures = Counter()
    placed_by, decisions = {}, 0
    fills, per_trade = [], defaultdict(Decimal)
    ledger = dict(base=Fraction(Decimal(summary['initial_accounting']['base_quantity'])),
                  quote=Fraction(Decimal(summary['initial_accounting']['quote_quantity'])), fees=Fraction(0))
    pending = []          # fills applied (by available time) for the per-decision ledger
    applied_ledger = dict(ledger)
    ticker_i = depth_i = 0
    last_ticker = last_depth = None
    ticker_matches = ticker_comparisons = 0
    last_cutoff = -1
    for record in read_trace(run_dir / 'TRACE.jsonl.gz'):
        kind = record['kind']
        if kind == 'DECISION':
            decisions += 1
            cutoff = record['cutoff_local_ns']
            check(cutoff > last_cutoff, failures, 'decision_cutoff_monotone', cutoff)
            last_cutoff = cutoff
            market = record['view']['market']
            for name in ('ticker_received_ms', 'depth_received_ms', 'trade_received_ms'):
                check(market[name] is None or market[name] <= cutoff // NS, failures, 'view_receipt_not_future', name)
            check(record['view']['last_available_local_ns'] <= cutoff, failures, 'view_availability_not_future', cutoff)
            # Independent book check: when the latest available ticker carries exactly
            # the latest available depth version, both describe the same book state.
            while ticker_i < len(tickers) and tickers[ticker_i][0] <= cutoff:
                last_ticker = tickers[ticker_i]; ticker_i += 1
            while depth_i < len(depth_versions) and depth_versions[depth_i][0] <= cutoff:
                last_depth = depth_versions[depth_i]; depth_i += 1
            if last_ticker and last_depth and last_ticker[1] == last_depth[1]:
                ticker_comparisons += 1
                same = (Decimal(str(market['best_bid'])) == last_ticker[2] and Decimal(str(market['best_ask'])) == last_ticker[3])
                ticker_matches += same
                check(same, failures, 'agent_top_equals_same_version_ticker', dict(cutoff=cutoff, view=[market['best_bid'], market['best_ask']],
                      ticker=[str(last_ticker[2]), str(last_ticker[3])]))
            # Inventory visible to the decision = fills whose feedback was available by the cutoff.
            for item in sorted(pending):
                if item[0] <= cutoff:
                    _, side, q, p = item
                    apply_fill(applied_ledger, side, q, p, maker_rate)
            pending = [item for item in pending if item[0] > cutoff]
            acc = record['accounting']
            check(Fraction(Decimal(acc['base_quantity'])) == applied_ledger['base']
                  and Fraction(Decimal(acc['quote_quantity'])) == applied_ledger['quote'],
                  failures, 'decision_inventory_equals_available_fills', dict(cutoff=cutoff))
            for prepared in record['decision']['oms_result']['prepared_commands']:
                order = prepared['order']
                if prepared['command']['command_type'] == 'PLACE':
                    placed_by[order['client_order_id']] = dict(cutoff=cutoff, scheduled_arrival_ns=record['scheduled_arrival_ns'])
                    lower_decision_exchange = anchor_exchange + (cutoff - anchor_local)
                    check(record['scheduled_arrival_ns'] >= lower_decision_exchange + timing['outbound_ns'],
                          failures, 'arrival_after_decision_plus_outbound', order['client_order_id'])
        elif kind == 'FEEDBACK' and record['applied_fill_id'] is not None:
            response, cause = record['response'], record['cause']
            client = response['client_order_id']
            order = orders[client]
            trade_id = cause['event']['trade_id'] if cause else None
            native = trades.get(trade_id)
            check(native is not None, failures, 'fill_trade_id_in_native_archive', trade_id)
            if native is None:
                continue
            q, p = Decimal(str(response['fill_quantity'])), Decimal(str(response['fill_price']))
            t_ns = native['time_ms'] * NS
            check(record['generated_exchange_ns'] == t_ns, failures, 'fill_time_is_native_trade_time', trade_id)
            check(Decimal(str(cause['event']['price'])) == native['price'] and Decimal(str(cause['event']['quantity'])) == native['quantity'],
                  failures, 'cause_equals_native_trade', trade_id)
            check((order['side'] == 'BID' and native['taker'] == 'SELL') or (order['side'] == 'ASK' and native['taker'] == 'BUY'),
                  failures, 'fill_side_opposes_taker', trade_id)
            check(p == Decimal(str(order['price'])), failures, 'fill_at_order_price', client)
            check((order['side'] == 'BID' and native['price'] <= p) or (order['side'] == 'ASK' and native['price'] >= p),
                  failures, 'trade_at_or_through_order_price', trade_id)
            arrival_ns = order['arrival_at_ms'] * NS
            check(arrival_ns <= t_ns, failures, 'fill_after_order_arrival', client)
            check(client in placed_by and arrival_ns >= placed_by[client]['scheduled_arrival_ns'], failures, 'arrival_is_scheduled_arrival', client)
            if order['cancel_effective_at_ms'] is not None:
                check(t_ns <= order['cancel_effective_at_ms'] * NS, failures, 'fill_not_after_cancel_effective', client)
            check(arrivals.get(client, {}).get('status') == 'PASSIVE', failures, 'filled_order_passive_at_arrival', client)
            rho = timing['feedback_delay_exchange_ns']
            barrier = anchor_local + max(0, t_ns + rho - anchor_exchange)
            check(record['available_local_ns'] == barrier, failures, 'feedback_barrier_recomputed', client)
            # Delivered at the first decision whose cutoff reaches availability, never later.
            check(record['available_local_ns'] > last_cutoff, failures, 'feedback_not_delayed_past_a_decision', client)
            per_trade[trade_id] += q
            fills.append(dict(fill_id=record['applied_fill_id'], client=client, side=order['side'], quantity=q, price=p,
                              trade_id=trade_id, time_ns=t_ns, available_local_ns=record['available_local_ns']))
            pending.append((record['available_local_ns'], order['side'], Fraction(q), Fraction(p)))
            apply_fill(ledger, order['side'], Fraction(q), Fraction(p), maker_rate)
    for trade_id, quantity in per_trade.items():
        check(quantity <= trades[trade_id]['quantity'], failures, 'fills_per_trade_within_trade_volume', trade_id)
    ids = [f['fill_id'] for f in fills]
    check(len(ids) == len(set(ids)), failures, 'fill_ids_unique', len(ids))
    # Raw Paper responses: an independent ledger, not built from OMS-applied fills.
    raw_ledger = dict(base=Fraction(Decimal(summary['initial_accounting']['base_quantity'])),
                      quote=Fraction(Decimal(summary['initial_accounting']['quote_quantity'])), fees=Fraction(0))
    raw_fill_ids = []
    for response in orders_doc['paper_responses']:
        if response['response_type'] == 'FILL_RECEIVED':
            raw_fill_ids.append(response['fill_id'])
            side = orders[response['client_order_id']]['side']
            apply_fill(raw_ledger, side, Fraction(Decimal(str(response['fill_quantity']))),
                       Fraction(Decimal(str(response['fill_price']))), maker_rate)
    check(sorted(raw_fill_ids) == sorted(ids) == summary['fill_ids'], failures, 'paper_fills_equal_applied_fills', len(raw_fill_ids))
    acc = summary['accounting']
    for name, ledger_ in (('applied', ledger), ('raw_paper', raw_ledger)):
        check(Fraction(Decimal(acc['base_quantity'])) == ledger_['base'] and Fraction(Decimal(acc['quote_quantity'])) == ledger_['quote']
              and Fraction(Decimal(acc['fees_paid_quote'])) == ledger_['fees'], failures, f'final_accounting_equals_{name}_ledger', acc)
    check(ledger['base'] >= 0 and ledger['quote'] >= 0, failures, 'nonnegative_final_balances', acc)
    check(summary['pending_feedback'] == 0 and summary['pending_order_events'] == 0, failures, 'drained', summary['pending_feedback'])
    check(summary['max_added_feedback_lag_ns'] == 0, failures, 'no_added_feedback_lag', summary['max_added_feedback_lag_ns'])
    examples = failures.pop('_examples', [])
    return dict(status='PASS' if not failures else 'FAIL', failures=dict(failures), examples=examples,
                decisions=decisions, fills=len(fills), native_trades=len(trades), distinct_fill_trades=len(per_trade),
                agent_ticker_comparisons=ticker_comparisons, agent_ticker_matches=ticker_matches,
                fees=str(ledger['fees']), symbol=summary['symbol'], scenario=summary['scenario'])


def apply_fill(ledger, side, quantity, price, rate):
    notional = quantity * price
    fee = notional * rate
    ledger['fees'] += fee
    if side == 'BID':
        ledger['base'] += quantity
        ledger['quote'] -= notional + fee
    else:
        ledger['base'] -= quantity
        ledger['quote'] += notional - fee
