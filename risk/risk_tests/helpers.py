"""Synthetic thresholds are test examples, never trading defaults."""

from dataclasses import replace
from decimal import Decimal

from risk.risk_files.risk_config import InventoryMaxConfig, LimitConfig, RejectBurstConfig, RiskConfig, RuleConfig, StaleConfig
from risk.risk_files.risk_models import (
    AgeReading, ControlInputs, HealthInputs, HealthSignal, HealthState, LatchPhase, MarketInputs,
    OrderInputs, PositionInputs, Reading, RiskAction, RiskInputs, RiskLatch, SessionInputs, UnavailablePolicy,
)

D = Decimal
A = Reading.available
U = Reading.unavailable
VETO = RiskAction.VETO_NEW_ORDERS
HARD = RiskAction.HARD_STOP
DEGRADE = RiskAction.DEGRADE
POLICY = UnavailablePolicy.VETO_NEW_ORDERS


def config():
    def limit(value, action):
        return LimitConfig(True, POLICY, action, value)

    return RiskConfig(
        InventoryMaxConfig(True, POLICY, DEGRADE, D('30'), D('.8')),
        limit(D('.1'), DEGRADE), limit(D('10'), DEGRADE), limit(4, VETO), limit(D('50'), DEGRADE),
        RejectBurstConfig(True, POLICY, VETO, 100, 3), limit(100, VETO), limit(100, VETO),
        limit(D('5'), HARD), limit(D('5'), HARD), RuleConfig(True, POLICY, HARD),
        RuleConfig(True, POLICY, VETO), StaleConfig(True, POLICY, VETO, 100, 200),
        StaleConfig(True, POLICY, VETO, 100, 200), StaleConfig(True, POLICY, VETO, 100, None),
        StaleConfig(True, UnavailablePolicy.RECORD_ONLY, UnavailablePolicy.RECORD_ONLY, 100, None),
        RuleConfig(True, POLICY, VETO), RuleConfig(True, UnavailablePolicy.RECORD_ONLY, VETO),
        RuleConfig(True, UnavailablePolicy.RECORD_ONLY, HARD), RuleConfig(True, UnavailablePolicy.RECORD_ONLY, VETO),
        LimitConfig(False, POLICY, VETO, D('20')), LimitConfig(False, POLICY, VETO, D('20')), 500,
    )


def inputs():
    return RiskInputs(
        'BTC/USDT', 1000, RiskLatch(LatchPhase.NORMAL, None, (), None), ControlInputs(False),
        PositionInputs(A(D('2')), A(D('80')), A(D('10'))),
        OrderInputs(A(2), A({'BID': D('20'), 'ASK': D('20')}), A({'BID': D('5'), 'ASK': D('5')}),
                    A((700,)), AgeReading.available(None), AgeReading.available(None)),
        MarketInputs(A(True), A(10), A(10), A(10), A(10), A(D('10')), A(D('10'))),
        HealthInputs(*(HealthSignal(HealthState.OK, None) for _ in range(3))),
        SessionInputs(D('0'), A(D('0')), A(D('100')), A(D('100'))),
    )


def changed(group, **values):
    value = inputs()
    return replace(value, **{group: replace(getattr(value, group), **values)})


def result(decision, code):
    return next(r for r in decision.evaluation if r.rule_code == code)


def latched(phase=LatchPhase.HARD_STOP_CANCELLING):
    return RiskLatch(phase, 900, ('MANUAL_KILL_SWITCH',), 950)
