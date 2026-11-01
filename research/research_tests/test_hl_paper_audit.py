"""The end-of-run Paper audit: a coherent journal is clean and each kind of broken journal is named."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from research.research_files.grid_strategy_lab import Bar
from research.research_files.hl_paper_audit import audit_candles, audit_records, audit_run

FEE = '0.0004'
T = 1_793_400_000_000


def snapshot(ms, bid='99', ask='101'):
    return 'snapshot', dict(bbo=[bid, ask], exchange_ms=ms)


def cycle(base, quote, fees='0'):
    return 'cycle', dict(base=base, quote=quote, fees=fees)


def order(side, px, sz='1'):
    return 'wire_action_unsigned', dict(action=dict(orders=[dict(b=side == 'BID', p=px, s=sz)]))


def accepted(n):
    return 'ledger', dict(ledger=dict(event_id=f'order:ORDER_ACCEPTED:hl-paper-1-{n:08d}'))


def cancelling(n):
    return 'ledger', dict(ledger=dict(attempt_id=f'hl-paper-1-{n:08d}/cancel-1'))


def trade(ms, px, side='BUY', sz='1', tag='a'):
    return 'trade', dict(px=px, side=side, sz=sz, trade_id=f'{ms}:@1:{tag}')


def fill(px='102', sz='1', side='ASK', fee='0.0408', base='9', quote='1101.9592'):
    return 'fill', dict(side=side, px=px, sz=sz, fee=fee, fee_quote_value=fee, fee_token='USDC',
                        accounting=dict(base=base, quote=quote))


def journal():
    """Ten coins and 1000 USDC; an ask at 102 accepted, swept by a buy at 103, filled once."""
    return [snapshot(T), cycle('10', '1000'), order('ASK', '102'), accepted(1), snapshot(T + 500),
            trade(T + 600, '103'), fill(), cycle('9', '1101.9592', '0.0408')]


class JournalTests(unittest.TestCase):
    def audit(self, records):
        return audit_records(records, FEE)[0]

    def test_a_coherent_journal_is_clean(self):
        result = self.audit(journal())
        self.assertEqual(result['anomalies'], {})
        self.assertEqual((result['fills'], result['orders'], result['trades']), (dict(ASK=1, BID=0), 1, 1))

    def test_each_broken_journal_is_named(self):
        cases = dict(
            FILL_WITHOUT_ACTIVE_ORDER=lambda j: j[:6] + [fill(px='105', fee='0.042', quote='1104.958')] + j[7:],
            TRADE_DOES_NOT_REACH_THE_ORDER=lambda j: j[:5] + [trade(T + 600, '101')] + j[6:],
            TRADE_OLDER_THAN_THE_ORDER=lambda j: j[:5] + [trade(T - 600, '103')] + j[6:],
            FILL_WITHOUT_TRADE=lambda j: j[:5] + j[6:],
            ORDER_OVERFILLED=lambda j: j[:2] + [order('ASK', '102', '0.5')] + j[3:],
            FILL_LARGER_THAN_THE_TRADES=lambda j: j[:5] + [trade(T + 600, '103', sz='0.5')] + j[6:],
            FEE_RATE_DIFFERS=lambda j: j[:6] + [fill(fee='0.0714', quote='1101.9286')] + [cycle('9', '1101.9286', '0.0714')],
            FILL_ACCOUNTING_DIFFERS=lambda j: j[:6] + [fill(quote='1101')] + j[7:],
            CYCLE_DIFFERS_FROM_REBUILT_BOOK=lambda j: j[:7] + [cycle('8', '1101.9592', '0.0408')],
            FEES_DIFFER=lambda j: j[:7] + [cycle('9', '1101.9592', '0.5')],
            DUPLICATE_TRADE=lambda j: j[:5] + [trade(T + 590, '100'), trade(T + 590, '100'), j[5]] + j[6:],
            ACCEPTED_ORDER_NOT_ON_THE_WIRE=lambda j: j[:3] + [accepted(2)] + j[4:],
            CROSSED_BOOK=lambda j: j[:4] + [snapshot(T + 500, '101', '101')] + j[5:],
            SNAPSHOT_TIME_WENT_BACK=lambda j: j[:4] + [snapshot(T - 1)] + j[5:],
        )
        for name, breaks in cases.items():
            with self.subTest(name):
                self.assertIn(name, self.audit(breaks(deepcopy(journal())))['anomalies'])

    def test_a_trade_through_that_never_fills_is_a_missed_fill_unless_a_cancel_is_in_flight(self):
        base = [snapshot(T), cycle('10', '1000'), order('ASK', '102'), accepted(1), snapshot(T + 500)]
        missed = self.audit(base + [trade(T + 600, '103')])
        self.assertEqual(missed['anomalies'], dict(TRADE_THROUGH_NEVER_FILLED=1))
        self.assertEqual(missed['missed_orders'], ['hl-paper-1-00000001'])
        in_flight = self.audit(base + [cancelling(1), trade(T + 600, '103')])
        self.assertEqual((in_flight['anomalies'], in_flight['trade_through_while_cancelling']), ({}, 1))
        at_level = self.audit(base + [trade(T + 600, '102')])                # the queue may be ahead: not a miss
        self.assertEqual(at_level['anomalies'], {})
        wrong_side = self.audit(base + [trade(T + 600, '103', side='SELL')])
        self.assertEqual(wrong_side['anomalies'], {})

    def test_a_bid_fill_with_the_fee_in_the_coin_rebuilds_the_book(self):
        records = [snapshot(T), cycle('10', '1000'), order('BID', '98'), accepted(1), snapshot(T + 500),
                   trade(T + 600, '97', side='SELL'),
                   ('fill', dict(side='BID', px='98', sz='1', fee='0.0004', fee_quote_value='0.0392', fee_token='COIN',
                                 accounting=dict(base='10.9996', quote='902'))),
                   cycle('10.9996', '902', '0.0392')]
        self.assertEqual(self.audit(records)['anomalies'], {})


class CandleTests(unittest.TestCase):
    def setUp(self):
        self.start = T - T % 300_000
        self.tape = {self.start + i*300_000: [10., 101., 99., 100] for i in range(4)}
        self.bar = lambda i, h=101., l=99., v=10.: Bar(self.start + i*300_000, 100., h, l, 100., v)

    def test_only_whole_bars_are_compared(self):
        result = audit_candles(self.tape, [self.bar(i, v=99. if i in (0, 3) else 10.) for i in range(4)])
        self.assertEqual((result['bars'], result['volume_missing_pct'], result['bars_with_unseen_extreme']), (2, 0., 0))

    def test_missing_volume_and_unseen_extremes(self):
        result = audit_candles(self.tape, [self.bar(1, h=102.), self.bar(2, v=30.)])
        self.assertEqual(result['bars_with_unseen_extreme'], 1)
        self.assertEqual(result['volume_missing_pct'], 50.)


class RunTests(unittest.TestCase):
    def test_a_run_folder_is_read_and_a_missing_journal_is_not_clean(self):
        with tempfile.TemporaryDirectory() as folder:
            run = Path(folder)
            self.assertEqual(audit_run(run, FEE), dict(clean=False, reason='NO_PAIR_JOURNALS', pairs={}))
            (run/'runtime').mkdir()
            db = run/'runtime'/'pair-1.sqlite3'
            con = sqlite3.connect(db)
            con.execute('create table journal_records (sequence integer primary key, event_type text, payload_json text)')
            con.executemany('insert into journal_records (event_type, payload_json) values (?, ?)',
                            [(event, json.dumps(payload)) for event, payload in journal()])
            con.commit()
            con.close()
            result = audit_run(run, FEE)
            self.assertTrue(result['clean'])
            self.assertEqual(result['pairs']['pair-1']['candles'], 'NOT_CHECKED')
            self.assertFalse(audit_run(run, '0.0007')['clean'])
            db.rename(run/'pair-1.sqlite3')                                # a replay writes its journals in its root
            self.assertTrue(audit_run(run, FEE)['clean'])


if __name__ == '__main__':
    unittest.main()
