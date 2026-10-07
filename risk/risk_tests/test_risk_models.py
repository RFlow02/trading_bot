"""Construction errors stay ValueError; unavailable measurements remain ordinary input."""

from dataclasses import FrozenInstanceError, fields, replace
from decimal import Decimal
import unittest

from risk.risk_files.risk_engine import evaluate_risk
from risk.risk_files.risk_models import (
    AgeReading, ControlInputs, HealthSignal, HealthState, LatchPhase, Reading,
    RiskAction, RiskDecision, RiskLatch, RuleStatus, SIDES, SideNotionals, SignalStatus,
)
from risk.risk_tests.helpers import A, D, U, config, inputs


class ReadingTests(unittest.TestCase):
    def test_available_and_unavailable(self):
        self.assertEqual(A(D('0')).value, D('0'))
        self.assertEqual(U('NOT_WIRED').status, SignalStatus.UNAVAILABLE)
        self.assertIsNone(U('NOT_WIRED').value)

    def test_available_none_requires_explicit_optional_age(self):
        with self.assertRaises(ValueError):
            A(None)
        self.assertIsNone(AgeReading.available(None).value)
        self.assertEqual(AgeReading.available(0).value, 0)

    def test_age_unavailable_differs_from_no_order(self):
        self.assertNotEqual(AgeReading.available(None), AgeReading.unavailable('SOURCE_ERROR'))
        self.assertNotEqual(AgeReading.available(None), AgeReading.available(0))

    def test_unavailable_cannot_have_value(self):
        with self.assertRaises(ValueError):
            Reading(SignalStatus.UNAVAILABLE, 0, 'SOURCE_ERROR')

    def test_unavailable_requires_valid_cause(self):
        for cause in (None, '', ' source_error ', 'source_error', [], 123):
            with self.subTest(cause=cause), self.assertRaises(ValueError):
                U(cause)

    def test_available_cannot_have_cause(self):
        with self.assertRaises(ValueError):
            Reading(SignalStatus.AVAILABLE, 0, 'SOURCE_ERROR')

    def test_invalid_status_rejected(self):
        for status in ('AVAILABLE', 0, None):
            with self.assertRaises(ValueError):
                Reading(status, 0, None)

    def test_nonfinite_decimals_rejected(self):
        for value in ('NaN', 'sNaN', 'Infinity', '-Infinity'):
            with self.assertRaises(ValueError):
                A(D(value))

    def test_mutable_and_unsupported_values_rejected(self):
        for value in ([], set(), 1.0, object(), '10'):
            with self.assertRaises(ValueError):
                A(value)

    def test_reject_timestamps_require_nonnegative_int_tuple(self):
        for value in ((True,), (-1,), (1.0,), ('1',)):
            with self.assertRaises(ValueError):
                A(value)

    def test_age_rejects_bool_negative_and_float(self):
        for value in (True, -1, 1.0, D('1')):
            with self.assertRaises(ValueError):
                AgeReading.available(value)

    def test_side_map_is_copied_and_deeply_frozen(self):
        raw = {'ASK': D('2'), 'BID': D('1')}
        reading = A(raw)
        raw['BID'] = D('999')
        self.assertEqual(reading.value['BID'], D('1'))
        with self.assertRaises(FrozenInstanceError):
            reading.value.BID = D('999')
        with self.assertRaises(ValueError):
            reading.value['bid']

    def test_side_map_requires_exact_keys_and_decimal_values(self):
        for value in ({'BID': D('1')}, {'BID': D('1'), 'ASK': D('1'), 'EXTRA': D('0')},
                      {'bid': D('1'), 'ASK': D('1')}, {'BID': 1, 'ASK': D('1')},
                      {'BID': D('-1'), 'ASK': D('1')}):
            with self.assertRaises(ValueError):
                A(value)


class InputTests(unittest.TestCase):
    def test_symbol_validation(self):
        for symbol in ('', ' BTC/USDT', 'BTC/USDT ', None, 1):
            with self.assertRaises(ValueError):
                replace(inputs(), symbol=symbol)

    def test_local_timestamp_validation(self):
        for timestamp in (-1, True, 1.0, None):
            with self.assertRaises(ValueError):
                replace(inputs(), evaluated_at_ms=timestamp)

    def test_control_requires_bool(self):
        for value in (1, 0, None, U('SOURCE_ERROR')):
            with self.assertRaises(ValueError):
                ControlInputs(value)

    def test_position_decimal_type_and_quantity_validation(self):
        for field, value in (('base_quantity', A(-1)), ('base_quantity', A(D('-1'))),
                             ('quote_quantity', A(D('-1'))), ('mark_price', A(D('0')))):
            with self.assertRaises(ValueError):
                replace(inputs().position, **{field: value})

    def test_zero_quantities_and_negative_realized_pnl_are_valid(self):
        position = replace(inputs().position, base_quantity=A(D('0')), quote_quantity=A(D('0')))
        self.assertEqual(position.base_quantity.value, 0)
        session = replace(inputs().session, baseline_realized_pnl=D('-1'), realized_pnl=A(D('-2')))
        self.assertEqual(session.realized_pnl.value, D('-2'))

    def test_market_value_types_ages_and_optional_age_misuse(self):
        for name, value in (('book_valid', A(0)), ('book_valid', U('SOURCE_ERROR')),
                             ('ticker_age_ms', A(-1)), ('depth_age_ms', A(True)),
                             ('volatility_age_ms', AgeReading.available(None)), ('trade_age_ms', AgeReading.available(0)),
                             ('spread_bps', A(D('-1'))), ('volatility_bps', A(1))):
            if name == 'book_valid' and value.status is SignalStatus.UNAVAILABLE:
                self.assertEqual(replace(inputs().market, book_valid=value).book_valid, value)
            else:
                with self.assertRaises(ValueError):
                    replace(inputs().market, **{name: value})

    def test_order_field_validation(self):
        for name, value in (('active_order_count', A(True)), ('active_order_count', A(-1)),
                             ('active_notional_by_side', A(D('10'))),
                             ('max_proposed_order_notional_by_side', A(1)),
                             ('recent_reject_timestamps_ms', A(0)), ('oldest_pending_new_age_ms', A(-1))):
            with self.assertRaises(ValueError):
                replace(inputs().orders, **{name: value})

    def test_health_state_and_unavailable_cause(self):
        for state, cause in (('OK', None), (None, None), (HealthState.UNAVAILABLE, None),
                              (HealthState.BAD, 'bad'), (HealthState.OK, [])):
            with self.assertRaises(ValueError):
                HealthSignal(state, cause)
        self.assertEqual(HealthSignal(HealthState.UNAVAILABLE, 'NOT_WIRED').cause, 'NOT_WIRED')
        self.assertEqual(HealthSignal(HealthState.BAD, None).state, HealthState.BAD)

    def test_group_type_validation(self):
        for name in ('latch', 'control', 'position', 'orders', 'market', 'health', 'session'):
            with self.assertRaises(ValueError):
                replace(inputs(), **{name: None})
        with self.assertRaises(ValueError):
            replace(inputs().health, stream_health=A(True))

    def test_session_requires_finite_decimals_and_nonnegative_equity(self):
        for name, value in (('baseline_realized_pnl', 0), ('baseline_realized_pnl', D('NaN')),
                             ('equity_quote', A(D('-1'))), ('baseline_equity_quote', A(0)),
                             ('realized_pnl', A(0))):
            with self.assertRaises(ValueError):
                replace(inputs().session, **{name: value})

    def test_all_inputs_are_frozen(self):
        value = inputs()
        for obj in (value, value.position, value.orders, value.market, value.health, value.session,
                    value.control, value.latch, value.position.base_quantity, value.health.reconciliation):
            name = fields(obj)[0].name
            with self.assertRaises(FrozenInstanceError):
                setattr(obj, name, getattr(obj, name))


class OutputConstructionTests(unittest.TestCase):
    def test_normal_latch_has_no_trigger(self):
        for trigger, codes in ((1, ()), (None, ('MANUAL_KILL_SWITCH',))):
            with self.assertRaises(ValueError):
                RiskLatch(LatchPhase.NORMAL, trigger, codes, 2)

    def test_hard_latch_requires_provenance_and_valid_clock(self):
        for trigger, codes, last in ((None, ('MANUAL_KILL_SWITCH',), 1), (1, (), 2),
                                     (1, ('MANUAL_KILL_SWITCH',), None), (3, ('MANUAL_KILL_SWITCH',), 2),
                                     (True, ('MANUAL_KILL_SWITCH',), 2)):
            with self.assertRaises(ValueError):
                RiskLatch(LatchPhase.HARD_STOP_CANCELLING, trigger, codes, last)

    def test_latch_codes_and_phase_validation(self):
        for phase, codes in (('NORMAL', ()), (LatchPhase.NORMAL, []),
                            (LatchPhase.HARD_STOP_CANCELLING, ('X', 'X')),
                            (LatchPhase.HARD_STOP_CANCELLING, ([],))):
            with self.assertRaises(ValueError):
                RiskLatch(phase, 1, codes, 2)

    def test_decision_normalization_rejects_invalid_combinations(self):
        decision = evaluate_risk(inputs(), config())
        for change in ({'blocked_sides': SIDES}, {'blocked_sides': set()}, {'blocked_sides': frozenset(('BUY',))},
                       {'action': 'ALLOW'}, {'action': RiskAction.DEGRADE}, {'cancel_all': True},
                       {'cancel_all': 0}, {'cancel_resting': True}, {'primary_reason': 'X'},
                       {'spec_version': 'RISK_ENGINE_V0'}, {'reason_codes': ('X', 'X')}, {'evaluation': []},
                       {'next_latch': None}, {'unavailable_signals': ['X']}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(decision, **change)

    def test_rule_result_disallows_invalid_status_contributions_and_pull(self):
        selected = evaluate_risk(inputs(), config()).evaluation[0]
        for change in ({'status': 'PASS'}, {'reason_code': 'X'}, {'action': RiskAction.VETO_NEW_ORDERS, 'blocked_sides': SIDES},
                       {'cancel_resting': True}, {'status': RuleStatus.NOT_EVALUABLE},
                       {'unavailable_signal': 'X'}, {'unavailable_causes': ('X',)}, {'blocked_sides': set()}):
            with self.assertRaises(ValueError):
                replace(selected, **change)

    def test_no_boolean_risk_ok_and_decision_is_frozen(self):
        decision = evaluate_risk(inputs(), config())
        self.assertNotIn('risk_ok', {f.name for f in fields(RiskDecision)})
        for obj in (decision, decision.evaluation[0], decision.next_latch):
            with self.assertRaises(FrozenInstanceError):
                setattr(obj, fields(obj)[0].name, None)

    def test_evaluator_rejects_wrong_dto_types(self):
        with self.assertRaises(ValueError):
            evaluate_risk(None, config())
        with self.assertRaises(ValueError):
            evaluate_risk(inputs(), None)
