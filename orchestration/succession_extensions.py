"""Prepared, NOT APPROVED extensions of the Recovery succession contract (fail-closed).

Today Recovery admits a successor only after a CLEAN, flat, NORMAL predecessor on the same
symbol with identical Accounting (STRICT_SAME_SYMBOL). Two extensions are needed for full
autonomy; both change native contracts (Recovery lineage/certificate versions, Accounting
continuity, Risk start state), so both require an explicit operator decision and a dedicated
qualification. Until then every use raises; nothing here is wired into Recovery.

- FLAT_USDT_SUCCESSION_V1: rotate to another USDT instrument after a CLEAN flat predecessor;
  quote, realized P&L and fees carried to the Decimal digit, base 0, average cost null, only
  the symbol rebound. Needs: GENESIS succession_contract + predecessor witness, lineage row v2,
  clean certificate v5, every reader/verifier updated together (design 02, sect. 6.3).
- INVENTORY_CARRY_SUCCESSION_V1: same symbol, a predecessor that ended with residual base
  (today HALT_NOT_CLEAN, domain blocked). Needs: a native exit/carry rule owned by Risk and
  Accounting (carry base and average cost, Risk inventory limits at the successor's start,
  Quote inventory state), and a certificate that attests an open but reconciled inventory.
  An automatic liquidation is NOT a substitute and is not implemented.
"""
from dataclasses import dataclass
from decimal import Decimal


class SuccessionExtensionNotApproved(RuntimeError):
    pass


@dataclass(frozen=True)
class Extension:
    name: str
    status: str
    decision_required: str


FLAT_USDT = Extension("FLAT_USDT_SUCCESSION_V1", "PROPOSED_NOT_APPROVED",
                      "approve the cross-symbol flat USDT succession contract (Recovery GENESIS/lineage v2/certificate v5)")
INVENTORY_CARRY = Extension("INVENTORY_CARRY_SUCCESSION_V1", "PROPOSED_NOT_APPROVED",
                            "approve a native rule for residual inventory (carry with Risk/Accounting continuity, "
                            "or a Risk-owned exit), instead of a blocked domain")
APPROVED = frozenset()  # no extension is approved: every proposal below refuses


def _require_approved(extension):
    if extension.name not in APPROVED:
        raise SuccessionExtensionNotApproved(f"{extension.name}: {extension.status}; decision required: "
                                             f"{extension.decision_required}")


def flat_usdt_witness(old_final, new_symbol):
    """The proposed transform ZERO_BASE_SYMBOL_REBIND, for review only: refuses until approved."""
    _require_approved(FLAT_USDT)
    if Decimal(old_final["base_quantity"]) != 0 or old_final["average_cost"] is not None:
        raise ValueError("a flat USDT succession requires base 0 and no average cost")
    return dict(transform_id="ZERO_BASE_SYMBOL_REBIND", old_accounting=dict(old_final),
                new_accounting=dict(old_final, symbol=new_symbol))


def inventory_carry_requirements(final):
    """What a carry would have to prove natively (review aid); never a carry."""
    _require_approved(INVENTORY_CARRY)
    return dict(base_quantity=final["base_quantity"], average_cost=final["average_cost"])


def proposal_payload():
    return [dict(name=e.name, status=e.status, decision_required=e.decision_required) for e in (FLAT_USDT, INVENTORY_CARRY)]
