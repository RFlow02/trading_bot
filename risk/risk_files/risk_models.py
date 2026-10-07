"""Immutable Risk-owned inputs and decisions; no application-layer DTOs."""

from dataclasses import dataclass, fields
from decimal import Decimal
from enum import Enum, IntEnum
from typing import Generic, TypeVar

SIDES = frozenset(("BID", "ASK"))
T = TypeVar("T")


class SignalStatus(Enum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class HealthState(Enum):
    OK = "OK"
    BAD = "BAD"
    UNAVAILABLE = "UNAVAILABLE"


class RuleStatus(Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    DISABLED = "DISABLED"


class RiskAction(IntEnum):
    ALLOW = 0
    DEGRADE = 1
    VETO_NEW_ORDERS = 2
    HARD_STOP = 3


class UnavailablePolicy(Enum):
    RECORD_ONLY = "RECORD_ONLY"
    DEGRADE = "DEGRADE"
    VETO_NEW_ORDERS = "VETO_NEW_ORDERS"
    HARD_STOP = "HARD_STOP"


class LatchPhase(Enum):
    NORMAL = "NORMAL"
    HARD_STOP_CANCELLING = "HARD_STOP_CANCELLING"
    HARD_STOP_DRAINED = "HARD_STOP_DRAINED"
    REQUIRES_SAFE_RESTART = "REQUIRES_SAFE_RESTART"


def validate_text(value, name):
    if type(value) is not str or not value or value != value.strip():
        raise ValueError(f"{name} must be a non-empty trimmed string")


def validate_int(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


def validate_decimal(value, name, nonnegative=False):
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")
    if nonnegative and value < 0:
        raise ValueError(f"{name} must be non-negative")


def validate_codes(value, name):
    if type(value) is not tuple:
        raise ValueError(f"{name} must be a tuple of unique codes")
    for code in value:
        validate_text(code, name)
        if not code.isascii() or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ_0123456789" for c in code):
            raise ValueError(f"{name} must contain stable ASCII codes")
    if len(set(value)) != len(value):
        raise ValueError(f"{name} must contain unique codes")


@dataclass(frozen=True)
class SideNotionals:
    """Immutable equivalent of the complete {BID: Decimal, ASK: Decimal} map."""

    BID: Decimal
    ASK: Decimal

    def __post_init__(self):
        validate_decimal(self.BID, "BID", True)
        validate_decimal(self.ASK, "ASK", True)

    def __getitem__(self, side):
        if type(side) is not str or side not in SIDES:
            raise ValueError("side must be BID or ASK")
        return getattr(self, side)


@dataclass(frozen=True)
class Reading(Generic[T]):
    status: SignalStatus
    value: T | None
    cause: str | None

    def __post_init__(self):
        if not isinstance(self.status, SignalStatus):
            raise ValueError("status must be SignalStatus")
        if self.status is SignalStatus.UNAVAILABLE:
            if self.value is not None:
                raise ValueError("UNAVAILABLE must have no value")
            validate_codes((self.cause,), "cause")
        else:
            if self.cause is not None:
                raise ValueError("AVAILABLE must have no cause")
            if self.value is None and not isinstance(self, AgeReading):
                raise ValueError("AVAILABLE must have a value")
            value = self.value
            if type(value) is dict:
                if set(value) != SIDES or any(type(k) is not str for k in value):
                    raise ValueError("notionals require exactly BID and ASK")
                object.__setattr__(self, "value", SideNotionals(value["BID"], value["ASK"]))
            elif isinstance(value, Decimal):
                validate_decimal(value, "value")
            elif type(value) is tuple:
                for item in value:
                    validate_int(item, "timestamp")
            elif value is not None and type(value) not in (int, bool, SideNotionals):
                raise ValueError("unsupported or mutable Reading value")

    @classmethod
    def available(cls, value):
        return cls(SignalStatus.AVAILABLE, value, None)

    @classmethod
    def unavailable(cls, cause):
        return cls(SignalStatus.UNAVAILABLE, None, cause)


@dataclass(frozen=True)
class AgeReading(Reading[int | None]):
    """Explicit optional-age Reading: None means no order, never unknown."""

    def __post_init__(self):
        super().__post_init__()
        if self.status is SignalStatus.AVAILABLE and self.value is not None:
            validate_int(self.value, "age")


def validate_reading(value, name, kind, nonnegative=False, optional_age=False):
    if not isinstance(value, Reading):
        raise ValueError(f"{name} must be a Reading")
    if not optional_age and isinstance(value, AgeReading):
        raise ValueError(f"{name} does not accept an optional-age Reading")
    if value.status is SignalStatus.UNAVAILABLE:
        return
    measured = value.value
    if optional_age and measured is None and isinstance(value, AgeReading):
        return
    if kind is Decimal:
        validate_decimal(measured, name, nonnegative)
    elif type(measured) is not kind:
        raise ValueError(f"{name} has the wrong value type")
    elif kind is int:
        validate_int(measured, name)


@dataclass(frozen=True)
class HealthSignal:
    state: HealthState
    cause: str | None

    def __post_init__(self):
        if not isinstance(self.state, HealthState):
            raise ValueError("state must be HealthState")
        if self.state is HealthState.UNAVAILABLE or self.cause is not None:
            validate_codes((self.cause,), "cause")


@dataclass(frozen=True)
class ControlInputs:
    manual_kill_switch: bool

    def __post_init__(self):
        if type(self.manual_kill_switch) is not bool:
            raise ValueError("manual_kill_switch must be bool")


@dataclass(frozen=True)
class PositionInputs:
    base_quantity: Reading[Decimal]
    quote_quantity: Reading[Decimal]
    mark_price: Reading[Decimal]

    def __post_init__(self):
        for field in fields(self):
            validate_reading(getattr(self, field.name), field.name, Decimal, True)
        if self.mark_price.status is SignalStatus.AVAILABLE and self.mark_price.value <= 0:
            raise ValueError("mark_price must be positive")


@dataclass(frozen=True)
class OrderInputs:
    active_order_count: Reading[int]
    active_notional_by_side: Reading[SideNotionals]
    max_proposed_order_notional_by_side: Reading[SideNotionals]
    recent_reject_timestamps_ms: Reading[tuple[int, ...]]
    oldest_pending_new_age_ms: Reading[int | None]
    oldest_cancel_pending_age_ms: Reading[int | None]

    def __post_init__(self):
        validate_reading(self.active_order_count, "active_order_count", int)
        for name in ("active_notional_by_side", "max_proposed_order_notional_by_side"):
            validate_reading(getattr(self, name), name, SideNotionals)
        validate_reading(self.recent_reject_timestamps_ms, "recent_reject_timestamps_ms", tuple)
        for name in ("oldest_pending_new_age_ms", "oldest_cancel_pending_age_ms"):
            validate_reading(getattr(self, name), name, int, optional_age=True)


@dataclass(frozen=True)
class MarketInputs:
    book_valid: Reading[bool]
    ticker_age_ms: Reading[int]
    depth_age_ms: Reading[int]
    trade_age_ms: Reading[int]
    volatility_age_ms: Reading[int]
    spread_bps: Reading[Decimal]
    volatility_bps: Reading[Decimal]

    def __post_init__(self):
        validate_reading(self.book_valid, "book_valid", bool)
        for name in ("ticker_age_ms", "depth_age_ms", "trade_age_ms", "volatility_age_ms"):
            validate_reading(getattr(self, name), name, int)
        for name in ("spread_bps", "volatility_bps"):
            validate_reading(getattr(self, name), name, Decimal, True)


@dataclass(frozen=True)
class HealthInputs:
    stream_health: HealthSignal
    reconciliation: HealthSignal
    exchange_clock_skew: HealthSignal

    def __post_init__(self):
        if any(not isinstance(getattr(self, f.name), HealthSignal) for f in fields(self)):
            raise ValueError("health inputs must be HealthSignal")


@dataclass(frozen=True)
class SessionInputs:
    baseline_realized_pnl: Decimal
    realized_pnl: Reading[Decimal]
    baseline_equity_quote: Reading[Decimal]
    equity_quote: Reading[Decimal]

    def __post_init__(self):
        validate_decimal(self.baseline_realized_pnl, "baseline_realized_pnl")
        validate_reading(self.realized_pnl, "realized_pnl", Decimal)
        for name in ("baseline_equity_quote", "equity_quote"):
            validate_reading(getattr(self, name), name, Decimal, True)


@dataclass(frozen=True)
class RiskLatch:
    phase: LatchPhase
    triggered_at_ms: int | None
    trigger_codes: tuple[str, ...]
    last_evaluated_at_ms: int | None

    def __post_init__(self):
        if not isinstance(self.phase, LatchPhase):
            raise ValueError("phase must be LatchPhase")
        for name in ("triggered_at_ms", "last_evaluated_at_ms"):
            value = getattr(self, name)
            if value is not None:
                validate_int(value, name)
        validate_codes(self.trigger_codes, "trigger_codes")
        if self.phase is LatchPhase.NORMAL:
            if self.triggered_at_ms is not None or self.trigger_codes:
                raise ValueError("NORMAL cannot contain hard-stop triggers")
        elif self.triggered_at_ms is None or not self.trigger_codes or self.last_evaluated_at_ms is None:
            raise ValueError("hard-stop latch requires trigger, codes and evaluation timestamp")
        if self.triggered_at_ms is not None and self.triggered_at_ms > self.last_evaluated_at_ms:
            raise ValueError("trigger cannot follow the last evaluation")


@dataclass(frozen=True)
class RiskInputs:
    symbol: str
    evaluated_at_ms: int
    latch: RiskLatch
    control: ControlInputs
    position: PositionInputs
    orders: OrderInputs
    market: MarketInputs
    health: HealthInputs
    session: SessionInputs

    def __post_init__(self):
        validate_text(self.symbol, "symbol")
        validate_int(self.evaluated_at_ms, "evaluated_at_ms")
        for name, kind in (("latch", RiskLatch), ("control", ControlInputs), ("position", PositionInputs),
                           ("orders", OrderInputs), ("market", MarketInputs), ("health", HealthInputs),
                           ("session", SessionInputs)):
            if not isinstance(getattr(self, name), kind):
                raise ValueError(f"{name} must be {kind.__name__}")


def validate_action_sides(action, blocked_sides):
    if not isinstance(action, RiskAction) or type(blocked_sides) is not frozenset:
        raise ValueError("action and blocked_sides must be immutable Risk values")
    if not blocked_sides <= SIDES or any(type(s) is not str for s in blocked_sides):
        raise ValueError("invalid blocked side")
    expected = 0 if action is RiskAction.ALLOW else 1 if action is RiskAction.DEGRADE else 2
    if len(blocked_sides) != expected:
        raise ValueError("action does not match blocked_sides")


@dataclass(frozen=True)
class RuleResult:
    rule_code: str
    status: RuleStatus
    action: RiskAction
    blocked_sides: frozenset[str]
    cancel_resting: bool
    reason_code: str | None
    unavailable_signal: str | None
    unavailable_causes: tuple[str, ...]

    def __post_init__(self):
        validate_codes((self.rule_code,), "rule_code")
        if not isinstance(self.status, RuleStatus):
            raise ValueError("status must be RuleStatus")
        validate_action_sides(self.action, self.blocked_sides)
        if type(self.cancel_resting) is not bool:
            raise ValueError("cancel_resting must be bool")
        if self.cancel_resting and (self.status is not RuleStatus.FAIL or self.action < RiskAction.VETO_NEW_ORDERS):
            raise ValueError("pull requires FAIL and at least VETO")
        if self.cancel_resting and self.rule_code not in ("INVALID_BOOK", "STALE_TICKER", "STALE_DEPTH", "STREAM_FAILURE"):
            raise ValueError("this rule cannot pull resting orders")
        for name in ("reason_code", "unavailable_signal"):
            if getattr(self, name) is not None:
                validate_codes((getattr(self, name),), name)
        validate_codes(self.unavailable_causes, "unavailable_causes")
        if self.status in (RuleStatus.PASS, RuleStatus.DISABLED):
            if self.action is not RiskAction.ALLOW or self.reason_code or self.unavailable_signal or self.unavailable_causes:
                raise ValueError("PASS/DISABLED cannot contribute")
        if self.status is RuleStatus.NOT_EVALUABLE:
            if self.unavailable_signal is None or not self.unavailable_causes:
                raise ValueError("NOT_EVALUABLE requires signal and causes")
        elif self.unavailable_signal is not None or self.unavailable_causes:
            raise ValueError("only NOT_EVALUABLE has unavailable data")


@dataclass(frozen=True)
class RiskDecision:
    spec_version: str
    symbol: str
    evaluated_at_ms: int
    action: RiskAction
    blocked_sides: frozenset[str]
    cancel_resting: bool
    cancel_all: bool
    reason_codes: tuple[str, ...]
    primary_reason: str | None
    unavailable_signals: tuple[str, ...]
    evaluation: tuple[RuleResult, ...]
    next_latch: RiskLatch

    def __post_init__(self):
        if self.spec_version != "RISK_ENGINE_V1":
            raise ValueError("invalid spec_version")
        validate_text(self.symbol, "symbol")
        validate_int(self.evaluated_at_ms, "evaluated_at_ms")
        validate_action_sides(self.action, self.blocked_sides)
        if type(self.cancel_all) is not bool or type(self.cancel_resting) is not bool:
            raise ValueError("cancel flags must be bool")
        if self.cancel_all != (self.action is RiskAction.HARD_STOP):
            raise ValueError("cancel_all must match HARD_STOP")
        if self.cancel_resting and self.action < RiskAction.VETO_NEW_ORDERS:
            raise ValueError("cancel_resting requires at least VETO")
        validate_codes(self.reason_codes, "reason_codes")
        validate_codes(self.unavailable_signals, "unavailable_signals")
        if self.primary_reason != (self.reason_codes[0] if self.reason_codes else None):
            raise ValueError("primary_reason must be the first reason")
        if type(self.evaluation) is not tuple or any(not isinstance(r, RuleResult) for r in self.evaluation):
            raise ValueError("evaluation must be an immutable RuleResult tuple")
        if not isinstance(self.next_latch, RiskLatch):
            raise ValueError("next_latch must be RiskLatch")
        if (self.action is RiskAction.HARD_STOP) != (self.next_latch.phase is not LatchPhase.NORMAL):
            raise ValueError("HARD_STOP must match the hard-stop latch")
