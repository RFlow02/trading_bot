"""Precedence, deterministic reasons, observability pull and hard-stop protocol."""

from dataclasses import replace
from decimal import localcontext, ROUND_UP
import unittest

from risk.risk_files.risk_engine import evaluate_risk, synthesize_error_decision
from risk.risk_files.risk_models import (
    AgeReading, HealthSignal, HealthState, LatchPhase, RiskAction, RuleStatus, SIDES, UnavailablePolicy,
)
from risk.risk_files.risk_rules import REASON_CATALOGUE, RULE_CATALOGUE
from risk.risk_tests.helpers import A, D, U, changed, config, inputs, latched, result


class AggregationTests(unittest.TestCase):
    def test_zero_reject_window_only_counts_current_timestamp(self):
        cfg = config()
        cfg = replace(cfg, reject_burst=replace(cfg.reject_burst, reject_burst_count=1, reject_window_ms=0))
        for timestamps, status in (((), RuleStatus.PASS), ((999,), RuleStatus.PASS), ((1000,), RuleStatus.FAIL)):
            with self.subTest(timestamps=timestamps):
                decision = evaluate_risk(changed('orders', recent_reject_timestamps_ms=A(timestamps)), cfg)
                self.assertEqual(result(decision, 'REJECT_BURST').status, status)

    def test_manual_hard_stop_and_observability_pull_can_coexist(self):
        value = changed('control', manual_kill_switch=True)
        value = replace(value, market=replace(value.market, book_valid=A(False)))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertTrue(decision.cancel_all)
        self.assertTrue(decision.cancel_resting)

    def test_allow_has_no_reasons_no_sides_or_cancel(self):
        decision = evaluate_risk(inputs(), config())
        self.assertEqual(decision.action, RiskAction.ALLOW)
        self.assertEqual(decision.blocked_sides, frozenset())
        self.assertEqual(decision.reason_codes, ())
        self.assertIsNone(decision.primary_reason)
        self.assertFalse(decision.cancel_all or decision.cancel_resting)

    def test_bid_degrade(self):
        decision = evaluate_risk(changed('position', base_quantity=A(D('4'))), config())
        self.assertEqual(decision.action, RiskAction.DEGRADE)
        self.assertEqual(decision.blocked_sides, frozenset(('BID',)))

    def test_ask_degrade(self):
        decision = evaluate_risk(changed('position', base_quantity=A(D('.5'))), config())
        self.assertEqual(decision.action, RiskAction.DEGRADE)
        self.assertEqual(decision.blocked_sides, frozenset(('ASK',)))

    def test_independent_bid_ask_degrades_become_veto(self):
        value = changed('orders', max_proposed_order_notional_by_side=A({'BID': D('11'), 'ASK': D('0')}),
                        active_notional_by_side=A({'BID': D('0'), 'ASK': D('51')}))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertEqual(decision.blocked_sides, SIDES)
        self.assertEqual(decision.reason_codes, ('MAX_ORDER_NOTIONAL_EXCEEDED', 'CAPITAL_LIMIT'))

    def test_veto_dominates_degrade_and_reasons_sort_by_severity(self):
        value = changed('orders', active_order_count=A(5),
                        max_proposed_order_notional_by_side=A({'BID': D('11'), 'ASK': D('0')}))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertEqual(decision.reason_codes, ('MAX_ACTIVE_ORDERS_EXCEEDED', 'MAX_ORDER_NOTIONAL_EXCEEDED'))
        self.assertEqual(decision.primary_reason, decision.reason_codes[0])

    def test_hard_stop_dominates_veto_and_preserves_every_reason(self):
        value = changed('orders', active_order_count=A(5))
        value = replace(value, session=replace(value.session, realized_pnl=A(D('-6'))))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertEqual(decision.reason_codes,
                         ('HARD_STOP_LATCHED', 'SESSION_REALIZED_LOSS_LIMIT', 'MAX_ACTIVE_ORDERS_EXCEEDED'))
        self.assertEqual(len(decision.evaluation), 22)

    def test_multiple_same_severity_reasons_follow_catalogue(self):
        value = changed('orders', active_order_count=A(5), recent_reject_timestamps_ms=A((900, 950, 1000)))
        value = replace(value, market=replace(value.market, book_valid=A(False), ticker_age_ms=A(201)))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.reason_codes,
                         ('MAX_ACTIVE_ORDERS_EXCEEDED', 'REJECT_BURST', 'INVALID_BOOK', 'STALE_TICKER'))

    def test_record_only_unavailable_visible_without_reason_or_action(self):
        value = changed('health', stream_health=HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED'))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.ALLOW)
        self.assertEqual(decision.reason_codes, ())
        self.assertEqual(decision.unavailable_signals, ('STREAM_HEALTH_UNAVAILABLE',))
        self.assertEqual(result(decision, 'STREAM_FAILURE').status, RuleStatus.NOT_EVALUABLE)

    def test_unavailable_reasons_sorted_and_causes_preserved(self):
        value = changed('position', base_quantity=U('SOURCE_ERROR'), mark_price=U('NO_VALID_MARK'))
        value = replace(value, market=replace(value.market, ticker_age_ms=U('CLOCK_REGRESSION')))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.reason_codes, ('MAX_INVENTORY_UNAVAILABLE', 'MIN_INVENTORY_UNAVAILABLE', 'TICKER_AGE_UNAVAILABLE'))
        self.assertEqual(decision.unavailable_signals, decision.reason_codes)
        self.assertEqual(result(decision, 'MAX_INVENTORY_EXCEEDED').unavailable_causes, ('NO_VALID_MARK', 'SOURCE_ERROR'))

    def test_stale_trades_record_only_failure_never_blocks_or_fakes_unavailable(self):
        decision = evaluate_risk(changed('market', trade_age_ms=A(1000)), config())
        self.assertEqual(decision.action, RiskAction.ALLOW)
        self.assertEqual(decision.reason_codes, ())
        self.assertEqual(decision.unavailable_signals, ())
        self.assertEqual(result(decision, 'STALE_TRADES').status, RuleStatus.FAIL)

    def test_golden_catalogue(self):
        self.assertEqual(REASON_CATALOGUE, (
            'MAX_INVENTORY_EXCEEDED', 'MAX_INVENTORY_UNAVAILABLE',
            'MIN_INVENTORY_BREACHED', 'MIN_INVENTORY_UNAVAILABLE',
            'MAX_ORDER_NOTIONAL_EXCEEDED', 'PROPOSED_ORDER_NOTIONAL_UNAVAILABLE',
            'MAX_ACTIVE_ORDERS_EXCEEDED', 'ACTIVE_ORDER_COUNT_UNAVAILABLE',
            'CAPITAL_LIMIT', 'ACTIVE_NOTIONAL_UNAVAILABLE', 'REJECT_BURST', 'REJECT_HISTORY_UNAVAILABLE',
            'PENDING_NEW_TIMEOUT', 'PENDING_NEW_AGE_UNAVAILABLE', 'CANCEL_PENDING_TIMEOUT', 'CANCEL_PENDING_AGE_UNAVAILABLE',
            'SESSION_REALIZED_LOSS_LIMIT', 'REALIZED_PNL_UNAVAILABLE', 'SESSION_DRAWDOWN_LIMIT', 'SESSION_EQUITY_UNAVAILABLE',
            'MANUAL_KILL_SWITCH', 'INVALID_BOOK', 'BOOK_UNAVAILABLE', 'STALE_TICKER', 'TICKER_AGE_UNAVAILABLE',
            'STALE_DEPTH', 'DEPTH_AGE_UNAVAILABLE', 'STALE_VOLATILITY', 'VOLATILITY_AGE_UNAVAILABLE',
            'STALE_TRADES', 'TRADE_AGE_UNAVAILABLE', 'CLOCK_REGRESSION', 'STREAM_FAILURE', 'STREAM_HEALTH_UNAVAILABLE',
            'RECONCILIATION_MISMATCH', 'RECONCILIATION_UNAVAILABLE', 'EXCHANGE_CLOCK_ANOMALY', 'EXCHANGE_CLOCK_UNAVAILABLE',
            'ABNORMAL_SPREAD', 'SPREAD_UNAVAILABLE', 'ABNORMAL_VOLATILITY', 'VOLATILITY_UNAVAILABLE',
            'RISK_EVALUATION_ERROR', 'HARD_STOP_LATCHED', 'IN_FLIGHT_UNRESOLVED',
        ))

    def test_inputs_and_config_unchanged_and_decision_exactly_repeatable(self):
        value, cfg = inputs(), config()
        before = (repr(value), repr(cfg))
        self.assertEqual(evaluate_risk(value, cfg), evaluate_risk(value, cfg))
        self.assertEqual(before, (repr(value), repr(cfg)))

    def test_risk_does_not_depend_on_ambient_decimal_context(self):
        value = changed('position', base_quantity=A(D('3.00000000000000000000000000001')),
                        quote_quantity=A(D('70')))
        expected = evaluate_risk(value, config())
        with localcontext() as context:
            context.prec = 2
            context.rounding = ROUND_UP
            actual = evaluate_risk(value, config())
        self.assertEqual(actual, expected)
        self.assertEqual(result(actual, 'MAX_INVENTORY_EXCEEDED').status, RuleStatus.FAIL)

    def test_disabled_optional_rules_ignore_unavailable_measurement(self):
        value = changed('market', spread_bps=U('SOURCE_ERROR'), volatility_bps=U('SOURCE_ERROR'))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.ALLOW)
        self.assertEqual(decision.unavailable_signals, ())

    def test_zero_thresholds_are_not_disabled_or_replaced_by_defaults(self):
        cfg = config()
        cfg = replace(cfg, reject_burst=replace(cfg.reject_burst, reject_burst_count=1, reject_window_ms=0),
                      pending_new_timeout=replace(cfg.pending_new_timeout, limit=0))
        value = changed('orders', recent_reject_timestamps_ms=A((1000,)), oldest_pending_new_age_ms=AgeReading.available(1))
        decision = evaluate_risk(value, cfg)
        self.assertEqual(result(decision, 'REJECT_BURST').status, RuleStatus.FAIL)
        self.assertEqual(result(decision, 'PENDING_NEW_TIMEOUT').status, RuleStatus.FAIL)

    def test_every_disabled_rule_discards_unavailable_data(self):
        from risk.risk_tests.test_risk_rules import CASES
        for code, name, _, missing in CASES:
            if missing is None:
                continue
            cfg = config()
            cfg = replace(cfg, **{name: replace(getattr(cfg, name), enabled=False)})
            selected = result(evaluate_risk(missing, cfg), code)
            self.assertEqual(selected.status, RuleStatus.DISABLED)
            self.assertIsNone(selected.unavailable_signal)
            self.assertIsNone(selected.reason_code)

    def test_exact_loss_boundary_does_not_depend_on_decimal_rounding(self):
        value = changed('session', baseline_realized_pnl=D('100000000000000000000000000000'),
                        realized_pnl=A(D('99999999999999999999999999994.9999999999999999999999999999')))
        expected = evaluate_risk(value, config())
        self.assertEqual(result(expected, 'SESSION_REALIZED_LOSS_LIMIT').status, RuleStatus.FAIL)
        with localcontext() as context:
            context.prec = 2
            self.assertEqual(evaluate_risk(value, config()), expected)


class CancelRestingTests(unittest.TestCase):
    def test_invalid_book_pulls(self):
        decision = evaluate_risk(changed('market', book_valid=A(False)), config())
        self.assertTrue(decision.cancel_resting)
        self.assertFalse(decision.cancel_all)

    def test_ticker_veto_before_pull(self):
        decision = evaluate_risk(changed('market', ticker_age_ms=A(150)), config())
        self.assertEqual(decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertFalse(decision.cancel_resting)

    def test_depth_veto_before_pull(self):
        decision = evaluate_risk(changed('market', depth_age_ms=A(150)), config())
        self.assertEqual(decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertFalse(decision.cancel_resting)

    def test_ticker_and_depth_pull_strictly_beyond_boundary(self):
        for field in ('ticker_age_ms', 'depth_age_ms'):
            for age, pulls in ((100, False), (101, False), (200, False), (201, True)):
                with self.subTest(field=field, age=age):
                    self.assertEqual(evaluate_risk(changed('market', **{field: A(age)}), config()).cancel_resting, pulls)

    def test_equal_veto_and_pull_still_use_strict_comparison(self):
        cfg = config()
        cfg = replace(cfg, stale_ticker=replace(cfg.stale_ticker, pull_after_ms=100))
        self.assertFalse(evaluate_risk(changed('market', ticker_age_ms=A(100)), cfg).cancel_resting)
        self.assertTrue(evaluate_risk(changed('market', ticker_age_ms=A(101)), cfg).cancel_resting)

    def test_explicitly_disabled_pull_never_pulls(self):
        cfg = config()
        cfg = replace(cfg, stale_ticker=replace(cfg.stale_ticker, pull_after_ms=None))
        self.assertFalse(evaluate_risk(changed('market', ticker_age_ms=A(100000)), cfg).cancel_resting)

    def test_bad_stream_pulls(self):
        decision = evaluate_risk(changed('health', stream_health=HealthSignal(HealthState.BAD, None)), config())
        self.assertTrue(decision.cancel_resting)

    def test_unavailable_observability_inputs_never_pull_even_with_hard_stop_policy(self):
        for group, field, rule in (('market', 'book_valid', 'invalid_book'), ('market', 'ticker_age_ms', 'stale_ticker'),
                                  ('market', 'depth_age_ms', 'stale_depth'), ('health', 'stream_health', 'stream_failure')):
            for policy in (UnavailablePolicy.RECORD_ONLY, UnavailablePolicy.VETO_NEW_ORDERS, UnavailablePolicy.HARD_STOP):
                with self.subTest(field=field, policy=policy):
                    cfg = config()
                    cfg = replace(cfg, **{rule: replace(getattr(cfg, rule), unavailable_policy=policy)})
                    unavailable = U('SOURCE_ERROR') if group == 'market' else HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED')
                    self.assertFalse(evaluate_risk(changed(group, **{field: unavailable}), cfg).cancel_resting)

    def test_non_observability_failures_never_pull(self):
        from risk.risk_tests.test_risk_rules import CASES
        for code, _, failed, _ in CASES:
            if code in ('INVALID_BOOK', 'STREAM_FAILURE'):
                continue
            with self.subTest(code=code):
                self.assertFalse(evaluate_risk(failed, config()).cancel_resting)

    def test_pull_is_not_latched_after_market_recovers(self):
        failed = evaluate_risk(changed('market', ticker_age_ms=A(201)), config())
        healed = evaluate_risk(replace(inputs(), latch=failed.next_latch), config())
        self.assertEqual(healed.action, RiskAction.ALLOW)
        self.assertFalse(healed.cancel_resting)


class LatchTests(unittest.TestCase):
    def test_normal_to_cancelling_even_when_current_count_zero(self):
        value = changed('control', manual_kill_switch=True)
        value = replace(value, orders=replace(value.orders, active_order_count=A(0)))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assertEqual(decision.next_latch.trigger_codes, ('MANUAL_KILL_SWITCH',))
        self.assertEqual(decision.next_latch.triggered_at_ms, 1000)
        self.assertTrue(decision.cancel_all)

    def test_manual_control_always_triggers_protocol(self):
        cfg = config()
        cfg = replace(cfg, manual_kill_switch=replace(cfg.manual_kill_switch, enabled=True))
        decision = evaluate_risk(changed('control', manual_kill_switch=True), cfg)
        self.assertEqual(result(decision, 'MANUAL_KILL_SWITCH').status, RuleStatus.FAIL)
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)

    def test_cancelling_stays_with_active_orders(self):
        decision = evaluate_risk(replace(inputs(), latch=latched()), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assertEqual(decision.action, RiskAction.HARD_STOP)

    def test_cancelling_stays_with_unknown_order_count(self):
        value = changed('orders', active_order_count=U('SOURCE_ERROR'))
        decision = evaluate_risk(replace(value, latch=latched()), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)

    def test_cancelling_to_drained_only_on_available_zero(self):
        value = changed('orders', active_order_count=A(0))
        decision = evaluate_risk(replace(value, latch=latched()), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_DRAINED)
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertTrue(decision.cancel_all)

    def test_drained_unavailable_never_claims_reconciliation(self):
        value = changed('health', reconciliation=HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED'))
        decision = evaluate_risk(replace(value, latch=latched(LatchPhase.HARD_STOP_DRAINED)), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_DRAINED)
        self.assertEqual(decision.reason_codes, ('HARD_STOP_LATCHED', 'MANUAL_KILL_SWITCH', 'RECONCILIATION_UNAVAILABLE'))

    def test_drained_bad_never_advances(self):
        value = changed('health', reconciliation=HealthSignal(HealthState.BAD, None))
        decision = evaluate_risk(replace(value, latch=latched(LatchPhase.HARD_STOP_DRAINED)), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_DRAINED)
        self.assertIn('RECONCILIATION_MISMATCH', decision.reason_codes)
        self.assertEqual(decision.reason_codes.count('RECONCILIATION_MISMATCH'), 1)

    def test_drained_ok_advances_to_safe_restart(self):
        decision = evaluate_risk(replace(inputs(), latch=latched(LatchPhase.HARD_STOP_DRAINED)), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.REQUIRES_SAFE_RESTART)
        self.assertEqual(decision.action, RiskAction.HARD_STOP)

    def test_safe_restart_stays_even_when_reconciliation_later_unavailable(self):
        value = changed('health', reconciliation=HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED'))
        decision = evaluate_risk(replace(value, latch=latched(LatchPhase.REQUIRES_SAFE_RESTART)), config())
        self.assertEqual(decision.next_latch.phase, LatchPhase.REQUIRES_SAFE_RESTART)
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertTrue(decision.cancel_all)

    def test_latch_trigger_codes_and_timestamp_survive_pass_inputs(self):
        prior = latched()
        decision = evaluate_risk(replace(inputs(), latch=prior), config())
        self.assertEqual(decision.next_latch.trigger_codes, prior.trigger_codes)
        self.assertEqual(decision.next_latch.triggered_at_ms, prior.triggered_at_ms)
        self.assertEqual(decision.reason_codes, ('HARD_STOP_LATCHED', 'MANUAL_KILL_SWITCH'))

    def test_unresolved_strict_boundary_none_zero_and_unknown(self):
        for age, expected in ((AgeReading.available(500), False), (AgeReading.available(501), True),
                              (AgeReading.available(0), False), (AgeReading.available(None), False),
                              (AgeReading.unavailable('SOURCE_ERROR'), False)):
            value = changed('orders', oldest_pending_new_age_ms=age)
            decision = evaluate_risk(replace(value, latch=latched()), config())
            self.assertEqual('IN_FLIGHT_UNRESOLVED' in decision.reason_codes, expected)
            self.assertEqual(decision.action, RiskAction.HARD_STOP)

    def test_unresolved_explicit_none_disables_diagnostic(self):
        cfg = replace(config(), hard_stop_unresolved_after_ms=None)
        value = changed('orders', oldest_pending_new_age_ms=AgeReading.available(100000))
        decision = evaluate_risk(replace(value, latch=latched()), cfg)
        self.assertNotIn('IN_FLIGHT_UNRESOLVED', decision.reason_codes)

    def test_unresolved_explicit_zero_is_an_active_threshold(self):
        cfg = replace(config(), hard_stop_unresolved_after_ms=0)
        value = changed('orders', oldest_pending_new_age_ms=AgeReading.available(1))
        self.assertIn('IN_FLIGHT_UNRESOLVED', evaluate_risk(replace(value, latch=latched()), cfg).reason_codes)

    def test_unresolved_diagnostic_does_not_appear_outside_cancelling(self):
        value = changed('orders', oldest_pending_new_age_ms=AgeReading.available(100000))
        for phase in (LatchPhase.HARD_STOP_DRAINED, LatchPhase.REQUIRES_SAFE_RESTART):
            decision = evaluate_risk(replace(value, latch=latched(phase)), config())
            self.assertNotIn('IN_FLIGHT_UNRESOLVED', decision.reason_codes)

    def test_hard_stop_monotonic_over_deterministic_sequences(self):
        for count_sequence in ((2, 1, 0, 0, 0), (2, None, 3, 0, 0), (0, 0, 0, 2, 0)):
            prior = evaluate_risk(changed('control', manual_kill_switch=True), config()).next_latch
            ranks = {LatchPhase.NORMAL: 0, LatchPhase.HARD_STOP_CANCELLING: 1, LatchPhase.HARD_STOP_DRAINED: 2, LatchPhase.REQUIRES_SAFE_RESTART: 3}
            for index, count in enumerate(count_sequence):
                value = changed('orders', active_order_count=U('SOURCE_ERROR') if count is None else A(count))
                state = (HealthState.UNAVAILABLE, HealthState.BAD, HealthState.OK)[index % 3]
                value = replace(value, evaluated_at_ms=1001 + index, latch=prior,
                                health=replace(value.health, reconciliation=HealthSignal(state, 'NOT_WIRED' if state is HealthState.UNAVAILABLE else None)))
                decision = evaluate_risk(value, config())
                self.assertEqual(decision.action, RiskAction.HARD_STOP)
                self.assertTrue(decision.cancel_all)
                self.assertGreaterEqual(ranks[decision.next_latch.phase], ranks[prior.phase])
                prior = decision.next_latch


class ClockAndErrorTests(unittest.TestCase):
    def test_equal_and_increasing_clock_allowed(self):
        for timestamp in (1000, 1001):
            value = replace(inputs(), evaluated_at_ms=timestamp, latch=replace(inputs().latch, last_evaluated_at_ms=1000))
            decision = evaluate_risk(value, config())
            self.assertEqual(result(decision, 'CLOCK_REGRESSION').status, RuleStatus.PASS)
            self.assertEqual(decision.next_latch.last_evaluated_at_ms, timestamp)

    def test_clock_regression_veto_never_pulls_and_next_clock_stays_monotonic(self):
        value = replace(inputs(), evaluated_at_ms=999, latch=replace(inputs().latch, last_evaluated_at_ms=1000))
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.VETO_NEW_ORDERS)
        self.assertEqual(decision.reason_codes, ('CLOCK_REGRESSION',))
        self.assertFalse(decision.cancel_resting)
        self.assertEqual(decision.next_latch.last_evaluated_at_ms, 1000)

    def test_clock_regression_cannot_regress_a_hard_latch(self):
        prior = latched(LatchPhase.REQUIRES_SAFE_RESTART)
        value = replace(inputs(), evaluated_at_ms=940, latch=prior)
        decision = evaluate_risk(value, config())
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertEqual(decision.next_latch.phase, prior.phase)
        self.assertEqual(decision.next_latch.last_evaluated_at_ms, 950)
        self.assertIn('CLOCK_REGRESSION', decision.reason_codes)

    def test_error_normal_latch_hard_stop_and_error_first(self):
        decision = synthesize_error_decision('BTC/USDT', 1000, inputs().latch)
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertTrue(decision.cancel_all)
        self.assertEqual(decision.blocked_sides, SIDES)
        self.assertEqual(decision.reason_codes, ('RISK_EVALUATION_ERROR', 'HARD_STOP_LATCHED'))
        self.assertEqual(decision.next_latch.phase, LatchPhase.HARD_STOP_CANCELLING)
        self.assertEqual(decision.evaluation, ())

    def test_error_prior_cancelling_never_regresses(self):
        self._check_error_phase(LatchPhase.HARD_STOP_CANCELLING)

    def test_error_prior_drained_never_regresses(self):
        self._check_error_phase(LatchPhase.HARD_STOP_DRAINED)

    def test_error_prior_safe_restart_never_regresses(self):
        self._check_error_phase(LatchPhase.REQUIRES_SAFE_RESTART)

    def _check_error_phase(self, phase):
        prior = latched(phase)
        decision = synthesize_error_decision('BTC/USDT', 940, prior)
        self.assertEqual(decision.next_latch.phase, phase)
        self.assertEqual(decision.next_latch.last_evaluated_at_ms, prior.last_evaluated_at_ms)
        self.assertEqual(decision.next_latch.triggered_at_ms, prior.triggered_at_ms)
        self.assertIn('MANUAL_KILL_SWITCH', decision.next_latch.trigger_codes)
        self.assertEqual(decision.reason_codes[:2], ('RISK_EVALUATION_ERROR', 'HARD_STOP_LATCHED'))
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertTrue(decision.cancel_all)
        self.assertEqual(decision.evaluation, ())

    def test_error_helper_is_repeatable_and_preserves_input(self):
        prior = latched()
        before = repr(prior)
        self.assertEqual(synthesize_error_decision('BTC/USDT', 1000, prior), synthesize_error_decision('BTC/USDT', 1000, prior))
        self.assertEqual(repr(prior), before)

    def test_error_helper_rejects_programming_errors(self):
        for symbol, timestamp, prior in (('', 1, inputs().latch), ('BTC/USDT', True, inputs().latch),
                                         ('BTC/USDT', -1, inputs().latch), ('BTC/USDT', 1, None)):
            with self.assertRaises(ValueError):
                synthesize_error_decision(symbol, timestamp, prior)

    def test_error_latch_cannot_recover_to_allow(self):
        prior = synthesize_error_decision('BTC/USDT', 1000, inputs().latch).next_latch
        decision = evaluate_risk(replace(inputs(), evaluated_at_ms=1001, latch=prior), config())
        self.assertEqual(decision.action, RiskAction.HARD_STOP)
        self.assertIn('RISK_EVALUATION_ERROR', decision.reason_codes)
