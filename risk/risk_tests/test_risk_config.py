"""Explicit thresholds, enabled state, frozen actions and unavailable policy."""

from dataclasses import FrozenInstanceError, fields, replace
from decimal import Decimal
import unittest

from risk.risk_files.risk_config import InventoryMaxConfig, LimitConfig, RejectBurstConfig, RuleConfig, StaleConfig
from risk.risk_files.risk_models import RiskAction, UnavailablePolicy
from risk.risk_tests.helpers import D, POLICY, VETO, config


class ConfigTests(unittest.TestCase):
    def test_manual_kill_switch_cannot_be_disabled(self):
        cfg = config()
        with self.assertRaisesRegex(ValueError, 'manual_kill_switch'):
            replace(cfg, manual_kill_switch=replace(cfg.manual_kill_switch, enabled=False))

    def test_manual_kill_switch_enabled_is_accepted(self):
        cfg = config()
        self.assertTrue(replace(cfg, manual_kill_switch=replace(cfg.manual_kill_switch, enabled=True)).manual_kill_switch.enabled)

    def test_enabled_reject_burst_count_zero_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'reject_burst_count'):
            RejectBurstConfig(True, POLICY, VETO, 100, 0)

    def test_enabled_reject_burst_count_one_is_accepted(self):
        self.assertEqual(RejectBurstConfig(True, POLICY, VETO, 100, 1).reject_burst_count, 1)

    def test_enabled_reject_burst_window_zero_remains_valid(self):
        self.assertEqual(RejectBurstConfig(True, POLICY, VETO, 0, 1).reject_window_ms, 0)

    def test_disabled_reject_burst_accepts_absent_or_none_thresholds(self):
        for rule in (RejectBurstConfig(False), RejectBurstConfig(False, None, None, None, None)):
            self.assertFalse(replace(config(), reject_burst=rule).reject_burst.enabled)

    def test_disabled_reject_burst_zero_thresholds_remain_valid(self):
        rule = RejectBurstConfig(False, POLICY, VETO, 0, 0)
        self.assertEqual(replace(config(), reject_burst=rule).reject_burst.reject_burst_count, 0)

    def test_enabled_is_mandatory(self):
        with self.assertRaises(ValueError):
            RuleConfig()
        for enabled in (None, 0, 1, 'true'):
            with self.assertRaises(ValueError):
                RuleConfig(enabled, POLICY, VETO)

    def test_enabled_requires_explicit_policy_and_action(self):
        for policy, action in ((None, VETO), (POLICY, None), ('VETO_NEW_ORDERS', VETO), (POLICY, 2)):
            with self.assertRaises(ValueError):
                RuleConfig(True, policy, action)
        with self.assertRaises(ValueError):
            RuleConfig(True)

    def test_enabled_requires_threshold_not_absence_or_none(self):
        with self.assertRaises(ValueError):
            LimitConfig(True, POLICY, VETO)
        with self.assertRaises(ValueError):
            LimitConfig(True, POLICY, VETO, None)

    def test_disabled_does_not_need_operational_threshold(self):
        self.assertFalse(LimitConfig(False).enabled)
        self.assertFalse(LimitConfig(False, None, None, None).enabled)

    def test_explicit_zero_is_preserved(self):
        self.assertEqual(LimitConfig(True, POLICY, VETO, 0).limit, 0)
        self.assertEqual(LimitConfig(True, POLICY, VETO, D('0')).limit, D('0'))
        self.assertIsNotNone(LimitConfig(True, POLICY, VETO, 0).limit)

    def test_invalid_thresholds_rejected(self):
        for value in (-1, D('-1'), D('NaN'), D('Infinity'), True, 1.0, '1'):
            with self.assertRaises(ValueError):
                LimitConfig(True, POLICY, VETO, value)

    def test_inventory_max_requires_both_thresholds(self):
        with self.assertRaises(ValueError):
            InventoryMaxConfig(True, POLICY, RiskAction.DEGRADE, D('100'), None)
        with self.assertRaises(ValueError):
            InventoryMaxConfig(True, POLICY, RiskAction.DEGRADE, None, D('.9'))

    def test_ratios_are_bounded(self):
        cfg = config()
        with self.assertRaises(ValueError):
            replace(cfg.max_inventory, hard_max_base_ratio=D('1.01'))
        with self.assertRaises(ValueError):
            replace(cfg, min_inventory=replace(cfg.min_inventory, limit=D('1.01')))

    def test_reject_burst_requires_count_and_window(self):
        for window, count in ((None, 1), (100, None), (-1, 1), (100, True)):
            with self.assertRaises(ValueError):
                RejectBurstConfig(True, POLICY, VETO, window, count)
        self.assertEqual(RejectBurstConfig(True, POLICY, VETO, 0, 1).reject_burst_count, 1)

    def test_stale_requires_explicit_pull_and_veto(self):
        with self.assertRaises(ValueError):
            StaleConfig(True, POLICY, VETO, 100)
        with self.assertRaises(ValueError):
            StaleConfig(True, POLICY, VETO, None, None)

    def test_pull_below_veto_rejected(self):
        with self.assertRaises(ValueError):
            StaleConfig(True, POLICY, VETO, 100, 99)

    def test_pull_equal_to_veto_and_disabled_pull_valid(self):
        self.assertEqual(StaleConfig(True, POLICY, VETO, 100, 100).pull_after_ms, 100)
        self.assertIsNone(StaleConfig(True, POLICY, VETO, 100, None).pull_after_ms)
        self.assertFalse(StaleConfig(False, None, None, None, None).enabled)

    def test_stale_thresholds_reject_wrong_types(self):
        for veto, pull in ((True, None), (1.0, None), (100, True), (100, 101.0), (100, -1)):
            with self.assertRaises(ValueError):
                StaleConfig(True, POLICY, VETO, veto, pull)

    def test_no_pull_for_stale_trades_or_volatility(self):
        cfg = config()
        for name in ('stale_trades', 'stale_volatility'):
            with self.assertRaises(ValueError):
                replace(cfg, **{name: replace(getattr(cfg, name), pull_after_ms=200)})

    def test_risk_config_enforces_threshold_measure_type(self):
        cfg = config()
        for name, value in (('max_active_orders', D('4')), ('pending_new_timeout', D('100')),
                             ('min_inventory', 0), ('max_order_notional', 10), ('session_drawdown', 5)):
            with self.assertRaises(ValueError):
                replace(cfg, **{name: replace(getattr(cfg, name), limit=value)})

    def test_risk_config_enforces_frozen_fail_actions(self):
        cfg = config()
        for name in ('max_inventory', 'max_active_orders', 'session_drawdown', 'stale_trades'):
            with self.assertRaises(ValueError):
                replace(cfg, **{name: replace(getattr(cfg, name), fail_action=RiskAction.ALLOW)})

    def test_unavailable_degrade_requires_single_known_side(self):
        cfg = config()
        for name in ('max_order_notional', 'capital_limit', 'max_active_orders', 'invalid_book'):
            with self.assertRaises(ValueError):
                replace(cfg, **{name: replace(getattr(cfg, name), unavailable_policy=UnavailablePolicy.DEGRADE)})

    def test_unresolved_timeout_explicit_none_zero_or_positive(self):
        cfg = config()
        self.assertIsNone(replace(cfg, hard_stop_unresolved_after_ms=None).hard_stop_unresolved_after_ms)
        self.assertEqual(replace(cfg, hard_stop_unresolved_after_ms=0).hard_stop_unresolved_after_ms, 0)
        for value in (True, -1, 1.0, D('1')):
            with self.assertRaises(ValueError):
                replace(cfg, hard_stop_unresolved_after_ms=value)

    def test_config_groups_require_correct_value_objects(self):
        with self.assertRaises(ValueError):
            replace(config(), invalid_book=None)
        with self.assertRaises(ValueError):
            replace(config(), max_inventory=RuleConfig(True, POLICY, RiskAction.DEGRADE))

    def test_all_config_is_frozen(self):
        cfg = config()
        for obj in (cfg, *(getattr(cfg, f.name) for f in fields(cfg) if f.name != 'hard_stop_unresolved_after_ms')):
            with self.assertRaises(FrozenInstanceError):
                setattr(obj, fields(obj)[0].name, None)

    def test_no_numeric_threshold_defaults(self):
        for kind in (LimitConfig, InventoryMaxConfig, RejectBurstConfig, StaleConfig):
            for field in fields(kind):
                self.assertFalse(isinstance(field.default, (int, float, Decimal)), (kind, field.name))
