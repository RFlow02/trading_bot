"""Rule matrix: separate runner-visible tests for each applicable outcome."""

from dataclasses import replace
from decimal import Decimal
import unittest

from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import AgeReading, HealthSignal, HealthState, RiskAction, RuleStatus, SIDES, UnavailablePolicy
from risk.risk_files.risk_rules import RULE_CATALOGUE
from risk.risk_tests.helpers import A, D, U, changed, config, inputs, result

# Literal examples independent of evaluator internals; manual/clock inputs cannot be unavailable.
CASES = (
    ('MAX_INVENTORY_EXCEEDED', 'max_inventory', changed('position', base_quantity=A(D('4'))), changed('position', mark_price=U('NO_VALID_MARK'))),
    ('MIN_INVENTORY_BREACHED', 'min_inventory', changed('position', base_quantity=A(D('.5'))), changed('position', mark_price=U('NO_VALID_MARK'))),
    ('MAX_ORDER_NOTIONAL_EXCEEDED', 'max_order_notional', changed('orders', max_proposed_order_notional_by_side=A({'BID': D('11'), 'ASK': D('5')})), changed('orders', max_proposed_order_notional_by_side=U('QUOTE_UNAVAILABLE'))),
    ('MAX_ACTIVE_ORDERS_EXCEEDED', 'max_active_orders', changed('orders', active_order_count=A(5)), changed('orders', active_order_count=U('SOURCE_ERROR'))),
    ('CAPITAL_LIMIT', 'capital_limit', changed('orders', active_notional_by_side=A({'BID': D('51'), 'ASK': D('20')})), changed('orders', active_notional_by_side=U('SOURCE_ERROR'))),
    ('REJECT_BURST', 'reject_burst', changed('orders', recent_reject_timestamps_ms=A((900, 950, 1000))), changed('orders', recent_reject_timestamps_ms=U('SOURCE_ERROR'))),
    ('PENDING_NEW_TIMEOUT', 'pending_new_timeout', changed('orders', oldest_pending_new_age_ms=AgeReading.available(101)), changed('orders', oldest_pending_new_age_ms=AgeReading.unavailable('SOURCE_ERROR'))),
    ('CANCEL_PENDING_TIMEOUT', 'cancel_pending_timeout', changed('orders', oldest_cancel_pending_age_ms=AgeReading.available(101)), changed('orders', oldest_cancel_pending_age_ms=AgeReading.unavailable('NO_CANCEL_PROVENANCE'))),
    ('SESSION_REALIZED_LOSS_LIMIT', 'session_realized_loss', changed('session', realized_pnl=A(D('-5.01'))), changed('session', realized_pnl=U('SOURCE_ERROR'))),
    ('SESSION_DRAWDOWN_LIMIT', 'session_drawdown', changed('session', equity_quote=A(D('94.99'))), changed('session', baseline_equity_quote=U('NO_VALID_MARK'))),
    ('MANUAL_KILL_SWITCH', 'manual_kill_switch', changed('control', manual_kill_switch=True), None),
    ('INVALID_BOOK', 'invalid_book', changed('market', book_valid=A(False)), changed('market', book_valid=U('NOT_YET_OBSERVED'))),
    ('STALE_TICKER', 'stale_ticker', changed('market', ticker_age_ms=A(101)), changed('market', ticker_age_ms=U('CLOCK_REGRESSION'))),
    ('STALE_DEPTH', 'stale_depth', changed('market', depth_age_ms=A(101)), changed('market', depth_age_ms=U('NOT_YET_OBSERVED'))),
    ('STALE_VOLATILITY', 'stale_volatility', changed('market', volatility_age_ms=A(101)), changed('market', volatility_age_ms=U('NOT_YET_OBSERVED'))),
    ('STALE_TRADES', 'stale_trades', changed('market', trade_age_ms=A(101)), changed('market', trade_age_ms=U('NOT_YET_OBSERVED'))),
    ('CLOCK_REGRESSION', 'clock_regression', replace(inputs(), evaluated_at_ms=900, latch=replace(inputs().latch, last_evaluated_at_ms=950)), None),
    ('STREAM_FAILURE', 'stream_failure', changed('health', stream_health=HealthSignal(HealthState.BAD, 'SOURCE_ERROR')), changed('health', stream_health=HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED'))),
    ('RECONCILIATION_MISMATCH', 'reconciliation_mismatch', changed('health', reconciliation=HealthSignal(HealthState.BAD, 'SOURCE_ERROR')), changed('health', reconciliation=HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED'))),
    ('EXCHANGE_CLOCK_ANOMALY', 'exchange_clock_anomaly', changed('health', exchange_clock_skew=HealthSignal(HealthState.BAD, 'SOURCE_ERROR')), changed('health', exchange_clock_skew=HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED'))),
    ('ABNORMAL_SPREAD', 'abnormal_spread', changed('market', spread_bps=A(D('20.01'))), changed('market', spread_bps=U('SOURCE_ERROR'))),
    ('ABNORMAL_VOLATILITY', 'abnormal_volatility', changed('market', volatility_bps=A(D('20.01'))), changed('market', volatility_bps=U('SOURCE_ERROR'))),
)

FAIL_ACTIONS = (RiskAction.DEGRADE, RiskAction.DEGRADE, RiskAction.DEGRADE, RiskAction.VETO_NEW_ORDERS,
    RiskAction.DEGRADE, RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS,
    RiskAction.HARD_STOP, RiskAction.HARD_STOP, RiskAction.HARD_STOP, RiskAction.VETO_NEW_ORDERS,
    RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS, RiskAction.ALLOW,
    RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS, RiskAction.HARD_STOP,
    RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS)


class RuleMatrixTests(unittest.TestCase):
    pass


def matrix_test(index, outcome):
    code, name, failed, missing = CASES[index]

    def check(self):
        cfg = config()
        enabled = outcome is not RuleStatus.DISABLED
        if name == 'manual_kill_switch' and not enabled:
            # This previously reachable disabled fixture is now forbidden by the v1 config contract.
            with self.assertRaisesRegex(ValueError, 'manual_kill_switch'):
                replace(cfg, manual_kill_switch=replace(cfg.manual_kill_switch, enabled=False))
            return
        cfg = replace(cfg, **{name: replace(getattr(cfg, name), enabled=enabled)})
        value = inputs() if outcome is RuleStatus.PASS else missing if outcome is RuleStatus.NOT_EVALUABLE else failed
        decision = evaluate_risk(value, cfg)
        selected = result(decision, code)
        self.assertEqual(tuple(r.rule_code for r in decision.evaluation), RULE_CATALOGUE)
        self.assertEqual(selected.status, outcome)
        if outcome is RuleStatus.FAIL:
            self.assertEqual(selected.action, FAIL_ACTIONS[index])
            self.assertEqual(selected.reason_code, None if index == 15 else code)
            self.assertIsNone(selected.unavailable_signal)
        elif outcome is RuleStatus.NOT_EVALUABLE:
            self.assertIsNotNone(selected.unavailable_signal)
            self.assertTrue(selected.unavailable_causes)
            self.assertFalse(selected.cancel_resting)
        else:
            self.assertEqual(selected.action, RiskAction.ALLOW)
            self.assertFalse(selected.blocked_sides)
            self.assertIsNone(selected.reason_code)
            self.assertIsNone(selected.unavailable_signal)
            self.assertFalse(selected.cancel_resting)
    return check


for case_index, case in enumerate(CASES):
    for status in RuleStatus:
        if status is RuleStatus.NOT_EVALUABLE and case[3] is None:
            continue
        setattr(RuleMatrixTests, f'test_{case[0].lower()}_{status.name.lower()}', matrix_test(case_index, status))


class RuleBoundaryTests(unittest.TestCase):
    def test_inventory_notional_equality_and_ratio_equality(self):
        cfg = config()
        value = changed('position', base_quantity=A(D('3')), quote_quantity=A(D('70')))
        self.assertEqual(result(evaluate_risk(value, cfg), 'MAX_INVENTORY_EXCEEDED').status, RuleStatus.PASS)
        cfg = replace(cfg, max_inventory=replace(cfg.max_inventory, hard_max_base_ratio=D('.3')))
        self.assertEqual(result(evaluate_risk(value, cfg), 'MAX_INVENTORY_EXCEEDED').status, RuleStatus.PASS)

    def test_inventory_ratio_breach_independent_of_notional(self):
        value = changed('position', quote_quantity=A(D('0')))
        decision = evaluate_risk(value, config())
        self.assertEqual(result(decision, 'MAX_INVENTORY_EXCEEDED').status, RuleStatus.FAIL)

    def test_min_inventory_ratio_equality(self):
        value = changed('position', base_quantity=A(D('1')), quote_quantity=A(D('90')))
        self.assertEqual(result(evaluate_risk(value, config()), 'MIN_INVENTORY_BREACHED').status, RuleStatus.PASS)

    def test_scalar_threshold_equalities(self):
        for group, field, value, code in (
            ('orders', 'active_order_count', A(4), 'MAX_ACTIVE_ORDERS_EXCEEDED'),
            ('orders', 'oldest_pending_new_age_ms', AgeReading.available(100), 'PENDING_NEW_TIMEOUT'),
            ('orders', 'oldest_cancel_pending_age_ms', AgeReading.available(100), 'CANCEL_PENDING_TIMEOUT'),
            ('session', 'realized_pnl', A(D('-5')), 'SESSION_REALIZED_LOSS_LIMIT'),
            ('session', 'equity_quote', A(D('95')), 'SESSION_DRAWDOWN_LIMIT'),
            ('market', 'spread_bps', A(D('20')), 'ABNORMAL_SPREAD'),
            ('market', 'volatility_bps', A(D('20')), 'ABNORMAL_VOLATILITY'),
        ):
            with self.subTest(code=code):
                cfg = config()
                cfg = replace(cfg, abnormal_spread=replace(cfg.abnormal_spread, enabled=True),
                              abnormal_volatility=replace(cfg.abnormal_volatility, enabled=True))
                self.assertEqual(result(evaluate_risk(changed(group, **{field: value}), cfg), code).status, RuleStatus.PASS)

    def test_side_notional_equalities(self):
        for field, code, amount in (('active_notional_by_side', 'CAPITAL_LIMIT', D('50')),
                                    ('max_proposed_order_notional_by_side', 'MAX_ORDER_NOTIONAL_EXCEEDED', D('10'))):
            value = changed('orders', **{field: A({'BID': amount, 'ASK': amount})})
            self.assertEqual(result(evaluate_risk(value, config()), code).status, RuleStatus.PASS)

    def test_reject_window_is_inclusive_and_count_equality_fails(self):
        value = changed('orders', recent_reject_timestamps_ms=A((899, 900, 950, 1000)))
        self.assertEqual(result(evaluate_risk(value, config()), 'REJECT_BURST').status, RuleStatus.FAIL)
        value = changed('orders', recent_reject_timestamps_ms=A((899, 900, 950)))
        self.assertEqual(result(evaluate_risk(value, config()), 'REJECT_BURST').status, RuleStatus.PASS)

    def test_stale_equalities(self):
        for field, code in (('ticker_age_ms', 'STALE_TICKER'), ('depth_age_ms', 'STALE_DEPTH'),
                            ('trade_age_ms', 'STALE_TRADES'), ('volatility_age_ms', 'STALE_VOLATILITY')):
            self.assertEqual(result(evaluate_risk(changed('market', **{field: A(100)}), config()), code).status, RuleStatus.PASS)

    def test_pending_none_zero_and_unavailable_are_distinct(self):
        for field, code in (('oldest_pending_new_age_ms', 'PENDING_NEW_TIMEOUT'), ('oldest_cancel_pending_age_ms', 'CANCEL_PENDING_TIMEOUT')):
            for reading, status in ((AgeReading.available(None), RuleStatus.PASS), (AgeReading.available(0), RuleStatus.PASS),
                                    (AgeReading.unavailable('SOURCE_ERROR'), RuleStatus.NOT_EVALUABLE)):
                decision = evaluate_risk(changed('orders', **{field: reading}), config())
                self.assertEqual(result(decision, code).status, status)

    def test_missing_inventory_is_not_zero(self):
        for field in ('base_quantity', 'quote_quantity', 'mark_price'):
            decision = evaluate_risk(changed('position', **{field: U('SOURCE_ERROR')}), config())
            for code in ('MAX_INVENTORY_EXCEEDED', 'MIN_INVENTORY_BREACHED'):
                self.assertEqual(result(decision, code).status, RuleStatus.NOT_EVALUABLE)

    def test_unavailable_policy_actions_are_explicit(self):
        value = changed('position', mark_price=U('NO_VALID_MARK'))
        for policy, action, sides in ((UnavailablePolicy.RECORD_ONLY, RiskAction.ALLOW, frozenset()),
                                     (UnavailablePolicy.DEGRADE, RiskAction.DEGRADE, frozenset(('BID',))),
                                     (UnavailablePolicy.VETO_NEW_ORDERS, RiskAction.VETO_NEW_ORDERS, SIDES),
                                     (UnavailablePolicy.HARD_STOP, RiskAction.HARD_STOP, SIDES)):
            cfg = config()
            cfg = replace(cfg, max_inventory=replace(cfg.max_inventory, unavailable_policy=policy),
                          min_inventory=replace(cfg.min_inventory, enabled=False))
            decision = evaluate_risk(value, cfg)
            self.assertEqual(decision.action, action)
            self.assertEqual(decision.blocked_sides, sides)

    def test_realized_loss_is_relative_to_session_baseline(self):
        value = changed('session', baseline_realized_pnl=D('-100'), realized_pnl=A(D('-105')))
        self.assertEqual(result(evaluate_risk(value, config()), 'SESSION_REALIZED_LOSS_LIMIT').status, RuleStatus.PASS)
        value = replace(value, session=replace(value.session, realized_pnl=A(D('-105.01'))))
        self.assertEqual(result(evaluate_risk(value, config()), 'SESSION_REALIZED_LOSS_LIMIT').status, RuleStatus.FAIL)

    def test_both_sides_of_order_and_capital_rules_normalize_to_veto(self):
        for field, code, amount in (('active_notional_by_side', 'CAPITAL_LIMIT', D('51')),
                                    ('max_proposed_order_notional_by_side', 'MAX_ORDER_NOTIONAL_EXCEEDED', D('11'))):
            decision = evaluate_risk(changed('orders', **{field: A({'BID': amount, 'ASK': amount})}), config())
            self.assertEqual(result(decision, code).action, RiskAction.VETO_NEW_ORDERS)
            self.assertEqual(decision.blocked_sides, SIDES)

    def test_quote_unavailable_does_not_prevent_manual_cancel_all(self):
        value = changed('orders', max_proposed_order_notional_by_side=U('QUOTE_UNAVAILABLE'))
        value = replace(value, control=replace(value.control, manual_kill_switch=True))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertTrue(decision.cancel_all)
        self.assertEqual(result(decision, 'MAX_ORDER_NOTIONAL_EXCEEDED').status, RuleStatus.NOT_EVALUABLE)

    def test_all_zero_inventory_is_not_a_fabricated_ratio(self):
        value = changed('position', base_quantity=A(D('0')), quote_quantity=A(D('0')))
        decision = evaluate_risk(value, config())
        self.assertEqual(result(decision, 'MIN_INVENTORY_BREACHED').status, RuleStatus.NOT_EVALUABLE)
        self.assertEqual(result(decision, 'MIN_INVENTORY_BREACHED').unavailable_causes, ('NO_VALID_EQUITY',))
