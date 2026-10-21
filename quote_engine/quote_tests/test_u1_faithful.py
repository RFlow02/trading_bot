from dataclasses import replace
from decimal import Decimal as D
from types import SimpleNamespace
import unittest
from market_data.market_tests.test_hyperliquid_spot import META
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta
from oms.oms_files.pre_trade_capital import PreTradeCapitalBudget
from quote_engine.quote_files.u1_faithful import closed_anchor,ClosedAnchor,u1_desired,U1Config


class U1FaithfulTests(unittest.TestCase):
    def test_anchor_only_closed_contiguous_candles(self):
        rows=[dict(t=i*900000,T=(i+1)*900000-1,c='100') for i in range(80)]
        now=80*900000
        a=closed_anchor(rows,now)
        self.assertEqual((a.value,a.spacing_reference),(100.,100.))
        self.assertEqual(a,closed_anchor(rows+[dict(t=now,T=now+899999,c='1000000')],now))
        with self.assertRaises(ValueError):closed_anchor(rows[:20]+rows[21:],now)
        self.assertIsNone(closed_anchor(rows[:20],now))

    def test_ten_bands_each_side_no_short_and_fee_funding(self):
        i=instruments_from_spot_meta(META,'mainnet')['@107']
        market=SimpleNamespace(best_bid=99.9,best_ask=100.1)
        cap=SimpleNamespace(pre_trade_capital_budget=PreTradeCapitalBudget(i.coin,D(10),D(1000),D('.0004')))
        d=u1_desired(i,ClosedAnchor(100,100,1,2),market,cap,())
        self.assertEqual(len(d.orders),20)
        self.assertLessEqual(sum(D(str(o.quantity)) for o in d.orders if o.side=='ASK'),D(10))
        self.assertLessEqual(sum(D(str(o.price))*D(str(o.quantity))*D('1.0004') for o in d.orders if o.side=='BID'),D(1000))
        self.assertEqual([o.price for o in d.orders if o.side=='ASK'],list(map(float,range(101,111))))

    def test_funded_order_survives_zero_available(self):
        i=instruments_from_spot_meta(META,'mainnet')['@107']
        cap=SimpleNamespace(pre_trade_capital_budget=PreTradeCapitalBudget(i.coin,D(0),D(0),D('.0004')))
        actual=SimpleNamespace(symbol=i.coin,side='BID',price=99.,remaining_quantity=1.)
        d=u1_desired(i,ClosedAnchor(100,100,1,2),SimpleNamespace(best_bid=99.9,best_ask=100.1),cap,(actual,))
        self.assertEqual(len(d.orders),1);self.assertEqual(d.orders[0].quantity,1.)
        self.assertFalse(any(o.side=='ASK' for o in d.orders))
