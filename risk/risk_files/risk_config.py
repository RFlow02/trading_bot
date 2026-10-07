"""Explicit, frozen rule configuration. No numeric or implicit enabled defaults."""

from dataclasses import dataclass
from decimal import Decimal

from risk.risk_files.risk_models import RiskAction, UnavailablePolicy, validate_decimal, validate_int

_UNSET = object()  # Omission is distinct from an explicit None or zero.


@dataclass(frozen=True)
class RuleConfig:
    enabled: bool = _UNSET
    unavailable_policy: UnavailablePolicy | None = _UNSET
    fail_action: RiskAction | UnavailablePolicy | None = _UNSET

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("enabled must be explicit bool")
        if self.enabled or self.unavailable_policy not in (None, _UNSET):
            if not isinstance(self.unavailable_policy, UnavailablePolicy):
                raise ValueError("unavailable_policy must be explicit")
        if self.enabled or self.fail_action not in (None, _UNSET):
            if not isinstance(self.fail_action, RiskAction) and self.fail_action is not UnavailablePolicy.RECORD_ONLY:
                raise ValueError("fail_action must be explicit")

    def threshold(self, name, kind):
        value = getattr(self, name)
        if not self.enabled and value in (None, _UNSET):
            return
        if kind is Decimal:
            validate_decimal(value, name, True)
        else:
            validate_int(value, name)


@dataclass(frozen=True)
class LimitConfig(RuleConfig):
    limit: Decimal | int | None = _UNSET

    def __post_init__(self):
        super().__post_init__()
        value = self.limit
        if not self.enabled and value in (None, _UNSET):
            return
        self.threshold("limit", Decimal if isinstance(value, Decimal) else int)


@dataclass(frozen=True)
class InventoryMaxConfig(RuleConfig):
    max_base_notional: Decimal | None = _UNSET
    hard_max_base_ratio: Decimal | None = _UNSET

    def __post_init__(self):
        super().__post_init__()
        self.threshold("max_base_notional", Decimal)
        self.threshold("hard_max_base_ratio", Decimal)
        if isinstance(self.hard_max_base_ratio, Decimal) and self.hard_max_base_ratio > 1:
            raise ValueError("hard_max_base_ratio must be at most one")


@dataclass(frozen=True)
class RejectBurstConfig(RuleConfig):
    reject_window_ms: int | None = _UNSET
    reject_burst_count: int | None = _UNSET

    def __post_init__(self):
        super().__post_init__()
        self.threshold("reject_window_ms", int)
        self.threshold("reject_burst_count", int)
        if self.enabled and self.reject_burst_count < 1:
            raise ValueError("reject_burst_count must be >= 1 when enabled")


@dataclass(frozen=True)
class StaleConfig(RuleConfig):
    veto_after_ms: int | None = _UNSET
    pull_after_ms: int | None = _UNSET

    def __post_init__(self):
        super().__post_init__()
        self.threshold("veto_after_ms", int)
        if self.pull_after_ms is _UNSET:
            raise ValueError("pull_after_ms must be explicit int or None")
        if self.pull_after_ms is not None:
            validate_int(self.pull_after_ms, "pull_after_ms")
            if self.veto_after_ms in (None, _UNSET) or self.pull_after_ms < self.veto_after_ms:
                raise ValueError("pull_after_ms must be >= veto_after_ms")


@dataclass(frozen=True)
class RiskConfig:
    max_inventory: InventoryMaxConfig
    min_inventory: LimitConfig
    max_order_notional: LimitConfig
    max_active_orders: LimitConfig
    capital_limit: LimitConfig
    reject_burst: RejectBurstConfig
    pending_new_timeout: LimitConfig
    cancel_pending_timeout: LimitConfig
    session_realized_loss: LimitConfig
    session_drawdown: LimitConfig
    manual_kill_switch: RuleConfig
    invalid_book: RuleConfig
    stale_ticker: StaleConfig
    stale_depth: StaleConfig
    stale_volatility: StaleConfig
    stale_trades: StaleConfig
    clock_regression: RuleConfig
    stream_failure: RuleConfig
    reconciliation_mismatch: RuleConfig
    exchange_clock_anomaly: RuleConfig
    abnormal_spread: LimitConfig
    abnormal_volatility: LimitConfig
    hard_stop_unresolved_after_ms: int | None

    def __post_init__(self):
        # Fail severities are frozen v1 policy, not tunable trading thresholds.
        for name, kind, action, threshold_kind in (
            ("max_inventory", InventoryMaxConfig, RiskAction.DEGRADE, None),
            ("min_inventory", LimitConfig, RiskAction.DEGRADE, Decimal),
            ("max_order_notional", LimitConfig, RiskAction.DEGRADE, Decimal),
            ("max_active_orders", LimitConfig, RiskAction.VETO_NEW_ORDERS, int),
            ("capital_limit", LimitConfig, RiskAction.DEGRADE, Decimal),
            ("reject_burst", RejectBurstConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("pending_new_timeout", LimitConfig, RiskAction.VETO_NEW_ORDERS, int),
            ("cancel_pending_timeout", LimitConfig, RiskAction.VETO_NEW_ORDERS, int),
            ("session_realized_loss", LimitConfig, RiskAction.HARD_STOP, Decimal),
            ("session_drawdown", LimitConfig, RiskAction.HARD_STOP, Decimal),
            ("manual_kill_switch", RuleConfig, RiskAction.HARD_STOP, None),
            ("invalid_book", RuleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("stale_ticker", StaleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("stale_depth", StaleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("stale_volatility", StaleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("stale_trades", StaleConfig, UnavailablePolicy.RECORD_ONLY, None),
            ("clock_regression", RuleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("stream_failure", RuleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("reconciliation_mismatch", RuleConfig, RiskAction.HARD_STOP, None),
            ("exchange_clock_anomaly", RuleConfig, RiskAction.VETO_NEW_ORDERS, None),
            ("abnormal_spread", LimitConfig, RiskAction.VETO_NEW_ORDERS, Decimal),
            ("abnormal_volatility", LimitConfig, RiskAction.VETO_NEW_ORDERS, Decimal),
        ):
            rule = getattr(self, name)
            if type(rule) is not kind:
                raise ValueError(f"{name} must be {kind.__name__}")
            if name == "manual_kill_switch" and not rule.enabled:
                raise ValueError("manual_kill_switch must be enabled in Risk Engine v1")
            if rule.enabled:
                if rule.fail_action is not action:
                    raise ValueError(f"{name} fail_action differs from frozen v1 policy")
                if threshold_kind is not None:
                    rule.threshold("limit", threshold_kind)
                if rule.unavailable_policy is UnavailablePolicy.DEGRADE and name not in ("max_inventory", "min_inventory"):
                    raise ValueError("unavailable DEGRADE requires a single, known blocked side")
            if name in ("stale_volatility", "stale_trades") and rule.pull_after_ms is not None:
                raise ValueError(f"{name} cannot pull resting orders")
        if isinstance(self.min_inventory.limit, Decimal) and self.min_inventory.limit > 1:
            raise ValueError("hard_min_base_ratio must be at most one")
        if self.hard_stop_unresolved_after_ms is not None:
            validate_int(self.hard_stop_unresolved_after_ms, "hard_stop_unresolved_after_ms")
