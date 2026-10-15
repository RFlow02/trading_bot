"""Checkpoint v3 primitives: working set plus verifiable accumulators (G2).

Pure functions shared by the online writer and the offline full replay, so the
two can only differ in WHERE their inputs come from, never in how they are
encoded, chained or checked.

Chains: H_k = SHA256(domain || 0x00 || H_(k-1) || len_u64_be(c_k) || c_k), where
c_k is the canonical JSON (durable_journal._canonical_payload) of record k, the
domain is a fixed ASCII tag per accumulator and H_0 = 64 zero hex digits. The
length prefix delimits records; the domain separates accumulators.

Closed history: an append-only log of RETIRE/REOPEN records. RETIRE moves a
terminal, not cancel-pending order out of the per-checkpoint working set and
carries its exact canonical payload. REOPEN brings back a retired order whose
projected payload changed (e.g. the late fill a CANCELLED order still allows).
Retirement is a representation change only: owners keep every order.
"""

import hashlib

from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import _canonical_payload
from recovery.recovery_files.prepared_batch_journal import _order


VERSION = 3
SCHEMA = "STARK_RECOVERY_OWNERS_V3"
EMPTY_CHAIN = "0" * 64
AUDIT_DOMAIN = b"STARK/G2/AUDIT/V3"
CLOSED_DOMAIN = b"STARK/G2/CLOSED/V3"
FILLS_DOMAIN = b"STARK/G2/FILLS/V3"
TERMINAL_STATUSES = ("FILLED", "CANCELLED", "REJECTED")
RECORD_KINDS = ("RETIRE", "REOPEN")


class CheckpointV3Error(ValueError):
    """v3 accumulator, retirement or witness evidence is inconsistent."""


def _require(condition, message):
    if not condition:
        raise CheckpointV3Error(message)


def is_chain(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def chain(previous, domain, payload):
    _require(is_chain(previous), "invalid chain value")
    data = _canonical_payload(payload).encode("utf-8")
    return hashlib.sha256(domain + b"\x00" + bytes.fromhex(previous) + len(data).to_bytes(8, "big") + data).hexdigest()


def chain_all(previous, domain, payloads):
    for payload in payloads:
        previous = chain(previous, domain, payload)
    return previous


def fill_record(fill_id):
    return dict(fill_id=fill_id)


def closed_record(kind, order_payload):
    return dict(kind=kind, client_order_id=order_payload["client_order_id"], order=order_payload)


def validate_closed_record(record):
    _require(type(record) is dict and set(record) == {"kind", "client_order_id", "order"}
             and record["kind"] in RECORD_KINDS and type(record["order"]) is dict
             and record["order"].get("client_order_id") == record["client_order_id"]
             and type(record["client_order_id"]) is str, "invalid closed-history record")
    # The payload must decode to a complete OrderState and re-encode identically.
    _require(_order(codec.order(record["order"])) == record["order"], "noncanonical closed-history order")


def retirable(order):
    """Terminal OMS lifecycle with no CANCEL request outstanding."""
    return order.status.value in TERMINAL_STATUSES and not order.cancel_pending


def apply_closed_records(store, retired, records, touched):
    """Apply one checkpoint's closed-history delta to projected owners.

    store: projected OrderStore at the checkpoint boundary; retired: cid ->
    payload, updated in place; touched: client IDs mutated in this cycle.
    Every RETIRE carries the exact current payload of a retirable working order;
    every REOPEN the changed current payload of a retired order. A retired order
    touched in this cycle must be either unchanged or reopened here.
    """
    seen = set()
    for record in records:
        validate_closed_record(record)
        cid = record["client_order_id"]
        _require(cid not in seen, "client order repeated in one closed-history delta")
        seen.add(cid)
        order = store.get_by_client_id(cid)
        _require(order is not None and _order(order) == record["order"], "closed-history record differs from owners")
        if record["kind"] == "RETIRE":
            _require(cid not in retired and retirable(order) and cid not in touched,
                     "premature or repeated retirement")
            retired[cid] = record["order"]
        else:
            _require(cid in retired and retired[cid] != record["order"], "REOPEN of an order that is not changed and retired")
            del retired[cid]
    for cid in touched:
        if cid in retired and cid not in seen:
            order = store.get_by_client_id(cid)
            _require(order is not None and _order(order) == retired[cid], "retired order changed without REOPEN")


def owners_witness(*, orders, exchange_index, accounting, risk_session, id_generator, last_local_ms,
                   audit, closed, fills):
    """Canonical v3 owner witness. orders/exchange_index: working set only."""
    return dict(schema=SCHEMA, working_set=dict(orders=orders, exchange_index=exchange_index, accounting=accounting,
                risk_session=risk_session, id_generator=id_generator, last_local_ms=last_local_ms),
                audit=dict(count=audit[0], chain=audit[1]), closed=dict(count=closed[0], chain=closed[1]),
                fills=dict(count=fills[0], chain=fills[1]))


def working_set_view(store, working_ids):
    """Canonical working-set orders and exchange index, in client-ID order."""
    orders, index = [], {}
    for cid in sorted(working_ids):
        order = store.orders_by_client_id[cid]
        orders.append(_order(order))
        if order.exchange_order_id is not None:
            index[order.exchange_order_id] = cid
    return orders, dict(sorted(index.items()))
