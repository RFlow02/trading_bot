import unittest
from market_data.market_tests.test_hyperliquid_spot import META, book
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta
from pair_selection.selector_files.hyperliquid_observer import HyperliquidObserver, ObservationPolicy
from pair_selection.selector_files.pair_selector import SelectorConfig


def fixture_observer():
    i=instruments_from_spot_meta(META,'mainnet')['@107']
    return HyperliquidObserver({'@107':i},ObservationPolicy(depth_band_bps=10))


class HyperliquidObservationTests(unittest.TestCase):
    def test_missing_evidence_never_ranked_and_v2_never_promoted(self):
        o=fixture_observer();o.last_receive=10000
        r=o.evaluate(0,10000,SelectorConfig(10,.8,1,.5,.5,100,1,1),order_notional=10)
        self.assertEqual(r['ranking'],[])
        self.assertFalse(r['v2_shadow']['promotion_allowed'])
        self.assertEqual(r['selection'][0]['gate_results']['coverage_ratio']['status'],'FAIL')

    def test_depth_units_band_coverage_and_duplicate_trade(self):
        o=fixture_observer()
        o.event('l2Book',book(1000,[('99','2'),('98','2')],[('101','3'),('102','3')]),1000)
        trade=dict(coin='@107',time=1001,tid=1,side='A',px='99',sz='1')
        o.event('trades',trade,1001);o.event('trades',trade,1002)
        self.assertEqual(len(o.trades['@107']),1)
        self.assertEqual(o.rows['@107'][0][2:4],(198.,303.))
        with self.assertRaises(ValueError):o.event('trades',dict(trade,sz='2'),1003)

    def test_truncated_depth_and_gap_not_filled(self):
        o=fixture_observer()
        o.event('l2Book',book(1000,[('99','2')],[('101','3')]),1000)
        self.assertEqual(o.rows['@107'][0][2:4],(None,None))
        o.event('gap',{},2000)
        self.assertIsNone(o.books['@107'].snapshot)
        self.assertIsNone(o.rows['@107'][-1][1])

    def test_clock_and_memory_fail_closed(self):
        o=fixture_observer();o.last_receive=100
        with self.assertRaises(ValueError):o.event('gap',{},99)
        with self.assertRaises(ValueError):o.evaluate(0,101,SelectorConfig(1,.8,1,.5,.5,100,1,1),order_notional=10)
