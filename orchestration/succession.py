"""Succession backends: how a domain's history admits the next session. One interface, swappable.

- NativeStrictSuccession (default): Recovery's released contract in the one persistent root
  (STRICT_SAME_SYMBOL, CLEAN flat predecessor, identical Accounting).
- NativeExtendedSuccession (opt-in, PAPER_FIXTURE only until released): Recovery's own opt-in
  succession contract (recovery_files/succession_contract.py): INVENTORY_CARRY after a
  CLEAN_WITH_INVENTORY predecessor on the same instrument, FLAT_USDT_REBIND after a CLEAN flat one.
  Recovery decides; this backend only asks it (inspect_successor, read-only) and declares the contract.

Both apply the campaign loss budget on mark-to-market equity: cash + base * a prudent mark (best bid for
a long base) that must be fresh at decision time; an inventory without a fresh mark refuses new launches.
Holds are BLOCKED_INVENTORY or QUARANTINED; nothing is ever repaired, liquidated or reset here.
"""
from decimal import Decimal

from orchestration.contracts import ContractError
from orchestration.portfolio import inspect, succession_gate
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.fresh_session import FreshSessionError, inspect_successor

LOSS_EXHAUSTED = "CAMPAIGN_LOSS_BUDGET_EXHAUSTED"


def equity_check(view, marks, now_ms, budget):
    """None when within budget; otherwise the refusing gate. Equity = cash + base * fresh best bid."""
    if budget is None or not view["sessions"]:
        return None
    head, first = view["head_accounting"], view["sessions"][0]["initial_accounting"]
    capital = Decimal(first["quote_quantity"])  # every domain starts flat (Recovery admits no other first GENESIS)
    base = Decimal(head["base_quantity"])
    equity = Decimal(head["quote_quantity"])
    evidence = dict(capital=str(capital), cash=head["quote_quantity"], base=head["base_quantity"], mark=None)
    if base:
        mark = (marks or {}).get(view["symbol"])
        if (mark is None or mark.get("bid") is None or mark["bid"] <= 0
                or not 0 <= now_ms - mark["observed_at_ms"] <= budget["max_mark_age_ms"]):
            return dict(status="FAIL", reasons=["CAMPAIGN_EQUITY_MARK_UNAVAILABLE"], evidence=evidence)
        equity += base * Decimal(str(mark["bid"]))
        evidence["mark"] = dict(mark, valuation="BEST_BID_PRUDENT_FOR_LONG_BASE")
    evidence.update(equity=str(equity), loss=str(capital - equity), budget=budget["max_loss_quote"])
    if capital - equity >= Decimal(budget["max_loss_quote"]):
        return dict(status="FAIL", reasons=[LOSS_EXHAUSTED], evidence=evidence)
    return None


def _hold(status):
    if status in ("EMPTY", "READY"):
        return None
    if status in ("BLOCKED_RESIDUAL_INVENTORY", "READY_WITH_INVENTORY"):
        return "BLOCKED_INVENTORY"
    return "QUARANTINED"


class NativeStrictSuccession:
    name = "NATIVE_STRICT_SAME_SYMBOL"
    contract = None

    def __init__(self, domain, risk_config, *, loss_budget=None):
        self.domain, self.risk_config, self.loss_budget = domain, risk_config, loss_budget

    def view(self):
        return inspect(self.domain.recovery_root, self.risk_config)

    def hold(self, status):
        return _hold(status)

    def boot_hold(self, view):
        hold = self.hold(view["status"])
        if hold == "BLOCKED_INVENTORY":
            return hold, ["RESIDUAL_INVENTORY_REQUIRES_DECISION", "DOMAIN_" + view["status"]]
        return (hold, ["DOMAIN_" + view["status"]] + view["problems"][:6]) if hold else (None, [])

    def gate(self, view, symbol, *, initial_quote, risk_config, fee_schedule, mode, marks=None, now_ms=0):
        budget = equity_check(view, marks, now_ms, self.loss_budget)
        if budget is not None:
            return budget, None, None
        gate, accounting = succession_gate(view, symbol, initial_quote=initial_quote, risk_config=risk_config,
                                           fee_schedule=fee_schedule, mode=mode)
        transform = None if accounting is None else ("EMPTY_DOMAIN" if view["status"] == "EMPTY" else "STRICT_SAME_SYMBOL")
        return gate, accounting, transform

    def root(self, decision_id):
        return self.domain.recovery_root

    def sessions_before(self, view):
        return [row["session_id"] for row in view["sessions"]]

    def fingerprint(self, view):
        return view["status"], view["head_accounting"]

    def closed(self, *, report, root, launch_key):
        view = self.view()
        return view, self.hold(view["status"])


class NativeExtendedSuccession(NativeStrictSuccession):
    name = "NATIVE_SUCCESSION_CONTRACT_V1_OFFLINE"

    def __init__(self, domain, risk_config, policy, *, loss_budget=None):
        super().__init__(domain, risk_config, loss_budget=loss_budget)
        if type(policy) is not dict or set(policy) != {"inventory_carry", "flat_usdt_rebind"} \
                or any(type(v) is not bool for v in policy.values()) or not any(policy.values()):
            raise ContractError("succession_extension must enable inventory_carry and/or flat_usdt_rebind (bool)")
        self.policy = policy
        self.contract = dict(version=1, **policy)  # declared in every new GENESIS of this campaign

    def hold(self, status):
        if status == "READY_WITH_INVENTORY" and self.policy["inventory_carry"]:
            return None
        return _hold(status)

    def gate(self, view, symbol, *, initial_quote, risk_config, fee_schedule, mode, marks=None, now_ms=0):
        from research.run_mexc_supervised_paper import SUCCESSION_CONTRACT_RELEASED
        if mode != "PAPER_FIXTURE" and not SUCCESSION_CONTRACT_RELEASED:
            raise ContractError("SUCCESSION_EXTENSION_IS_OFFLINE_ONLY")
        budget = equity_check(view, marks, now_ms, self.loss_budget)
        if budget is not None:
            return budget, None, None
        status, head = view["status"], view["head_accounting"]
        if status == "EMPTY":
            accounting, transform = dict(symbol=symbol, base_quantity="0", quote_quantity=str(initial_quote),
                                         average_cost=None, realized_pnl="0", fees_paid_quote="0"), "EMPTY_DOMAIN"
        elif status == "READY_WITH_INVENTORY" and self.policy["inventory_carry"]:
            if view["symbol"] != symbol:
                return dict(status="FAIL", reasons=["INVENTORY_OPEN_NO_ROTATION"], evidence=None), None, None
            accounting, transform = dict(head), "INVENTORY_CARRY"
        elif status == "READY" and view["symbol"] == symbol:
            accounting, transform = dict(head), "STRICT_SAME_SYMBOL"
        elif status == "READY" and self.policy["flat_usdt_rebind"]:
            accounting, transform = dict(head, symbol=symbol), "FLAT_USDT_REBIND"
        elif status == "READY":
            return dict(status="FAIL", reasons=["FLAT_USDT_REBIND_NOT_ENABLED"], evidence=None), None, None
        else:
            return dict(status="FAIL", reasons=["DOMAIN_" + status] + view["problems"][:6], evidence=None), None, None
        try:  # Recovery itself, read-only, with the contract the successor will declare
            inspect_successor(self.domain.recovery_root, risk_config, codec.accounting(accounting), fee_schedule,
                              self.contract)
        except FreshSessionError as error:
            return dict(status="FAIL", reasons=["NATIVE_SUCCESSION_REFUSED: " + str(error)], evidence=None), None, None
        return dict(status="PASS", reasons=[], evidence=dict(transform=transform, contract=self.contract)), accounting, transform
