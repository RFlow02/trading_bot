import copy,random,unittest
from decimal import Decimal,localcontext
from fractions import Fraction
from market_data.market_tests.test_hyperliquid_spot import META,book
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta,HyperliquidDataError
from market_data.market_files.hyperliquid_experimental_depth import visible_depth

I=instruments_from_spot_meta(META,'mainnet')['@107']
REQUEST=dict(type='l2Book',coin='@107')
def observe(raw):return visible_depth(raw,I,request=REQUEST)

class VisibleDepthTests(unittest.TestCase):
    def test_truncated_depth_remains_unknown_and_notional_is_exact_lower_bound(self):
        raw=book(1,[('100','2'),('99.99','3')],[('100.01','4'),('100.02','5')])
        out=observe(raw)
        self.assertEqual(Decimal(out['sides']['BID']['visible_lower_bound_quote']),Decimal('499.97'))
        self.assertIsNone(out['sides']['BID']['exact_full_band_quote'])
        self.assertFalse(out['native_v2_eligible']);self.assertEqual(out['band_bps'],10)

    def test_exact_boundary_does_not_prove_exhaustion(self):
        raw=book(1,[('100','1'),('99.9','1')],[('101','1'),('101.101','1')])
        a=observe(raw)
        self.assertIsNone(a['sides']['BID']['exact_full_band_quote'])
        self.assertIsNone(a['sides']['ASK']['exact_full_band_quote'])
        raw['levels'][0].append(dict(px='99.89',sz='100',n=1))
        self.assertEqual(Decimal(observe(raw)['sides']['BID']['exact_full_band_quote']),Decimal('199.9'))

    def test_complete_oracle_random_prefixes_never_overstate_in_band_notional(self):
        rng=random.Random(913)
        for exponent in (-20,-6,0,6,20):
            with localcontext() as ctx:
                ctx.prec=100
                scale=Decimal(10)**exponent
                for _ in range(40):
                    # Dense first 20 can be incomplete; full oracle has 80 exact levels.
                    bids=[(scale*(Decimal(100)-Decimal(i)/100),Decimal(rng.randrange(1,1000))/100) for i in range(80)]
                    asks=[(scale*(Decimal('100.001')+Decimal(i)/50),Decimal(rng.randrange(1,1000))/100) for i in range(80)]
                    count=rng.randrange(1,21)
                    raw=book(1,[(str(p),str(s)) for p,s in bids[:count]],[(str(p),str(s)) for p,s in asks[:count]])
                    out=observe(raw)
                    for side,levels,direction in (('BID',bids,-1),('ASK',asks,1)):
                        cut=Fraction(levels[0][0])*(1+Fraction(direction,1000))
                        oracle=sum((Fraction(p)*Fraction(s) for p,s in levels if (Fraction(p)>=cut if direction<0 else Fraction(p)<=cut)),Fraction())
                        self.assertLessEqual(Fraction(Decimal(out['sides'][side]['visible_lower_bound_quote'])),oracle)

    def test_boundary_concentration_asymmetric_book_and_tiny_spread(self):
        raw=book(1,[('100','0.001'),('99.90000001','999999999999'),('99.89999999','999999999999')],
            [('100.00000001','0.000000001'),('100.10000001001','9'),('101','4')])
        out=observe(raw)
        self.assertEqual(Decimal(out['sides']['BID']['exact_full_band_quote']),Decimal('99900000009900.19999999'))
        self.assertEqual(out['sides']['ASK']['full_band_status'],'EXACT_BY_EXTERNAL_WITNESS')

    def test_aggregate_or_unproven_request_is_rejected(self):
        raw=book(1,[('100','1')],[('101','1')])
        for request in ({},{'type':'l2Book','coin':'@107','nSigFigs':4},{'type':'l2Book','coin':'@1'}):
            with self.assertRaises(HyperliquidDataError):visible_depth(raw,I,request=request)
        raw['spread']='1'
        with self.assertRaises(HyperliquidDataError):observe(raw)

    def test_malformed_and_resource_extrema_are_explicit(self):
        raw=book(1,[('100','1')],[('101','1')])
        for mutate in (lambda x:x.update(coin='@1'),lambda x:x['levels'][0][0].update(sz='NaN'),
                       lambda x:x['levels'][0][0].update(px='1e-101')):
            bad=copy.deepcopy(raw);mutate(bad)
            with self.assertRaises((ValueError,ArithmeticError)):observe(bad)

    def test_aggregate_notional_is_not_identifiable_from_bucket_label_and_size(self):
        # Even GIVEN [100,101), identical label 100 / size 10 represents two books.
        # At cutoff 100.5, boundary concentration can change in-band depth 1001 -> 0.
        a=[(Fraction(1001,10),10)];b=[(Fraction(1009,10),10)]
        oracle=lambda rows:sum((p*s for p,s in rows if p<=Fraction(201,2)),Fraction())
        self.assertEqual(oracle(a),1001);self.assertEqual(oracle(b),0)
        self.assertGreater(100*10,oracle(b))
