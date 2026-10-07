"""Fixed v1 catalogue and rule evaluation. All rules produce a result every cycle."""

from fractions import Fraction

from risk.risk_files.risk_models import (
    HealthState, RiskAction, RuleResult, RuleStatus, SIDES, SignalStatus, UnavailablePolicy,
)

# Append-only API. Unavailable variants share their rule's tie-break index.
RULE_CATALOGUE = (
    "MAX_INVENTORY_EXCEEDED", "MIN_INVENTORY_BREACHED", "MAX_ORDER_NOTIONAL_EXCEEDED",
    "MAX_ACTIVE_ORDERS_EXCEEDED", "CAPITAL_LIMIT", "REJECT_BURST", "PENDING_NEW_TIMEOUT",
    "CANCEL_PENDING_TIMEOUT", "SESSION_REALIZED_LOSS_LIMIT", "SESSION_DRAWDOWN_LIMIT",
    "MANUAL_KILL_SWITCH", "INVALID_BOOK", "STALE_TICKER", "STALE_DEPTH", "STALE_VOLATILITY",
    "STALE_TRADES", "CLOCK_REGRESSION", "STREAM_FAILURE", "RECONCILIATION_MISMATCH",
    "EXCHANGE_CLOCK_ANOMALY", "ABNORMAL_SPREAD", "ABNORMAL_VOLATILITY",
)
UNAVAILABLE_CATALOGUE = (
    "MAX_INVENTORY_UNAVAILABLE", "MIN_INVENTORY_UNAVAILABLE", "PROPOSED_ORDER_NOTIONAL_UNAVAILABLE",
    "ACTIVE_ORDER_COUNT_UNAVAILABLE", "ACTIVE_NOTIONAL_UNAVAILABLE", "REJECT_HISTORY_UNAVAILABLE",
    "PENDING_NEW_AGE_UNAVAILABLE", "CANCEL_PENDING_AGE_UNAVAILABLE", "REALIZED_PNL_UNAVAILABLE",
    "SESSION_EQUITY_UNAVAILABLE", None, "BOOK_UNAVAILABLE", "TICKER_AGE_UNAVAILABLE",
    "DEPTH_AGE_UNAVAILABLE", "VOLATILITY_AGE_UNAVAILABLE", "TRADE_AGE_UNAVAILABLE", None,
    "STREAM_HEALTH_UNAVAILABLE", "RECONCILIATION_UNAVAILABLE", "EXCHANGE_CLOCK_UNAVAILABLE",
    "SPREAD_UNAVAILABLE", "VOLATILITY_UNAVAILABLE",
)
PHASE_CATALOGUE = ("RISK_EVALUATION_ERROR", "HARD_STOP_LATCHED", "IN_FLIGHT_UNRESOLVED")
REASON_CATALOGUE = tuple(code for pair in zip(RULE_CATALOGUE, UNAVAILABLE_CATALOGUE) for code in pair if code) + PHASE_CATALOGUE


def catalogue_index(code):
    for index, pair in enumerate(zip(RULE_CATALOGUE, UNAVAILABLE_CATALOGUE)):
        if code in pair:
            return index
    return len(RULE_CATALOGUE) + PHASE_CATALOGUE.index(code)


def _unique_sorted(values):
    return tuple(sorted(set(values)))


def _result(index, rule, failed=False, sides=SIDES, missing=(), pull=False):
    code = RULE_CATALOGUE[index]
    if not rule.enabled:
        return RuleResult(code, RuleStatus.DISABLED, RiskAction.ALLOW, frozenset(), False, None, None, ())
    if missing:
        signal = UNAVAILABLE_CATALOGUE[index]
        action = RiskAction.ALLOW if rule.unavailable_policy is UnavailablePolicy.RECORD_ONLY else RiskAction[rule.unavailable_policy.name]
        blocked = frozenset() if action is RiskAction.ALLOW else sides if action is RiskAction.DEGRADE else SIDES
        return RuleResult(code, RuleStatus.NOT_EVALUABLE, action, blocked, False,
                          None if action is RiskAction.ALLOW else signal, signal, _unique_sorted(missing))
    if not failed:
        return RuleResult(code, RuleStatus.PASS, RiskAction.ALLOW, frozenset(), False, None, None, ())
    record_only = rule.fail_action is UnavailablePolicy.RECORD_ONLY
    action = RiskAction.ALLOW if record_only else rule.fail_action
    blocked = frozenset() if record_only else sides if action is RiskAction.DEGRADE else SIDES
    if action is RiskAction.DEGRADE and blocked == SIDES:
        action = RiskAction.VETO_NEW_ORDERS
    # A RECORD_ONLY failure is visible in evaluation without pretending the input is unavailable.
    return RuleResult(code, RuleStatus.FAIL, action, blocked, pull,
                      None if record_only else code, None, ())


def _missing(*readings):
    return tuple(r.cause for r in readings if r.status is SignalStatus.UNAVAILABLE)


def evaluate_rules(inputs, config):
    p, o, m, h, s = inputs.position, inputs.orders, inputs.market, inputs.health, inputs.session
    position_missing = _missing(p.base_quantity, p.quote_quantity, p.mark_price)
    notional = ratio = None
    if not position_missing:
        # Exact rational comparisons avoid ambient Decimal context/rounding and ratio boundary drift.
        notional = Fraction(p.base_quantity.value) * Fraction(p.mark_price.value)
        total = notional + Fraction(p.quote_quantity.value)
        if total == 0:
            position_missing = ("NO_VALID_EQUITY",)
        else:
            ratio = notional / total
    results = [
        _result(0, config.max_inventory,
                failed=not position_missing and config.max_inventory.enabled and
                (notional > config.max_inventory.max_base_notional or ratio > config.max_inventory.hard_max_base_ratio),
                sides=frozenset(("BID",)), missing=position_missing),
        _result(1, config.min_inventory,
                failed=not position_missing and config.min_inventory.enabled and ratio < config.min_inventory.limit,
                sides=frozenset(("ASK",)), missing=position_missing),
    ]

    for index, rule, reading in ((2, config.max_order_notional, o.max_proposed_order_notional_by_side),
                                 (4, config.capital_limit, o.active_notional_by_side)):
        missing = _missing(reading)
        sides = frozenset(side for side in ("BID", "ASK") if rule.enabled and not missing and reading.value[side] > rule.limit)
        results.append(_result(index, rule, bool(sides), sides, missing))

    for index, rule, reading in ((3, config.max_active_orders, o.active_order_count),
                                 (6, config.pending_new_timeout, o.oldest_pending_new_age_ms),
                                 (7, config.cancel_pending_timeout, o.oldest_cancel_pending_age_ms),
                                 (20, config.abnormal_spread, m.spread_bps),
                                 (21, config.abnormal_volatility, m.volatility_bps)):
        missing = _missing(reading)
        failed = rule.enabled and not missing and reading.value is not None and reading.value > rule.limit
        results.append(_result(index, rule, failed, missing=missing))

    missing = _missing(o.recent_reject_timestamps_ms)
    rule = config.reject_burst
    failed = rule.enabled and not missing and sum(ts >= inputs.evaluated_at_ms - rule.reject_window_ms
                 for ts in o.recent_reject_timestamps_ms.value) >= rule.reject_burst_count
    results.append(_result(5, rule, failed, missing=missing))

    missing = _missing(s.realized_pnl)
    failed = config.session_realized_loss.enabled and not missing and (
        Fraction(s.realized_pnl.value) - Fraction(s.baseline_realized_pnl) < -Fraction(config.session_realized_loss.limit))
    results.append(_result(8, config.session_realized_loss, failed, missing=missing))
    missing = _missing(s.equity_quote, s.baseline_equity_quote)
    failed = config.session_drawdown.enabled and not missing and (
        Fraction(s.equity_quote.value) - Fraction(s.baseline_equity_quote.value) < -Fraction(config.session_drawdown.limit))
    results.append(_result(9, config.session_drawdown, failed, missing=missing))
    results.append(_result(10, config.manual_kill_switch, inputs.control.manual_kill_switch))
    missing = _missing(m.book_valid)
    failed = not missing and m.book_valid.value is False
    results.append(_result(11, config.invalid_book, failed, missing=missing, pull=failed))

    for index, rule, reading in ((12, config.stale_ticker, m.ticker_age_ms),
                                 (13, config.stale_depth, m.depth_age_ms),
                                 (14, config.stale_volatility, m.volatility_age_ms),
                                 (15, config.stale_trades, m.trade_age_ms)):
        missing = _missing(reading)
        failed = rule.enabled and not missing and reading.value > rule.veto_after_ms
        pull = failed and rule.pull_after_ms is not None and reading.value > rule.pull_after_ms
        results.append(_result(index, rule, failed, missing=missing, pull=pull))

    previous = inputs.latch.last_evaluated_at_ms
    results.append(_result(16, config.clock_regression, previous is not None and inputs.evaluated_at_ms < previous))
    for index, rule, signal in ((17, config.stream_failure, h.stream_health),
                                (18, config.reconciliation_mismatch, h.reconciliation),
                                (19, config.exchange_clock_anomaly, h.exchange_clock_skew)):
        missing = (signal.cause,) if signal.state is HealthState.UNAVAILABLE else ()
        failed = signal.state is HealthState.BAD
        results.append(_result(index, rule, failed, missing=missing, pull=index == 17 and failed))
    return tuple(sorted(results, key=lambda result: RULE_CATALOGUE.index(result.rule_code)))
