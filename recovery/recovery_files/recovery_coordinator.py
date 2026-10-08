"""One supervised Paper entry point, gated before any execution side effects."""

from accounting.accounting_files.accounting_models import AccountingState, FeeSchedule
from integration.integration_files import paper_closed_loop as _paper_closed_loop
from integration.integration_files.risk_session_state import RiskSessionState
from market_data.market_files.market_state import MarketState
from oms.oms_files.audit_trail import AuditTrail
from oms.oms_files.command_preparer import ClientOrderIdGenerator
from oms.oms_files.order_normalizer import ExecutionConstraints
from oms.oms_files.order_store import OrderStore
from paper_execution.paper_files.oms_paper_adapter import LocalTimeGuard, PaperLatencyConfig
from paper_execution.paper_files.paper_exchange import PaperExchange
from quote_engine.quote_files.inventory import InventoryConfig
from quote_engine.quote_files.quote_engine import InstrumentConstraints, QuoteConfig
from quote_engine.quote_files.sizing import SizingConfig
from quote_engine.quote_files.volatility import VolatilityConfig
from recovery.recovery_files.recovery_gate import RecoveryGate, RecoveryState, RecoveryTransitionError
from risk.risk_files.risk_models import ControlInputs


class RecoveryCoordinator:
    """Own one gate for a runtime used exclusively by one serial caller.

    The caller must route operational calls through this instance, supply the
    same coherent runtime owners, and retain returned Accounting/dedup/Risk
    snapshots when operation becomes available. Direct frozen/legacy calls
    bypass this contract. No cross-process ownership or locking is enforced.
    Recovery authorization is unavailable; no Risk session or latch is recreated.
    """

    __slots__ = ("__gate",)

    def __init__(self) -> None:
        if hasattr(self, "_RecoveryCoordinator__gate"):
            raise RecoveryTransitionError("RecoveryCoordinator is already initialized")
        self.__gate = RecoveryGate()

    @property
    def state(self) -> RecoveryState:
        return self.__gate.state

    @property
    def is_open(self) -> bool:
        return self.__gate.is_open

    def transition_to(self, target: RecoveryState) -> None:
        """Record a closed supervision phase using the owned gate's rules."""
        self.__gate.transition_to(target)

    def run_paper_step(
        self,
        *,
        risk_session: RiskSessionState,
        risk_control: ControlInputs,
        market_state: MarketState,
        accounting_state: AccountingState,
        processed_fill_ids: frozenset[str],
        order_store: OrderStore,
        fee_schedule: FeeSchedule,
        quote_config: QuoteConfig,
        instrument_constraints: InstrumentConstraints,
        execution_constraints: ExecutionConstraints,
        inventory_config: InventoryConfig,
        id_generator: ClientOrderIdGenerator,
        audit_trail: AuditTrail,
        paper_exchange: PaperExchange,
        latency_config: PaperLatencyConfig,
        local_time_guard: LocalTimeGuard,
        decision_id: str,
        decision_processed_at_ms: int,
        feedback_processed_at_ms: int,
        target_exchange_ms: int,
        volatility_config: VolatilityConfig | None = None,
        sizing_config: SizingConfig | None = None,
    ) -> _paper_closed_loop.PaperClosedLoopStepResult:
        """Check the gate first, then require explicit Risk-enabled delegation.

        Every call is refused while authoritative Recovery sources are missing.
        No safety CANCEL, scheduling, retry or legacy alternative is provided.
        Journal callbacks are intentionally absent from this public API. Future
        authorized operation must use an owned journal and internal callbacks.
        """
        self.__gate.require_running()
        if risk_session is None or risk_control is None:
            raise ValueError("Recovery requires explicit Risk-enabled mode")
        return _paper_closed_loop.run_paper_closed_loop_step(
            market_state=market_state,
            accounting_state=accounting_state,
            processed_fill_ids=processed_fill_ids,
            order_store=order_store,
            fee_schedule=fee_schedule,
            quote_config=quote_config,
            instrument_constraints=instrument_constraints,
            execution_constraints=execution_constraints,
            inventory_config=inventory_config,
            id_generator=id_generator,
            audit_trail=audit_trail,
            paper_exchange=paper_exchange,
            latency_config=latency_config,
            local_time_guard=local_time_guard,
            decision_id=decision_id,
            decision_processed_at_ms=decision_processed_at_ms,
            feedback_processed_at_ms=feedback_processed_at_ms,
            target_exchange_ms=target_exchange_ms,
            volatility_config=volatility_config,
            sizing_config=sizing_config,
            risk_session=risk_session,
            risk_control=risk_control,
        )
