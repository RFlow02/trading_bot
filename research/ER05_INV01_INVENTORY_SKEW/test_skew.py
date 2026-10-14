"""ER05-INV-01: the existing inventory skew, its geometry and the unchanged owner invariants."""
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import unittest

from market_data.market_files.market_state import MarketState
from quote_engine.quote_files.inventory import (
    ExecutableCapacity, InventoryConfig, InventoryState, calculate_base_ratio,
    calculate_inventory_adjusted_k, calculate_inventory_skew,
)
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig, calculate_level_distance, generate_quotes
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.runner import catalog_protocol_sha

HERE = Path(__file__).parent
PROTOCOL = json.loads((HERE / 'PROTOCOL.json').read_text(encoding='utf-8'))
PARENT = HERE.parent / 'ER05_E3B4_ECONOMIC_DIAGNOSTICS' / 'PROTOCOL.json'
QUOTE = QuoteConfig(**PROTOCOL['policy']['quote'])
SKEW0 = InventoryConfig(**dict(PROTOCOL['policy']['inventory'], k_skew_strength=0.0))
SKEW = InventoryConfig(**PROTOCOL['policy']['inventory'])
FIXTURES = json.loads((HERE / 'fixtures' / 'e3b4_decisions.json').read_text(encoding='utf-8'))['decisions']


def quote(fixture, inventory_config, *, base=None, quote_qty=None):
    inv = fixture['total_inventory']
    inventory = InventoryState(inv['symbol'], inv['base_quantity'] if base is None else base,
                               inv['quote_quantity'] if quote_qty is None else quote_qty)
    capacity = fixture['executable_capacity']
    capacity = ExecutableCapacity(capacity['symbol'], min(capacity['bid_notional'], inventory.quote_quantity),
                                  min(capacity['ask_base_quantity'], inventory.base_quantity))
    return generate_quotes(MarketState(**fixture['market']), QUOTE,
                           InstrumentConstraints(fixture['tick'], fixture['min_notional']),
                           inventory=inventory, inventory_config=inventory_config, executable_capacity=capacity)


def as_dict(decision):
    return dict(should_quote=decision.should_quote, reason=decision.reason,
                bids=[(l.level, l.price, l.notional) for l in decision.bids],
                asks=[(l.level, l.price, l.notional) for l in decision.asks])


def recorded(fixture):
    q = fixture['quote_decision']
    return dict(should_quote=q['should_quote'], reason=q['reason'],
                bids=[(l['level'], l['price'], l['notional']) for l in q['bids']],
                asks=[(l['level'], l['price'], l['notional']) for l in q['asks']])


def touch_distance_bps(decision, market, side):
    levels = decision.bids if side == 'BID' else decision.asks
    if not levels:
        return None
    mid = (market['best_bid'] + market['best_ask']) / 2
    touch = market['best_bid'] if side == 'BID' else market['best_ask']
    best = levels[0].price
    return (touch - best if side == 'BID' else best - touch) / mid * 10000


class SkewGeometryTests(unittest.TestCase):
    def test_protocol_changes_only_the_skew_strength(self):
        self.assertEqual(PROTOCOL['policy']['inventory']['k_skew_strength'], 0.3)
        parent = json.loads(PARENT.read_text(encoding='utf-8'))
        self.assertEqual(parent['policy']['inventory']['k_skew_strength'], 0.0)
        self.assertEqual(catalog_protocol_sha(PROTOCOL, 'irrelevant', PARENT), PROTOCOL['derived_from']['protocol_sha256'])
        undeclared = json.loads(json.dumps(PROTOCOL))
        undeclared['policy']['quote']['bid_k'] = 1.0
        with self.assertRaisesRegex(ValueError, 'undeclared'):
            catalog_protocol_sha(undeclared, 'x', PARENT)
        wrong = json.loads(json.dumps(PROTOCOL))
        wrong['derived_from']['protocol_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'hash'):
            catalog_protocol_sha(wrong, 'x', PARENT)
        with self.assertRaisesRegex(ValueError, 'requires'):
            catalog_protocol_sha(PROTOCOL, 'x', None)
        self.assertEqual(catalog_protocol_sha(parent, 'own', None), 'own')

    def test_skew_zero_reproduces_the_frozen_e3b4_quotes(self):
        self.assertEqual(len(FIXTURES), 8)
        for fixture in FIXTURES:
            with self.subTest(fixture['source']):
                self.assertEqual(as_dict(quote(fixture, SKEW0)), recorded(fixture))

    def test_skew_follows_existing_formulas(self):
        self.assertEqual(calculate_inventory_adjusted_k(2.0, 2.0, -1.0, 0.3), (2.0 * 0.7, 2.0 * 1.3))
        self.assertEqual(calculate_inventory_adjusted_k(2.0, 2.0, 0.8, 0.3), (2.0 * 1.24, 2.0 * 0.76))
        self.assertEqual(calculate_inventory_skew(0.0, 0.5), -1.0)
        self.assertAlmostEqual(calculate_inventory_skew(0.9, 0.5), 0.8)
        for fixture in FIXTURES:
            with self.subTest(fixture['source']):
                inv = fixture['total_inventory']
                mid = (fixture['market']['best_bid'] + fixture['market']['best_ask']) / 2
                ratio = calculate_base_ratio(InventoryState(inv['symbol'], inv['base_quantity'], inv['quote_quantity']), mid)
                bid_k, ask_k = calculate_inventory_adjusted_k(2.0, 2.0, calculate_inventory_skew(ratio, 0.5), 0.3)
                half = (fixture['market']['best_ask'] - fixture['market']['best_bid']) / mid * 10000 / 2
                skewed = quote(fixture, SKEW)
                tick = Decimal(str(fixture['tick']))
                for level in skewed.bids:
                    theory = mid * (1 - calculate_level_distance(level.level, bid_k, 2.0, half) / 10000)
                    # BID is floored on the tick grid: within one tick below the theoretical price.
                    self.assertTrue(Decimal(str(theory)) - tick <= Decimal(str(level.price)) <= Decimal(str(theory)) + tick / 10**6)
                for level in skewed.asks:
                    theory = mid * (1 + calculate_level_distance(level.level, ask_k, 2.0, half) / 10000)
                    self.assertTrue(Decimal(str(theory)) - tick / 10**6 <= Decimal(str(level.price)) <= Decimal(str(theory)) + tick)

    def test_zero_base_makes_the_bid_more_aggressive_and_no_ask_exists(self):
        for fixture in FIXTURES:
            with self.subTest(fixture['source']):
                plain, skewed = quote(fixture, SKEW0, base=0.0, quote_qty=1000.0), quote(fixture, SKEW, base=0.0, quote_qty=1000.0)
                self.assertEqual((plain.asks, skewed.asks), ((), ()))
                d0, d1 = touch_distance_bps(plain, fixture['market'], 'BID'), touch_distance_bps(skewed, fixture['market'], 'BID')
                self.assertLessEqual(d1, d0)
                self.assertGreaterEqual(d1, 0)        # still at or behind the touch, never inside the spread
                self.assertGreaterEqual(skewed.bids[0].price, plain.bids[0].price)

    def test_high_base_moves_bid_away_and_ask_closer(self):
        fixture = next(f for f in FIXTURES if f['source'].endswith('APR decision #7100'))
        mid = (fixture['market']['best_bid'] + fixture['market']['best_ask']) / 2
        base = 0.85 * 1000 / mid                      # ratio about 0.85 of a 1000 USDT portfolio
        plain, skewed = quote(fixture, SKEW0, base=base, quote_qty=150.0), quote(fixture, SKEW, base=base, quote_qty=150.0)
        self.assertTrue(plain.bids and skewed.bids and plain.asks and skewed.asks)
        self.assertLessEqual(skewed.bids[0].price, plain.bids[0].price)
        self.assertLessEqual(skewed.asks[0].price, plain.asks[0].price)
        self.assertLess(touch_distance_bps(skewed, fixture['market'], 'ASK'), touch_distance_bps(plain, fixture['market'], 'ASK'))

    def test_tick_grid_minimum_notional_and_ratio_limit_hold_under_skew(self):
        for fixture in FIXTURES:
            for base, quote_qty in ((None, None), (0.0, 1000.0)):
                with self.subTest(fixture['source'], base=base):
                    decision = quote(fixture, SKEW, base=base, quote_qty=quote_qty)
                    tick = Decimal(str(fixture['tick']))
                    for level in decision.bids + decision.asks:
                        self.assertEqual(Decimal(str(level.price)) % tick, 0)
                        self.assertGreaterEqual(level.notional, fixture['min_notional'])
                        self.assertLess(level.price, fixture['market']['best_ask']) if level.side == 'BID' else \
                            self.assertGreater(level.price, fixture['market']['best_bid'])
        fixture = FIXTURES[2]
        mid = (fixture['market']['best_bid'] + fixture['market']['best_ask']) / 2
        at_max = quote(fixture, SKEW, base=0.95 * 1000 / mid, quote_qty=50.0)
        self.assertEqual(at_max.bids, ())             # max_base_ratio still disables BIDs


class SkewClosedLoopTests(unittest.TestCase):
    def test_guard_funding_and_maker_path_unchanged_with_skew(self):
        from research.ER05_B_MULTIBAND_QUALIFICATION import scenario as b
        from integration.integration_files.paper_closed_loop import run_paper_closed_loop_step
        from risk.risk_files.risk_models import ControlInputs
        for config, tight in ((SKEW, False), (SKEW, True)):
            with self.subTest(tight=tight):
                rt = b.runtime(); b.seed(rt)
                rt['inventory'] = replace(config, max_base_ratio=.2, target_base_ratio=.1) if tight else config
                result = run_paper_closed_loop_step(market_state=b.market(1000), accounting_state=rt['accounting'],
                    processed_fill_ids=frozenset(), order_store=rt['store'], fee_schedule=rt['fees'], quote_config=rt['quotes'],
                    instrument_constraints=rt['constraints'], execution_constraints=rt['execution'], inventory_config=rt['inventory'],
                    id_generator=rt['generator'], audit_trail=rt['audit'], paper_exchange=rt['paper'], latency_config=rt['latency'],
                    local_time_guard=rt['guard'], decision_id='skew', decision_processed_at_ms=4000, feedback_processed_at_ms=4020,
                    target_exchange_ms=1020, risk_session=rt['session'], risk_control=ControlInputs(False))
                placed = [p.order for p in result.decision_result.oms_result.prepared_commands]
                self.assertTrue(placed and all(o.side == 'BID' for o in placed))
                reserved = sum(Decimal(str(o.original_quantity)) * Decimal(str(o.price)) * (1 + rt['fees'].maker_rate) for o in placed)
                self.assertLessEqual(reserved, rt['accounting'].quote_quantity)
                if tight:
                    self.assertIsNotNone(result.decision_result.oms_result.projected_inventory)
                    self.assertLess(sum(o.original_quantity for o in placed), sum(o.quantity for o in result.decision_result.desired_orders.orders))
                b.check_capital(dict(rt, accounting=result.feedback_result.accounting_state))


if __name__ == '__main__':
    unittest.main()


class DecisionRuleTests(unittest.TestCase):
    def test_buckets_and_preregistered_decision_rules(self):
        from fractions import Fraction as Fr
        from research.ER05_INV01_INVENTORY_SKEW.analyze import bucket, decide
        self.assertEqual([bucket(Fr(x, 100)) for x in (0, 24, 25, 75, 90, 100)],
                         ['ENTRY', 'ENTRY', 'BALANCED', 'EXCESS', 'EXCESS', 'EXCESS'])
        good = dict(A_accumulation_improved=True, R_drawdown_improved=True, E_pnl_not_worse=True, F_no_new_failure=True)
        bad_a = dict(good, A_accumulation_improved=False)
        bad_er = dict(good, E_pnl_not_worse=False, R_drawdown_improved=False)
        self.assertEqual(decide(dict(APR=good, PAID=good), True), 'PROMISING')
        self.assertEqual(decide(dict(APR=bad_a, PAID=bad_a), True), 'NOT_PROMISING')
        self.assertEqual(decide(dict(APR=bad_er, PAID=bad_er), True), 'NOT_PROMISING')
        self.assertEqual(decide(dict(APR=good, PAID=bad_a), True), 'MIXED')
        self.assertEqual(decide(dict(APR=good, PAID=dict(good, F_no_new_failure=False)), True), 'MIXED')
        self.assertEqual(decide(dict(APR=good, PAID=good), False), 'NOT_EVALUABLE')
