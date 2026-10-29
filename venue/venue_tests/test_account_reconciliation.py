"""P1 read-only account: address checks, allowed queries, fills paging, reconciliation and the watch loop."""
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from venue.venue_files import hyperliquid_account
from venue.venue_files.account_reconciliation import compare_orders, reconcile
from venue.venue_files.account_watch import watch
from venue.venue_files.hyperliquid_account import AccountDataError, AccountReader, AccountSnapshot, checked_address

ADDRESS = '0x' + 'ab'*20
META = dict(tokens=[dict(name='USDC', index=0, tokenId='0x' + '0'*32, szDecimals=8),
                    dict(name='HYPE', index=150, tokenId='0x' + '1'*32, szDecimals=2)],
            universe=[dict(name='@107', tokens=[150, 0], index=107)])


def fill(t, side='B', px='40.0', sz='1.0', fee='0.0004', token='HYPE', tid=1, coin='@107'):
    return dict(coin=coin, px=px, sz=sz, side=side, time=t, oid=tid, tid=tid, hash='0x' + '0'*64, crossed=False,
                fee=fee, feeToken=token, startPosition='0', dir='Buy', closedPnl='0')


class Fake:
    """A transport answering the info queries from scripted state; every body is recorded."""
    def __init__(self, balances, fills=(), ledger=(), times=None):
        self.balances, self.fills, self.ledger = list(balances), list(fills), list(ledger)
        self.times, self.bodies = iter(times or range(1_000_000, 10**9, 100_000)), []

    def post(self, url, payload):
        body = json.loads(payload)
        self.bodies.append(body)
        kind = body['type']
        value = dict(spotMeta=lambda: META, exchangeStatus=lambda: dict(time=next(self.times)),
                     spotClearinghouseState=lambda: dict(balances=self.balances.pop(0)),
                     openOrders=lambda: [],
                     userFillsByTime=lambda: [f for f in self.fills if body['startTime'] <= f['time'] <= body['endTime']],
                     userNonFundingLedgerUpdates=lambda: [r for r in self.ledger
                                                          if body['startTime'] <= r['time'] <= body['endTime']])[kind]()
        return 200, json.dumps(value).encode()


def bal(usdc, hype):
    return [dict(coin='USDC', token=0, hold='0.0', total=usdc, entryNtl='0.0'),
            dict(coin='HYPE', token=150, hold='0.0', total=hype, entryNtl='0.0')]


def snap(first, usdc, hype):
    return AccountSnapshot(ADDRESS, first, first + 300, {'USDC': Decimal(usdc), 'HYPE': Decimal(hype)}, {}, ())


class AccountReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.reader = AccountReader(ADDRESS, transport=Fake([]))
        self.instruments = self.reader.instruments()

    def test_only_a_public_address_is_accepted(self):
        self.assertEqual(checked_address('0x' + 'AB'*20), ADDRESS)
        for bad in ('0x' + 'ab'*32, 'ab'*20, '0x' + 'zz'*20, None):
            with self.assertRaises(AccountDataError):
                checked_address(bad)

    def test_only_read_only_info_queries_are_allowed(self):
        for kind in ('order', 'cancel', 'withdraw3', 'usdSend'):
            with self.assertRaises(ValueError):
                self.reader.client.query(dict(type=kind))
        self.assertTrue(all(b['type'] in hyperliquid_account.ACCOUNT_QUERIES for b in self.reader.client.transport.bodies))

    def test_a_buy_explains_both_tokens_and_its_fee(self):
        r = reconcile(snap(0, '100', '0'), snap(60_000, '60', '0.9996'), self.parse([fill(30_000)]), [],
                      self.instruments)
        self.assertEqual((r['status'], r['unexplained'], r['fills']), ('OK', {}, 1))

    def test_a_missing_dollar_is_unexplained(self):
        r = reconcile(snap(0, '100', '0'), snap(60_000, '59', '0.9996'), self.parse([fill(30_000)]), [],
                      self.instruments)
        self.assertEqual(r['status'], 'UNEXPLAINED')
        self.assertEqual({k: Decimal(v) for k, v in r['unexplained'].items()}, {'USDC': Decimal(-1)})

    def test_transfers_between_perp_and_spot_are_explained(self):
        ledger = [dict(time=30_000, hash='0x1', delta=dict(type='accountClassTransfer', usdc='10.0', toPerp=True)),
                  dict(time=31_000, hash='0x2', delta=dict(type='deposit', usdc='5.0'))]
        r = reconcile(snap(0, '100', '0'), snap(60_000, '90', '0'), [], ledger, self.instruments)
        self.assertEqual(r['status'], 'OK')
        self.assertEqual([u['delta']['type'] for u in r['unclassified']], ['deposit'])

    def test_an_event_inside_a_read_interval_is_ambiguous(self):
        r = reconcile(snap(0, '100', '0'), snap(60_000, '60', '0.9996'), self.parse([fill(60_100)]), [],
                      self.instruments)
        self.assertEqual(r['status'], 'AMBIGUOUS')

    def test_orders_are_compared_by_oid(self):
        s = AccountSnapshot(ADDRESS, 0, 1, {}, {}, hyperliquid_account.parse_open_orders(
            [dict(coin='@107', oid=7, side='B', limitPx='39.0', sz='1.0', timestamp=5)]))
        self.assertEqual(compare_orders({7: ('@107', 'BUY', Decimal('39.0'), Decimal('1.0')), 8: None}, s),
                         dict(missing=[8], unexpected=[], different=[]))

    def test_fills_are_paged_and_perp_fills_kept_apart(self):
        fills = [fill(100, tid=1), fill(200, tid=2), fill(200, tid=3), fill(300, tid=4, coin='BTC')]
        reader = AccountReader(ADDRESS, transport=Fake([], fills=fills))
        with patch.object(hyperliquid_account, 'FILLS_PAGE', 2):
            spot, perp = reader.spot_fills(0, 1000)
        self.assertEqual([f.tid for f in spot], [1, 2, 3])
        self.assertEqual([p['tid'] for p in perp], [4])

    def test_the_watch_passes_on_an_explained_account_and_records_every_window(self):
        times = [1_000_000, 1_000_300, 1_600_000, 1_600_300, 2_200_000, 2_200_300]
        fake = Fake([bal('100', '0'), bal('60', '0.9996'), bal('60', '0.9996')], fills=[fill(1_300_000)], times=times)
        with tempfile.TemporaryDirectory() as tmp:
            summary = watch(AccountReader(ADDRESS, transport=fake), 2, 600, Path(tmp)/'out', sleep=lambda s: None)
            rows = [json.loads(line) for line in (Path(tmp)/'out'/'windows.ndjson').read_text().splitlines()]
        self.assertTrue(summary['passed'])
        self.assertEqual([r['status'] for r in rows], ['OK', 'OK'])
        self.assertEqual(rows[0]['fills'], 1)

    def parse(self, raws):
        return [hyperliquid_account.parse_spot_fill(r, account=ADDRESS, instrument=self.instruments[r['coin']])
                for r in raws]


if __name__ == '__main__':
    unittest.main()
