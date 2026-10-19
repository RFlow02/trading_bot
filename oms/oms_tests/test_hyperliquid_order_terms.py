"""Hyperliquid Spot canonical terms: official examples, audit reproductions, 100,000-case properties, wire identity."""
from decimal import Decimal
import random
import unittest

from oms.oms_files.hyperliquid_order_terms import (
    CanonicalOrder, OrderRejection, OrderTermsError, canonical_price, canonical_size, canonicalize, cloid_for,
    is_valid_price, maker_only_order_action, price_quantum, verify_order_action, wire_decimal,
)

D = Decimal
CLOID = cloid_for('mainnet|0xaccount|0xsigner|@107|session-1', 'stark-00000001')


def order(side='BID', price='77.5', size='1.5', cloid=CLOID):
    return CanonicalOrder(10107, side, D(price), D(size), 2, cloid)


class OfficialRuleTests(unittest.TestCase):
    def test_documented_examples(self):
        self.assertTrue(is_valid_price('1234.5', 0))
        self.assertFalse(is_valid_price('1234.56', 0))        # six significant figures
        self.assertTrue(is_valid_price('123456', 5))          # integers always valid
        self.assertFalse(is_valid_price('12345.6', 0))
        self.assertTrue(is_valid_price('0.0001234', 0))       # spot: 8 - szDecimals decimals
        self.assertTrue(is_valid_price('0.0001234', 1))
        self.assertFalse(is_valid_price('0.0001234', 2))
        self.assertEqual(canonical_size('1.0019', 3), D('1.001'))

    def test_audit_reproductions_are_never_rounded_up_or_made_more_aggressive(self):
        # CCXT 4.5.78 turns 0.0016 into 0.002 (+25%) and BID 12.34567 into 12.346 (more aggressive).
        self.assertEqual(canonical_size('0.0016', 3), D('0.001'))
        self.assertEqual(canonical_price('12.34567', 'BID', 0), D('12.345'))
        self.assertEqual(canonical_price('12.34567', 'ASK', 0), D('12.346'))

    def test_decade_boundaries(self):
        self.assertEqual(canonical_price('9.99996', 'ASK', 0), D('10'))
        self.assertEqual(canonical_price('99999.7', 'BID', 0), D('99999'))
        self.assertEqual(canonical_price('99999.7', 'ASK', 0), D('100000'))
        self.assertEqual(canonical_price('10.00004', 'BID', 0), D('10'))
        self.assertIsNone(canonical_price('0.000000004', 'BID', 0))  # below the 1e-8 grid: no passive bid exists
        self.assertEqual(price_quantum('123456.7', 0), D(1))


class PropertyTests(unittest.TestCase):
    def test_100000_random_intents(self):
        rng = random.Random(20261019)
        for _ in range(100_000):
            sz = rng.randint(0, 8)
            intent = D(repr(10 ** rng.uniform(-7, 8)))
            side = rng.choice(('BID', 'ASK'))
            price = canonical_price(intent, side, sz)
            if price is None:
                self.assertEqual(side, 'BID')
                continue
            self.assertTrue(is_valid_price(price, sz))
            self.assertEqual(canonical_price(price, side, sz), price)                 # idempotent
            if side == 'BID':
                self.assertLessEqual(price, intent)
                self.assertGreater(price + price_quantum(price, sz), intent)          # nearest valid below
            else:
                self.assertGreaterEqual(price, intent)
                below = price - price_quantum(price*D('0.9999999'), sz)
                self.assertTrue(below < intent or below <= 0 or not is_valid_price(below, sz))
            text = wire_decimal(price)
            self.assertEqual(D(text), price)
            self.assertNotIn('E', text)
            self.assertFalse('.' in text and text.endswith('0'))
            quantity = D(repr(10 ** rng.uniform(-9, 6)))
            size = canonical_size(quantity, sz)
            self.assertLessEqual(size, quantity)
            self.assertGreater(size + D(1).scaleb(-sz), quantity)


class CanonicalizeTests(unittest.TestCase):
    def test_reasons_and_passivity_at_the_decision_bbo(self):
        common = dict(asset_id=10107, sz_decimals=2, best_bid=77.9, best_ask=78.1, cloid=CLOID)
        made = canonicalize(side='BID', intent_price=77.856789, intent_quantity=1.239, **common)
        self.assertEqual((made.price, made.size), (D('77.856'), D('1.23')))
        self.assertLessEqual(made.notional, D('77.856789')*D('1.239'))
        self.assertEqual(canonicalize(side='BID', intent_price=78.2, intent_quantity=1, **common),
                         OrderRejection('BID', 'WOULD_CROSS_AT_DECISION'))
        self.assertEqual(canonicalize(side='ASK', intent_price=77.9, intent_quantity=1, **common),
                         OrderRejection('ASK', 'WOULD_CROSS_AT_DECISION'))
        self.assertEqual(canonicalize(side='BID', intent_price=77, intent_quantity=0.004, **common),
                         OrderRejection('BID', 'SIZE_BELOW_LOT'))
        self.assertEqual(canonicalize(side='BID', intent_price=77, intent_quantity=0.12, **common),
                         OrderRejection('BID', 'BELOW_MIN_NOTIONAL'))  # 9.24 < 10 quote
        bad = dict(common, best_bid=78.1, best_ask=78.1)
        self.assertEqual(canonicalize(side='BID', intent_price=77, intent_quantity=1, **bad),
                         OrderRejection('BID', 'DECISION_BBO_INVALID'))
        for value in (True, None, 'x', float('nan'), float('inf'), -1, 0):
            with self.assertRaises((OrderTermsError, ArithmeticError)):
                canonicalize(side='BID', intent_price=value, intent_quantity=1, **common)

    def test_canonical_order_refuses_off_grid_terms(self):
        for kwargs in (dict(price='77.5555'), dict(size='1.555'), dict(price='5', size='1.5')):
            with self.assertRaises(OrderTermsError):
                order(**kwargs)
        with self.assertRaisesRegex(OrderTermsError, 'cloid'):
            CanonicalOrder(10107, 'BID', D('77.5'), D('1.5'), 2, 'stark-1')


class WireTests(unittest.TestCase):
    def test_wire_is_exactly_the_approved_alo_terms(self):
        approved = [order(), order('ASK', '78.5', '2', cloid_for('ns', 'stark-00000002'))]
        action = maker_only_order_action(approved)
        self.assertEqual(action['orders'][0], {'a': 10107, 'b': True, 'p': '77.5', 's': '1.5', 'r': False,
                                               't': {'limit': {'tif': 'Alo'}}, 'c': CLOID})
        self.assertTrue(verify_order_action(action, approved))

    def test_any_difference_is_refused_never_repaired(self):
        approved = [order()]
        mutations = (
            lambda a: a['orders'][0].update(p='77.6'),                      # more aggressive bid
            lambda a: a['orders'][0].update(s='2'),                         # larger size
            lambda a: a['orders'][0].update(t={'limit': {'tif': 'Gtc'}}),   # CCXT: postOnly + timeInForce=Gtc
            lambda a: a['orders'][0].update(t={'limit': {'tif': 'Ioc'}}),
            lambda a: a['orders'][0].update(r=True),
            lambda a: a['orders'][0].update(c=cloid_for('other', 'stark-00000001')),
            lambda a: a.update(grouping='normalTpsl'),
            lambda a: a.__setitem__('builder', {'b': '0x0', 'f': 0}),       # implicit builder fee
            lambda a: a['orders'].append(dict(a['orders'][0])),
            lambda a: a['orders'].__setitem__(0, dict(reversed(list(a['orders'][0].items())))),
        )
        for mutate in mutations:
            action = maker_only_order_action(approved)
            mutate(action)
            with self.assertRaises(OrderTermsError):
                verify_order_action(action, approved)

    def test_cloid_is_stable_scoped_and_128_bit(self):
        self.assertEqual(CLOID, cloid_for('mainnet|0xaccount|0xsigner|@107|session-1', 'stark-00000001'))
        self.assertNotEqual(CLOID, cloid_for('testnet|0xaccount|0xsigner|@107|session-1', 'stark-00000001'))
        self.assertRegex(CLOID, r'0x[0-9a-f]{32}\Z')
        with self.assertRaises(OrderTermsError):
            maker_only_order_action([order(), order()])  # same cloid twice


if __name__ == '__main__':
    unittest.main()
