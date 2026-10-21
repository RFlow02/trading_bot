import copy,unittest
from market_data.market_tests.test_hyperliquid_spot import META,book
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta,parse_l2_snapshot,HyperliquidDataError
from market_data.market_files.hyperliquid_aggregate_quarantine import inspect_aggregate
I=instruments_from_spot_meta(META,'mainnet')['@107']

class AggregateQuarantineTests(unittest.TestCase):
    def test_explicit_spread_is_metadata_not_rounded_touch_difference(self):
        raw=book(1,[('100','1')],[('101','1')]);raw['spread']='0.5'
        out=inspect_aggregate(raw,I,n_sig_figs=4)
        self.assertEqual(out['spread_metadata'],'0.5');self.assertIsNone(out['aggregate_notional'])
        self.assertFalse(out['native_v2_eligible']);self.assertFalse(out['operational_use'])
        with self.assertRaises(HyperliquidDataError):parse_l2_snapshot(raw,I)

    def test_missing_spread_is_explicit_observed_variant_without_inference(self):
        raw=book(1,[('100','1')],[('101','1')])
        out=inspect_aggregate(raw,I,n_sig_figs=5,mantissa=2)
        self.assertIsNone(out['spread_metadata']);self.assertEqual(out['spread_semantics'],'UNVERIFIED')

    def test_request_and_profile_versions_are_strict(self):
        raw=book(1,[('100','1')],[('101','1')])
        for kwargs in (dict(n_sig_figs=True),dict(n_sig_figs=None),dict(n_sig_figs=6),dict(n_sig_figs=4,mantissa=2),
                       dict(n_sig_figs=5,mantissa=True),dict(n_sig_figs=5,mantissa=3),dict(n_sig_figs=4,profile='V2')):
            with self.assertRaises(HyperliquidDataError):inspect_aggregate(raw,I,**kwargs)

    def test_malformed_unknown_fields_identity_order_and_conflicts_are_refused(self):
        raw=book(1,[('100','1')],[('101','1')]);raw['spread']='0.5'
        mutations=(lambda x:x.update(foo=1),lambda x:x.update(version=2),lambda x:x.update(coin='@1'),
            lambda x:x.update(time=True),lambda x:x.update(spread='NaN'),lambda x:x.update(spread='-1'),
            lambda x:x.update(spread=1),lambda x:x['levels'][0].append(dict(x['levels'][0][0])),
            lambda x:x['levels'][0][0].update(n=0),lambda x:x['levels'][1][0].update(px='99'))
        for mutate in mutations:
            bad=copy.deepcopy(raw);mutate(bad)
            with self.assertRaises((ValueError,ArithmeticError)):inspect_aggregate(bad,I,n_sig_figs=4)
