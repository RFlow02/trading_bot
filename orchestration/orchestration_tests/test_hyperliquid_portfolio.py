from decimal import Decimal as D
import unittest
from orchestration.portfolio import partition_virtual_capital
from orchestration.hyperliquid_policy import CampaignConfig,resolve_paper_trial
from market_data.market_tests.test_hyperliquid_spot import META
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta

SELECTOR=dict(min_window_duration=10,min_coverage_ratio=.8,min_spread_mean_bps=1.,
    min_spread_persistence_ratio=.5,min_two_sided_depth_persistence=.5,
    max_volatility_to_spread_ratio=100.,markout_horizon_seconds=1.,min_markout_samples_per_side=1)


class HyperliquidPortfolioTests(unittest.TestCase):
    def test_disjoint_buckets_round_down_and_never_reset_inventory(self):
        r=partition_virtual_capital(D('1000'),['a','b','c'],3,D('500'))
        self.assertEqual(sum(r['allocations'].values())+r['idle_quote'],D(1000))
        self.assertEqual(r['allocations']['a'],D('333.33'))
        self.assertEqual(partition_virtual_capital(D(1000),[],3,D(500))['idle_quote'],D(1000))

    def test_metadata_and_ranking_do_not_authorize_session(self):
        i=instruments_from_spot_meta(META,'mainnet')['@107']
        cfg=CampaignConfig(selector=SELECTOR)
        self.assertEqual(resolve_paper_trial(i,cfg,dict(eligible=True,rankable=True),None,1)['status'],'REFUSED')
        with self.assertRaises(ValueError):CampaignConfig(selector=SELECTOR,policy='V2')

    def test_no_implicit_mexc_thresholds_or_nonfinite_capital(self):
        with self.assertRaises(ValueError):CampaignConfig()
        with self.assertRaises(ValueError):CampaignConfig(selector=SELECTOR,virtual_quote='NaN')
