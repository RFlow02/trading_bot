"""Hyperliquid Spot identity from spotMeta and full-snapshot L2 book into the existing MarketState units."""
import copy
from decimal import Decimal
import unittest

from market_data.market_files.book_integrity import raw_book_consumable
from market_data.market_files.hyperliquid_spot import (
    HyperliquidDataError, HyperliquidSpotInstrument, L2SnapshotBook, instruments_from_spot_meta,
    parse_l2_snapshot, resolve_by_token_ids,
)
from market_data.market_files.market_state import build_market_state
from market_data.market_files.mexc_client import create_raw_state

# Shape of the official spotMeta example, plus a sparse pair index (107 at list position 2) as on mainnet.
META = dict(
    tokens=[dict(name='USDC', szDecimals=8, weiDecimals=8, index=0, tokenId='0x6d1e7cde53ba9467b783cb7c530ce054',
                 isCanonical=True),
            dict(name='PURR', szDecimals=0, weiDecimals=5, index=1, tokenId='0xc1fb593aeffbeb02f85e0308e9956a90',
                 isCanonical=True),
            dict(name='HFUN', szDecimals=2, weiDecimals=8, index=2, tokenId='0xbaf265ef389da684513d98d68edf4eae',
                 isCanonical=False),
            dict(name='HYPE', szDecimals=2, weiDecimals=8, index=150, tokenId='0x0d01dc56dcaaca66ad901c959b4011ec',
                 isCanonical=False)],
    universe=[dict(name='PURR/USDC', tokens=[1, 0], index=0, isCanonical=True),
              dict(name='@1', tokens=[2, 0], index=1, isCanonical=False),
              dict(name='@107', tokens=[150, 0], index=107, isCanonical=False)])


def book(time, bids, asks, coin='@107'):
    return dict(coin=coin, time=time, levels=[[dict(px=p, sz=s, n=1) for p, s in bids],
                                              [dict(px=p, sz=s, n=1) for p, s in asks]])


class IdentityTests(unittest.TestCase):
    def test_pairs_bind_network_index_and_token_ids(self):
        instruments = instruments_from_spot_meta(META, 'mainnet')
        hype = instruments['@107']
        self.assertEqual((hype.asset_id, hype.base, hype.quote, hype.sz_decimals), (10107, 'HYPE', 'USDC', 2))
        self.assertEqual(instruments['PURR/USDC'].asset_id, 10000)
        self.assertEqual(resolve_by_token_ids(instruments, hype.base_token_id, hype.quote_token_id), hype)
        self.assertEqual(HyperliquidSpotInstrument.from_payload(hype.payload()), hype)
        self.assertNotEqual(instruments_from_spot_meta(META, 'testnet')['@107'], hype)

    def test_malformed_or_ambiguous_metadata_is_refused(self):
        mutations = (
            lambda m: m['tokens'].append(dict(m['tokens'][1])),                       # duplicated token index
            lambda m: m['tokens'][2].update(tokenId=m['tokens'][1]['tokenId']),         # duplicated token id
            lambda m: m['universe'][2].update(tokens=[999, 0]),                         # unknown token
            lambda m: m['universe'][1].update(name='ETH/USDT'),                         # name from spelling
            lambda m: m['universe'].append(dict(m['universe'][2])),                     # duplicated pair
            lambda m: m['tokens'][3].update(szDecimals=9),
            lambda m: m['tokens'][3].update(tokenId='0xABC'),
        )
        for mutate in mutations:
            meta = copy.deepcopy(META)
            mutate(meta)
            with self.assertRaises(HyperliquidDataError):
                instruments_from_spot_meta(meta, 'mainnet')
        with self.assertRaises(HyperliquidDataError):
            instruments_from_spot_meta(META, 'devnet')


class L2Tests(unittest.TestCase):
    def setUp(self):
        self.instrument = instruments_from_spot_meta(META, 'mainnet')['@107']

    def test_each_snapshot_replaces_the_book_no_ghost_levels(self):
        b = L2SnapshotBook(self.instrument)
        self.assertTrue(b.apply(book(1000, [('10', '1'), ('9.99', '5')], [('11', '2')]), 2000))
        self.assertTrue(b.apply(book(1500, [('9', '3')], [('12', '4')]), 2600))
        fields = b.raw_state_fields()
        self.assertEqual((fields['best_bid'], fields['best_ask'], fields['bid_quantity']), (9.0, 12.0, 3.0))
        self.assertEqual(len(b.snapshot.bids), 1)
        self.assertEqual((fields['depth_timestamp_ms'], fields['depth_received_ms']), (1500, 2600))

    def test_depth_is_quote_notional_in_the_band_and_coverage_is_explicit(self):
        b = L2SnapshotBook(self.instrument, depth_distance_percentage=0.5)
        b.apply(book(1, [('100', '1'), ('99.6', '2'), ('99.4', '10')], [('100.2', '3')]), 5)
        fields = b.raw_state_fields()
        self.assertAlmostEqual(fields['bid_depth'], 100 + 199.2)   # 99.4 is outside 0.5%
        self.assertTrue(fields['bid_depth_band_covered'])
        self.assertFalse(fields['ask_depth_band_covered'])         # one ask level: beyond it is unknown, not zero

    def test_time_order_duplicates_and_conflicts(self):
        b = L2SnapshotBook(self.instrument)
        b.apply(book(1000, [('10', '1')], [('11', '1')]), 1)
        self.assertFalse(b.apply(book(1000, [('10', '1')], [('11', '1')]), 2))
        self.assertEqual(b.duplicates, 1)
        with self.assertRaisesRegex(HyperliquidDataError, 'conflicting'):
            b.apply(book(1000, [('10', '2')], [('11', '1')]), 3)
        with self.assertRaisesRegex(HyperliquidDataError, 'backwards'):
            b.apply(book(999, [('10', '1')], [('11', '1')]), 4)

    def test_invalid_snapshots_are_refused(self):
        bad = (book(1, [('11', '1')], [('11', '1')]),                 # locked
               book(1, [('12', '1')], [('11', '1')]),                 # crossed
               book(1, [('9', '1'), ('10', '1')], [('11', '1')]),     # bids not descending
               book(1, [('10', '0')], [('11', '1')]),                 # zero size
               book(1, [('10', '1')], [('11', '1')], coin='@1'),      # other market
               book(1, [], [('11', '1')]))
        for payload in bad:
            with self.assertRaises((HyperliquidDataError, ArithmeticError)):
                parse_l2_snapshot(payload, self.instrument)

    def test_market_state_from_the_snapshot_and_invalidation(self):
        b = L2SnapshotBook(self.instrument)
        b.apply(book(1000, [('77.9', '4')], [('78.1', '2')]), 1010)
        raw = create_raw_state()
        raw.update(b.raw_state_fields(), trade_timestamp_ms=990, trade_received_ms=1000,
                   buy_volume_5s=0., sell_volume_5s=0.)
        state = build_market_state('@107', raw, 1020)
        self.assertEqual((state.best_bid, state.best_ask, state.ask_depth), (77.9, 78.1, 78.1*2))
        b.invalidate()
        raw.update(b.raw_state_fields())
        self.assertFalse(raw_book_consumable(raw))
        with self.assertRaises(ValueError):
            build_market_state('@107', raw, 1030)
        self.assertEqual(Decimal('78.1')*2, Decimal('156.2'))


if __name__ == '__main__':
    unittest.main()
