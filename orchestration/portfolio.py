"""Portfolio reconciliation and succession status of the persistent Recovery domain (read-only).

The domain's Accounting chain is the ledger: GENESIS initial balances, final balances certified
by the clean halt (or replayed from the last checkpoint when the halt was not clean), and the
native rule that a successor starts exactly from its predecessor's final balances. Nothing here
writes the domain, resets a balance, liquidates inventory or chooses a new root.

Succession today (Recovery contract, unchanged): STRICT_SAME_SYMBOL, predecessor CLEAN, flat,
NORMAL, same fee and Risk configuration. Residual inventory, a non-clean halt, a quarantine or an
orphan session BLOCK the domain: the orchestrator stops and reports, it never restarts around it.
Cross-symbol (flat USDT) and inventory-carry successions are prepared in succession_extensions.py
and refused until approved and qualified.
"""
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

from orchestration import succession_extensions
from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import JournalRecord, fetch_record, read_only_journal_uri
from recovery.recovery_files.fresh_session import (FreshSessionError, halt_certificate, inspect_successor,
                                                   verify_halted_session_offline)
from recovery.recovery_files.succession_contract import INVENTORY_HALT_FILE, INVENTORY_OUTCOME, link_refusal
from recovery.recovery_files.session_lineage import LINEAGE_FILE
from recovery.recovery_files.state_bridge import RecoveryIncompleteError, RecoveryStateError
from recovery.recovery_files.streaming_replay import replay_journal

STATUSES = ("EMPTY", "READY", "READY_WITH_INVENTORY", "BLOCKED_RESIDUAL_INVENTORY", "BLOCKED_UNRESOLVED",
            "BLOCKED_INCONSISTENT")


def _decimal(value):
    return None if value is None else Decimal(value)


def partition_virtual_capital(total_quote, symbols, max_pairs, per_pair_cap):
    """Disjoint quote buckets for a frozen multi-pair Paper shortlist; remainder stays idle.

    This does not alter the existing same-symbol succession/recovery contract.
    No inventory is transferred or liquidated when the ranking changes.
    """
    if type(total_quote) is not Decimal or type(per_pair_cap) is not Decimal:
        raise ValueError('exact virtual quote amounts required')
    if not total_quote.is_finite() or not per_pair_cap.is_finite() or min(total_quote,per_pair_cap)<=0:
        raise ValueError('positive finite capital required')
    if type(max_pairs) is not int or max_pairs<1 or len(set(symbols))!=len(symbols):
        raise ValueError('distinct symbols and positive portfolio limit required')
    selected=list(symbols)[:max_pairs]
    if not selected:return dict(allocations={},idle_quote=total_quote)
    from decimal import ROUND_FLOOR
    share=min(per_pair_cap,total_quote/len(selected)).quantize(Decimal('.01'),rounding=ROUND_FLOOR)
    return dict(allocations={s:share for s in selected},idle_quote=total_quote-share*len(selected))


def reconcile(initial, final):
    """Exact Accounting identity of one session (flat or carried start).

    Fees are inside cash flows and realized P&L (accounting_models), and the average cost carries the
    cost basis: quote change + cost-basis change == realized P&L change, within one unit of the stored
    average costs' last digit times the base (exact when flat).
    """
    i = {k: _decimal(v) if k != "symbol" else v for k, v in initial.items()}
    f = {k: _decimal(v) if k != "symbol" else v for k, v in final.items()}
    problems = []
    if f["symbol"] != i["symbol"]:
        problems.append("SESSION_SYMBOL_CHANGED")
    if f["base_quantity"] < 0 or f["quote_quantity"] < 0:
        problems.append("NEGATIVE_BALANCE")
    if (f["base_quantity"] == 0) != (f["average_cost"] is None):
        problems.append("AVERAGE_COST_INCONSISTENT")
    if f["fees_paid_quote"] < i["fees_paid_quote"]:
        problems.append("FEES_DECREASED")
    if (i["base_quantity"] == 0) != (i["average_cost"] is None):
        problems.append("AVERAGE_COST_INCONSISTENT")
    inventory_cost = f["base_quantity"] * (f["average_cost"] or Decimal(0))
    initial_cost = i["base_quantity"] * (i["average_cost"] or Decimal(0))
    quote_change = f["quote_quantity"] - i["quote_quantity"]
    realized_change = f["realized_pnl"] - i["realized_pnl"]
    # Stored average costs have finite precision: the identity holds within base * one unit of their last
    # digit, and exactly when flat. Anything beyond is a mismatch, never repaired.
    tolerance = sum((q * Decimal(1).scaleb(a.as_tuple().exponent) for q, a in
                     ((f["base_quantity"], f["average_cost"]), (i["base_quantity"], i["average_cost"])) if a is not None),
                    Decimal(0))
    if not problems and abs(quote_change + inventory_cost - initial_cost - realized_change) > tolerance:
        problems.append("ACCOUNTING_IDENTITY_DIFFERS")
    return dict(status="RECONCILED" if not problems else "MISMATCH", problems=problems,
                quote_change=str(quote_change), realized_pnl_change=str(realized_change),
                fees_change=str(f["fees_paid_quote"] - i["fees_paid_quote"]),
                residual_base=str(f["base_quantity"]), inventory_cost_basis=str(inventory_cost),
                mark="NOT_EVALUATED")


def _session(directory, config):
    """One session's verified facts: state, initial and final Accounting, reconciliation."""
    path = directory / "journal.sqlite3"
    with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
        genesis = fetch_record(connection, 1)
    payload = json.loads(genesis.payload_json)
    initial = payload["initial_state"]["accounting"]
    certified = (directory / "clean_halt.json").is_file() or (directory / INVENTORY_HALT_FILE).is_file()
    row = dict(session_id=genesis.session_id, directory=str(directory), symbol=initial["symbol"],
               initial_accounting=initial, problems=[], contract=payload["configuration"].get("succession_contract"))
    if certified and not (directory / "quarantine.json").exists():
        try:
            data = halt_certificate(directory)
        except FreshSessionError as error:
            row.update(state="UNVERIFIABLE", final_accounting=None, problems=["HALT_CERTIFICATE_INVALID: " + str(error)])
            return row
        row["certificate_version"] = data.get("version")
        if data.get("version") in (3, 4, 5):
            try:
                verify_halted_session_offline(directory, config)  # independent full replay vs the seal/witness
            except (FreshSessionError, RecoveryStateError, ValueError) as error:
                row.update(state="UNVERIFIABLE", final_accounting=None, problems=["OFFLINE_HALT_VERIFICATION_FAILED: " + str(error)])
                return row
            row.update(state=INVENTORY_OUTCOME if data["version"] == 5 else "CLEAN",
                       final_accounting=data["final_witness"]["working_set"]["accounting"])
        elif JournalRecord(**data["last_record"]) == genesis:
            row.update(state="CLEAN", final_accounting=initial)  # GENESIS-only (execution-disabled): no cycle
        else:
            row.update(state="CLEAN", final_accounting=codec.accounting_payload(
                replay_journal(path, config, verified_genesis=genesis).accounting_state))
    else:
        row["state"] = "QUARANTINED" if (directory / "quarantine.json").exists() else "NOT_CLEAN"
        try:
            replay = replay_journal(path, config, verified_genesis=genesis, allow_incomplete=True)
            row.update(final_accounting=codec.accounting_payload(replay.accounting_state),
                       unresolved_tail=len(replay.tail_records))
        except RecoveryIncompleteError:
            row.update(final_accounting=initial, unresolved_tail=None)  # no completed checkpoint
        except (RecoveryStateError, ValueError) as error:
            row.update(final_accounting=None, problems=["REPLAY_FAILED: " + str(error)])
            return row
    row["reconciliation"] = reconcile(initial, row["final_accounting"])
    return row


def inspect_domain(recovery_root, risk_config):
    """The whole domain in lineage order, its status, and the head balances a successor must start from."""
    root = Path(recovery_root)
    lineage = []
    if (root / LINEAGE_FILE).is_file():
        lineage = [json.loads(line) for line in (root / LINEAGE_FILE).read_bytes().splitlines()]
    known = {link["session_id"] for link in lineage}
    problems = []
    for entry in root.iterdir():
        if entry.name in (".ownership.lock", LINEAGE_FILE):
            continue
        if not (entry.is_dir() and not entry.is_symlink() and entry.name.startswith("session-")):
            problems.append("UNRECOGNIZED_DOMAIN_ENTRY:" + entry.name)
        elif entry.name[len("session-"):] not in known:
            problems.append("ORPHAN_SESSION_WITHOUT_LINEAGE:" + entry.name)
    sessions = []
    for link in lineage:
        directory = root / ("session-" + link["session_id"])
        if not directory.is_dir():
            problems.append("LINEAGE_SESSION_MISSING:" + link["session_id"])
            continue
        sessions.append(_session(directory, risk_config))
    for previous, current in zip(sessions, sessions[1:]):
        # The native rule, with the contract the successor's GENESIS declared (STRICT when absent).
        if previous["final_accounting"] is None or link_refusal(previous["final_accounting"], previous["state"],
                                                                current["initial_accounting"], current["contract"]):
            problems.append("ACCOUNTING_CHAIN_BREAK:" + current["session_id"])
    for row in sessions:
        problems += [f"{row['session_id']}:{p}" for p in row["problems"]]
        if row.get("reconciliation", {}).get("status") == "MISMATCH":
            problems.append(f"{row['session_id']}:RECONCILIATION_MISMATCH")
    head = sessions[-1] if sessions else None
    if head is None and not problems:
        status = "EMPTY"
    elif head is not None and head["state"] not in ("CLEAN", INVENTORY_OUTCOME) and head["final_accounting"] is not None \
            and Decimal(head["final_accounting"]["base_quantity"]) != 0:
        status = "BLOCKED_RESIDUAL_INVENTORY"
    elif problems and any("CHAIN_BREAK" in p or "MISMATCH" in p for p in problems):
        status = "BLOCKED_INCONSISTENT"
    elif problems or any(row["state"] not in ("CLEAN", INVENTORY_OUTCOME) for row in sessions):
        status = "BLOCKED_UNRESOLVED"
    elif head["state"] == INVENTORY_OUTCOME:
        status = "READY_WITH_INVENTORY"  # certified, reconciled inventory: only an inventory-carry successor
    else:
        status = "READY"
    return dict(status=status, problems=problems, sessions=sessions,
                symbol=None if not sessions else sessions[0]["symbol"],
                head_accounting=None if head is None else head["final_accounting"],
                residual_inventory=None if status not in ("BLOCKED_RESIDUAL_INVENTORY", "READY_WITH_INVENTORY") else dict(
                    symbol=head["symbol"], base_quantity=head["final_accounting"]["base_quantity"],
                    average_cost=head["final_accounting"]["average_cost"],
                    cost_basis=head["reconciliation"]["inventory_cost_basis"], mark="NOT_EVALUATED",
                    certified=status == "READY_WITH_INVENTORY",
                    resolution=("INVENTORY_CARRY_SUCCESSOR_ONLY" if status == "READY_WITH_INVENTORY"
                                else "OPERATOR_DECISION_REQUIRED: " + succession_extensions.INVENTORY_CARRY.status)))


def succession_gate(portfolio, symbol, *, initial_quote, risk_config, fee_schedule, mode):
    """Operational gate for one candidate: may a session on `symbol` follow this domain's history?

    Returns the gate and, when it passes, the exact initial Accounting the plan must declare.
    The native Recovery check (inspect_successor) confirms it read-only; GENESIS re-checks under lease.
    """
    if mode == "RESEARCH":
        return dict(status="PASS", reasons=[], evidence=dict(succession="NOT_APPLICABLE_NO_SESSION")), None
    status = portfolio["status"]
    if status == "EMPTY":
        accounting = dict(symbol=symbol, base_quantity="0", quote_quantity=str(initial_quote), average_cost=None,
                          realized_pnl="0", fees_paid_quote="0")
    elif status == "READY":
        if portfolio["symbol"] != symbol:
            reason = "CROSS_SYMBOL_SUCCESSION_REQUIRES_RECOVERY_EXTENSION:" + succession_extensions.FLAT_USDT.status
            return dict(status="FAIL", reasons=[reason], evidence=dict(domain_symbol=portfolio["symbol"])), None
        accounting = dict(portfolio["head_accounting"])
    else:
        reasons = ["DOMAIN_" + status] + portfolio["problems"][:8]
        return dict(status="FAIL", reasons=reasons, evidence=dict(residual_inventory=portfolio["residual_inventory"])), None
    try:
        inspect_successor(portfolio_root(portfolio), risk_config, codec.accounting(accounting), fee_schedule)
    except FreshSessionError as error:
        return dict(status="FAIL", reasons=["NATIVE_SUCCESSION_REFUSED: " + str(error)], evidence=None), None
    return dict(status="PASS", reasons=[], evidence=dict(succession="STRICT_SAME_SYMBOL" if status == "READY"
                                                         else "EMPTY_DOMAIN", initial_accounting=accounting)), accounting


def portfolio_root(portfolio):
    return portfolio["recovery_root"]


def inspect(recovery_root, risk_config):
    value = inspect_domain(recovery_root, risk_config)
    value["recovery_root"] = str(Path(recovery_root))
    return value
