"""Explicit, functional Risk session ownership; no persistence or implicit reset."""

from dataclasses import dataclass
from decimal import Decimal

from accounting.accounting_files.accounting_models import AccountingState
from integration.integration_files.risk_accounting_inputs import compute_equity_quote
from integration.integration_files.risk_market_inputs import build_mark_price
from market_data.market_files.market_state import MarketState
from risk.risk_files.risk_config import RiskConfig
from risk.risk_files.risk_models import (
    ControlInputs, Reading, RiskLatch, validate_decimal, validate_reading,
)


@dataclass(frozen=True)
class RiskSessionState:
    risk_config: RiskConfig
    latch: RiskLatch
    baseline_realized_pnl: Decimal
    baseline_equity_quote: Reading[Decimal]

    def __post_init__(self) -> None:
        if not isinstance(self.risk_config, RiskConfig):
            raise ValueError("risk_config must be RiskConfig")
        if not isinstance(self.latch, RiskLatch):
            raise ValueError("latch must be RiskLatch")
        validate_decimal(self.baseline_realized_pnl, "baseline_realized_pnl")
        validate_reading(self.baseline_equity_quote, "baseline_equity_quote", Decimal, nonnegative=True)


def start_risk_session(
    accounting_state: AccountingState,
    market_state: MarketState,
    risk_config: RiskConfig,
    initial_latch: RiskLatch,
) -> RiskSessionState:
    """Measure baselines once at explicit startup, including an unavailable mark."""
    if not isinstance(accounting_state, AccountingState):
        raise ValueError("accounting_state must be AccountingState")
    if not isinstance(market_state, MarketState):
        raise ValueError("market_state must be MarketState")
    if accounting_state.symbol != market_state.symbol:
        raise ValueError("initial accounting and market symbols must agree")
    return RiskSessionState(
        risk_config, initial_latch, accounting_state.realized_pnl,
        compute_equity_quote(accounting_state, build_mark_price(market_state)),
    )


def validate_risk_mode(
    risk_session: RiskSessionState | None,
    risk_control: ControlInputs | None,
) -> bool:
    """Pure pair preflight shared by decision, closed loop and whole-plan validation."""
    if risk_session is None and risk_control is None:
        return False
    if not isinstance(risk_session, RiskSessionState):
        raise ValueError("risk_session and risk_control must both be provided and valid")
    risk_session.__post_init__()
    if not isinstance(risk_control, ControlInputs):
        raise ValueError("risk_control must be explicit ControlInputs")
    return True
