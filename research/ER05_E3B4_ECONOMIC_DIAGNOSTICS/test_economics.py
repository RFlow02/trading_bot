"""Deterministic validation of ER05-E3B-4 economic calculations and of the independent audit."""
import base64
import copy
import gzip
import json
from fractions import Fraction as Fr
from pathlib import Path
import tempfile
import unittest

from market_data.market_files.mexc_d1_decoder import MexcD1Decoder
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS import economics as ec
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.audit import audit_run


def fill(side, q, p, t, fee_rate=Fr(0), mid=None, trade='t'):
    q, p = Fr(q), Fr(p)
    return dict(side=side, quantity=q, price=p, time_ms=t, fee=q * p * Fr(fee_rate),
                mid_at_fill=None if mid is None else Fr(mid), trade_id=trade)


class EconomicsTests(unittest.TestCase):
    def test_ledger_zero_and_nonzero_fees_and_negative_refusal(self):
        fills = [fill('BID', 2, 100, 1), fill('ASK', 1, 110, 2)]
        zero = ec.ledger(0, 1000, fills)
        self.assertEqual((zero['base'], zero['quote'], zero['fees']), (1, 910, 0))
        fee = ec.ledger(0, 1000, [fill('BID', 2, 100, 1, '0.001'), fill('ASK', 1, 110, 2, '0.001')])
        self.assertEqual(fee['fees'], Fr('0.2') + Fr('0.11'))
        self.assertEqual(fee['quote'], 1000 - 200 - Fr('0.2') + 110 - Fr('0.11'))
        with self.assertRaises(ValueError):
            ec.ledger(0, 10, [fill('BID', 1, 100, 1)])
        with self.assertRaises(ValueError):
            ec.ledger(0, 1000, [fill('ASK', 1, 100, 1)])

    def test_decomposition_is_exact_with_partial_close_residual_and_fees(self):
        fills = [fill('BID', 3, 99, 1, '0.001', mid=100), fill('ASK', 1, 102, 2, '0.001', mid=101),
                 fill('BID', '0.5', 98, 3, '0.001', mid='98.5')]
        d = ec.pnl_decomposition(0, 1000, 100, fills, Fr(97))
        self.assertEqual(d['residual'], 0)
        self.assertEqual(d['spread_capture'], 3 * 1 + 1 * (102 - 101) * 1 + Fr('0.5') * Fr('0.5'))
        self.assertEqual(d['gross_before_fees'], d['equity_change'] + d['fees'])
        end = ec.ledger(0, 1000, fills)
        self.assertEqual(d['equity_change'], end['quote'] + end['base'] * 97 - 1000)
        zero = ec.pnl_decomposition(0, 1000, 100, [dict(f, fee=Fr(0)) for f in fills], Fr(97))
        self.assertEqual(zero['fees'], 0)
        self.assertEqual(zero['gross_before_fees'], zero['equity_change'])
        # Fee changes only the fee term, never the spread or movement terms.
        self.assertEqual(zero['spread_capture'], d['spread_capture'])
        self.assertEqual(zero['inventory_movement'], d['inventory_movement'])

    def test_markout_signs_ties_and_missing_prices(self):
        times, mids = [1000, 2000, 3000, 31000], [Fr(100), Fr(101), Fr(102), Fr(90)]
        bid = fill('BID', 1, 99, 2000)
        out = ec.markouts(bid, times, mids, end_ms=40000)
        self.assertEqual(out['mid_at_fill'], 100)          # same-ms top (2000) follows the trade
        self.assertEqual(out['spread_capture'], 1)
        self.assertEqual(out['horizons'][1]['execution'], 102 - 99)   # top at exactly t+1s is known
        self.assertEqual(out['horizons'][1]['movement'], 2)
        self.assertEqual(out['horizons'][1]['execution'], out['spread_capture'] + out['horizons'][1]['movement'])
        ask = fill('ASK', 1, 101, 2000, '0.001')
        a = ec.markouts(ask, times, mids, end_ms=40000)
        self.assertEqual(a['spread_capture'], 1)                # sold 1 above the prior mid
        self.assertEqual(a['horizons'][30]['execution'], -(Fr(90) - 101))     # sold at 101, mid later 90
        self.assertEqual(a['horizons'][30]['movement'], -(Fr(90) - 100))
        self.assertEqual(a['horizons'][30]['net'], a['horizons'][30]['execution'] - Fr('0.101'))
        late = ec.markouts(fill('BID', 1, 99, 20000), times, mids, end_ms=40000)
        self.assertIsNone(late['horizons'][30])            # beyond coverage: never final or zero value
        early = ec.markouts(fill('BID', 1, 99, 500), times, mids, end_ms=40000)
        self.assertIsNone(early['mid_at_fill'])
        self.assertIsNone(early['horizons'][1])

    def test_recycling_fifo_partial_and_unfinished(self):
        fills = [fill('BID', 2, 100, 0), fill('ASK', 1, 101, 10), fill('BID', 1, 99, 20), fill('ASK', 2, 102, 30)]
        self.assertEqual(ec.recycle_cycles([f['side'] for f in fills]), 1)
        trips, lots = ec.fifo_round_trips(fills)
        self.assertEqual([t['quantity'] for t in trips], [1, 1, 1])
        self.assertEqual([t['holding_ms'] for t in trips], [10, 30, 10])
        self.assertEqual(sum(t['pnl'] for t in trips), 1 + 2 + 3)
        self.assertEqual(lots, [])
        trips, lots = ec.fifo_round_trips(fills[:3])
        self.assertEqual(sum(l['quantity'] for l in lots), 2)
        with self.assertRaises(ValueError):
            ec.fifo_round_trips([fill('ASK', 1, 1, 0)])

    def test_distribution_bootstrap_drawdown_and_empty(self):
        d = ec.distribution([-2, -1, 3], [1, 1, 2])
        self.assertAlmostEqual(d['mean'], (-2 - 1 + 6) / 4)
        self.assertEqual(d['unfavourable_share'], .5)
        self.assertEqual(d['median'], -1)
        self.assertIsNone(ec.distribution([]))
        items = [(t, float(t % 7 - 3), 1.0) for t in range(0, 3_000_000, 50_000)]
        a = ec.block_bootstrap_mean(items, 300000, 200, 7)
        self.assertEqual(a, ec.block_bootstrap_mean(items, 300000, 200, 7))
        self.assertLessEqual(a['p025'], a['p975'])
        self.assertIsNone(ec.block_bootstrap_mean([], 300000, 10, 1))
        self.assertEqual(ec.max_drawdown([Fr(10), Fr(12), Fr(9), Fr(11), Fr(8)]), 4)

    def test_active_coverage_is_an_interval_union(self):
        intervals = [(0, 10, 'BID', Fr(1)), (5, 20, 'BID', Fr(1)), (30, 40, 'BID', Fr(1)), (0, 100, 'ASK', Fr(1))]
        self.assertEqual(ec.coverage(intervals, 'BID', 0, 100), Fr(3, 10))
        self.assertEqual(ec.coverage(intervals, 'ASK', 0, 100), 1)
        self.assertEqual(ec.coverage(intervals, 'BID', 35, 45), Fr(1, 2))
        self.assertIsNone(ec.coverage(intervals, 'BID', 5, 5))

    def test_no_ask_reason_precedence(self):
        risk = dict(blocked_sides=[], action=0, primary_reason=None)
        quoted = dict(should_quote=True, reason='quote_generated')
        self.assertEqual(ec.no_ask_reason(Fr(0), Fr(1), risk, quoted, Fr(1)), 'NO_BASE_INVENTORY')
        self.assertEqual(ec.no_ask_reason(Fr('0.5'), Fr(1), risk, quoted, Fr(1)), 'BASE_BELOW_MIN_ORDER_NOTIONAL')
        self.assertEqual(ec.no_ask_reason(Fr(2), Fr(1), dict(risk, action=2, primary_reason='STALE_DEPTH'), quoted, Fr(1)), 'RISK_STALE_DEPTH')
        self.assertEqual(ec.no_ask_reason(Fr(2), Fr(1), risk, quoted, Fr(1)), 'BASE_BELOW_THREE_LEVEL_MINIMUM_INFERRED')
        self.assertEqual(ec.no_ask_reason(Fr(5), Fr(1), risk, quoted, Fr(1)), 'QUOTE_ENGINE_NO_ASK_quote_generated')

    def test_liquidation_requires_visible_depth_and_charges_taker(self):
        bids = [(Fr(99), Fr(1)), (Fr(100), Fr(1))]
        self.assertEqual(ec.liquidation(bids, Fr('1.5'), Fr('0.002')), (100 + Fr('0.5') * 99) * Fr('0.998'))
        self.assertIsNone(ec.liquidation(bids, Fr(3), Fr(0)))

    def test_active_order_reach_respects_arrival_and_cancel_ties(self):
        intervals = [(100, 200, 'BID', Fr(10))]
        out = ec.active_side_classification([(100, 'SELL', Fr(9)), (150, 'SELL', Fr(9)), (150, 'SELL', Fr(10)),
                                             (160, 'SELL', Fr(11)), (200, 'SELL', Fr(9)), (201, 'SELL', Fr(9)),
                                             (150, 'BUY', Fr(12))], intervals)
        status = [(r['time_ms'], r['side'], r['status']) for r in out]
        self.assertIn((100, 'BID', 'NO_ACTIVE_ORDER'), status)       # trade at arrival ms precedes the order
        self.assertIn((150, 'BID', 'THROUGH'), status)
        self.assertIn((150, 'BID', 'AT_PRICE'), status)
        self.assertIn((160, 'BID', 'NOT_REACHED'), status)
        self.assertIn((200, 'BID', 'THROUGH'), status)               # trade at cancel-effective ms precedes cancel
        self.assertIn((201, 'BID', 'NO_ACTIVE_ORDER'), status)
        self.assertIn((150, 'ASK', 'NO_ACTIVE_ORDER'), status)
        self.assertLess([r for r in out if r['status'] == 'NOT_REACHED'][0]['distance_bps'], 0)


# ---------------------------------------------------------------------------
# Independent audit: a synthetic native archive and run, then falsifications
# ---------------------------------------------------------------------------

ANCHOR_LOCAL, PUB0 = 1_000_000_000, 1_700_000_000_000_000_000
PROTOCOL = dict(session=dict(anchor_local_ns=ANCHOR_LOCAL, first_publication_exchange_ns=PUB0),
                timing_scenarios=dict(T=dict(anchor_offset_ns=1_000_000_000, outbound_ns=150_000_000,
                    feedback_delay_exchange_ns=500_000_000, cancel_effective_delay_ns=50_000_000, processing_ns=5_000_000)))


def native_deal_frame(trade_id, price, qty, taker_type, time_ms, send_ms, receive_ns, sequence):
    message = MexcD1Decoder()._message_class()
    message.channel = 'spot@public.aggre.deals.v3.api.pb@100ms@XUSDT'
    message.symbol = 'XUSDT'
    message.sendTime = send_ms
    deal = message.publicAggreDeals.deals.add()
    deal.price, deal.quantity, deal.tradeType, deal.time, deal.tradeId = price, qty, taker_type, time_ms, trade_id
    return dict(frame_base64=base64.b64encode(message.SerializeToString()).decode(),
                receipt=dict(clock=dict(monotonic_after_ns=receive_ns, monotonic_before_ns=receive_ns, wall_ns=0), sequence=sequence))


def synthetic_run(root):
    """Decision at anchor+5s; order arrives at venue anchor+1s+5s+150ms; a SELL through it fills."""
    root = Path(root)
    dataset, run = root / 'data', root / 'run'
    dataset.mkdir(); run.mkdir()
    venue0 = PUB0 + 1_000_000_000
    cutoff = ANCHOR_LOCAL + 5_000_000_000
    arrival_ms = (venue0 + 5_000_000_000 + 150_000_000) // 1_000_000
    trade_ms = arrival_ms + 100
    frames = [native_deal_frame('T1', '99.5', '0.3', 2, trade_ms, trade_ms + 50, ANCHOR_LOCAL + 7_000_000_000, 1)]
    (dataset / 'frames.ndjson').write_text(''.join(json.dumps(f) + '\n' for f in frames))
    available = ANCHOR_LOCAL + (trade_ms * 1_000_000 + 500_000_000 - venue0)
    order = dict(client_order_id='o1', side='BID', price=100.0, quantity=0.2, status='FILLED', arrival_at_ms=arrival_ms,
                 cancel_effective_at_ms=None)
    decision = dict(kind='DECISION', cutoff_local_ns=cutoff, scheduled_arrival_ns=arrival_ms * 1_000_000,
        view=dict(market=dict(best_bid=99.9, best_ask=100.1, ticker_received_ms=cutoff // 10**6, depth_received_ms=cutoff // 10**6,
                              trade_received_ms=None), last_available_local_ns=cutoff - 1),
        accounting=dict(base_quantity='0', quote_quantity='1000'),
        decision=dict(oms_result=dict(prepared_commands=[dict(command=dict(command_type='PLACE'), order=dict(client_order_id='o1'))])))
    feedback = dict(kind='FEEDBACK', applied_fill_id='f1', generated_exchange_ns=trade_ms * 1_000_000, available_local_ns=available,
        response=dict(client_order_id='o1', fill_quantity=0.2, fill_price=100.0),
        cause=dict(event=dict(trade_id='T1', price=99.5, quantity=0.3)))
    later = copy.deepcopy(decision)
    later.update(cutoff_local_ns=available + 1, accounting=dict(base_quantity='0.2', quote_quantity='980'))
    later['decision']['oms_result']['prepared_commands'] = []
    later['view']['market'].update(ticker_received_ms=(available + 1) // 10**6, depth_received_ms=(available + 1) // 10**6)
    later['view']['last_available_local_ns'] = available
    with gzip.open(run / 'TRACE.jsonl.gz', 'wt', encoding='utf-8') as f:
        for record in (decision, feedback, later):
            f.write(json.dumps(record) + '\n')
    summary = dict(symbol='X/USDT', scenario='S', run=dict(timing='T'), fee_schedule=dict(maker_rate='0'),
        initial_accounting=dict(base_quantity='0', quote_quantity='1000'), fill_ids=['f1'],
        accounting=dict(base_quantity='0.2', quote_quantity='980', fees_paid_quote='0'),
        pending_feedback=0, pending_order_events=0, max_added_feedback_lag_ns=0)
    orders = dict(orders=[order], maker_arrivals=[dict(client_order_id='o1', status='PASSIVE')],
        paper_responses=[dict(response_type='FILL_RECEIVED', fill_id='f1', client_order_id='o1', fill_quantity=0.2, fill_price=100.0)])
    (run / 'SUMMARY.json').write_text(json.dumps(summary))
    (run / 'ORDERS.json').write_text(json.dumps(orders))
    return dataset, run


def mutate(run, name, change):
    data = json.loads((run / name).read_text())
    change(data)
    (run / name).write_text(json.dumps(data))


def mutate_trace(run, change):
    records = [json.loads(l) for l in gzip.open(run / 'TRACE.jsonl.gz', 'rt', encoding='utf-8')]
    change(records)
    with gzip.open(run / 'TRACE.jsonl.gz', 'wt', encoding='utf-8') as f:
        for r in records:
            f.write(json.dumps(r) + '\n')


class AuditFalsificationTests(unittest.TestCase):
    def run_audit(self, change=None):
        with tempfile.TemporaryDirectory() as tmp:
            dataset, run = synthetic_run(tmp)
            if change:
                change(run)
            return audit_run(run, dataset, PROTOCOL)

    def test_clean_synthetic_run_passes(self):
        result = self.run_audit()
        self.assertEqual(result['status'], 'PASS', result)
        self.assertEqual((result['fills'], result['distinct_fill_trades']), (1, 1))

    def test_each_injected_defect_is_detected(self):
        cases = {
            'fill_trade_id_in_native_archive': lambda r: mutate_trace(r, lambda x: x[1]['cause']['event'].update(trade_id='PHANTOM')),
            'fill_side_opposes_taker': lambda r: mutate(r, 'ORDERS.json', lambda d: d['orders'][0].update(side='ASK')),
            'trade_at_or_through_order_price': lambda r: mutate_trace(r, lambda x: x[1]['response'].update(fill_price=99.0)),
            'fill_after_order_arrival': lambda r: mutate(r, 'ORDERS.json', lambda d: d['orders'][0].update(arrival_at_ms=d['orders'][0]['arrival_at_ms'] + 1000)),
            'filled_order_passive_at_arrival': lambda r: mutate(r, 'ORDERS.json', lambda d: d['maker_arrivals'][0].update(status='CROSSED')),
            'feedback_barrier_recomputed': lambda r: mutate_trace(r, lambda x: x[1].update(available_local_ns=x[1]['available_local_ns'] - 1)),
            'fills_per_trade_within_trade_volume': lambda r: mutate_trace(r, lambda x: x[1]['response'].update(fill_quantity=0.4)),
            'decision_inventory_equals_available_fills': lambda r: mutate_trace(r, lambda x: x[2]['accounting'].update(base_quantity='0.3')),
            'view_receipt_not_future': lambda r: mutate_trace(r, lambda x: x[0]['view']['market'].update(trade_received_ms=x[0]['cutoff_local_ns'] // 10**6 + 1)),
            'arrival_after_decision_plus_outbound': lambda r: mutate_trace(r, lambda x: x[0].update(scheduled_arrival_ns=x[0]['scheduled_arrival_ns'] - 2_000_000)),
            'paper_fills_equal_applied_fills': lambda r: mutate(r, 'ORDERS.json', lambda d: d['paper_responses'].append(dict(d['paper_responses'][0], fill_id='f2'))),
            'final_accounting_equals_applied_ledger': lambda r: mutate(r, 'SUMMARY.json', lambda d: d['accounting'].update(quote_quantity='981')),
            'drained': lambda r: mutate(r, 'SUMMARY.json', lambda d: d.update(pending_feedback=1)),
        }
        for check, change in cases.items():
            with self.subTest(check):
                result = self.run_audit(change)
                self.assertEqual(result['status'], 'FAIL')
                self.assertIn(check, result['failures'])

    def test_duplicate_native_trade_id_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset, run = synthetic_run(tmp)
            frames = (dataset / 'frames.ndjson').read_text()
            (dataset / 'frames.ndjson').write_text(frames + frames)
            with self.assertRaises(AssertionError):
                audit_run(run, dataset, PROTOCOL)


if __name__ == '__main__':
    unittest.main()
