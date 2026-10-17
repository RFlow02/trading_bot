"""Opt-in succession contract (OFFLINE-QUALIFIABLE, NOT RELEASED): inventory carry and flat USDT rebind.

Declared once in a multi-epoch session's GENESIS configuration (`succession_contract`), so the
journal, its fingerprint and the lineage digest bind it. Without it nothing changes: STRICT
succession, flat clean halt, certificates v1..v4, byte-identical GENESIS.

{"version": 1, "inventory_carry": bool, "flat_usdt_rebind": bool}

- inventory_carry: this session MAY end CLEAN_WITH_INVENTORY (certificate v5, inventory_halt.json:
  orders terminal, no Paper event pending, Paper not failed, latch NORMAL, journal sealed, base > 0),
  and MAY start from a CLEAN_WITH_INVENTORY predecessor on the same instrument with that predecessor's
  final Accounting exactly (base, average cost, cash, realized P&L, fees). No liquidation, no reset.
- flat_usdt_rebind: this session MAY start on another instrument after a CLEAN, flat predecessor, with
  that predecessor's final Accounting exactly except the symbol (base 0, average cost null; cash,
  realized P&L and fees identical to the last Decimal digit).

CLEAN_WITH_INVENTORY is a distinct terminal outcome, never CLEAN: a successor without a contract
refuses it (its domain stays blocked), and nothing here relaxes Risk, Health, Clock or venue limits.
Whether a public runner may declare a contract is a separate, unapproved decision: the public plan
schema has no field for it.
"""
from decimal import Decimal

KEYS = {"version", "inventory_carry", "flat_usdt_rebind"}
INVENTORY_HALT_FILE = "inventory_halt.json"
INVENTORY_OUTCOME = "CLEAN_WITH_INVENTORY"
TERMINAL_STATUSES = ("FILLED", "CANCELLED", "REJECTED")


class SuccessionContractError(ValueError):
    pass


def validate_contract(value):
    if type(value) is not dict or set(value) != KEYS or value["version"] != 1 \
            or type(value["inventory_carry"]) is not bool or type(value["flat_usdt_rebind"]) is not bool:
        raise SuccessionContractError("succession contract must be exactly {version: 1, inventory_carry: bool, "
                                      "flat_usdt_rebind: bool}")
    if not (value["inventory_carry"] or value["flat_usdt_rebind"]):
        raise SuccessionContractError("a succession contract enables at least one extension (omit it otherwise)")
    return value


def _flat(accounting):
    return Decimal(accounting["base_quantity"]) == 0 and accounting["average_cost"] is None


def link_refusal(previous_final, previous_outcome, initial, contract):
    """None when `initial` may follow `previous_final` under the successor's `contract` (None = STRICT)."""
    inventory = previous_outcome == INVENTORY_OUTCOME
    if initial == previous_final:
        if inventory and not (contract and contract["inventory_carry"]):
            return "an inventory predecessor requires an inventory-carry successor"
        return None
    if contract and contract["flat_usdt_rebind"] and not inventory and _flat(previous_final) \
            and initial["symbol"] != previous_final["symbol"] and initial == dict(previous_final, symbol=initial["symbol"]):
        return None
    return "new accounting must explicitly preserve immediate predecessor balances"
