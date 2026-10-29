"""Spot account reconciliation (docs/LIVE_EXECUTION/PLAN.md, phase P1).

Between two snapshots every token's balance change must equal the spot fills' exact cash flows plus the spot side
of the non-funding ledger updates. What does not add up is reported per token, never absorbed: a live executor
halts on any unexplained difference. Exchange times bound each snapshot's reads; an event that falls inside a
snapshot's read interval (plus a margin) makes the window ambiguous, to be re-read, not guessed.
"""
from collections import Counter
from decimal import Decimal

EDGE_MS = 1_000              # exchangeStatus trails the request by ~0.2-0.3 s: widen each read interval by 1 s
TOLERANCE = Decimal('1e-8')


def fill_flows(fills, instruments):
    """Exact per-token cash flows of spot fills (as accounting's SpotFillLedger: the fee in its own token)."""
    flows = Counter()
    for f in fills:
        sign, pair = (1 if f.side == 'BUY' else -1), instruments[f.coin]
        flows[pair.base] += sign*f.size
        flows[pair.quote] -= sign*f.price*f.size
        flows[f.fee_token] -= f.fee
    return flows


def ledger_flows(rows, address):
    """Spot-side flows of non-funding ledger updates: spotTransfer (in or out, by token) and accountClassTransfer
    (USDC between perp and spot). Every other type, or a transfer with a fee, is returned as unclassified."""
    flows, unclassified = Counter(), []
    for row in rows:
        d = row['delta']
        kind = d.get('type')
        if kind == 'accountClassTransfer' and type(d.get('toPerp')) is bool and type(d.get('usdc')) is str:
            flows['USDC'] += -Decimal(d['usdc']) if d['toPerp'] else Decimal(d['usdc'])
        elif kind == 'spotTransfer' and type(d.get('token')) is str and type(d.get('amount')) is str \
                and Decimal(d.get('fee') or '0') == 0:
            amount = Decimal(d['amount'])
            if str(d.get('user', '')).lower() == address:
                flows[d['token']] -= amount
            if str(d.get('destination', '')).lower() == address:
                flows[d['token']] += amount
        else:
            unclassified.append(row)
    return flows, unclassified


def window_events(before, after, fills, ledger):
    """Events strictly between the two snapshots' read intervals, and those inside either interval (ambiguous)."""
    lo, hi = before.last_ms + EDGE_MS, after.first_ms - EDGE_MS
    inside = lambda t: lo < t < hi
    edge = lambda t: before.first_ms - EDGE_MS <= t <= lo or hi <= t <= after.last_ms + EDGE_MS
    between_fills = [f for f in fills if inside(f.time_ms)]
    between_ledger = [r for r in ledger if inside(r['time'])]
    ambiguous = [f for f in fills if edge(f.time_ms)] + [r for r in ledger if edge(r['time'])]
    return between_fills, between_ledger, ambiguous


def reconcile(before, after, fills, ledger, instruments):
    """dict(status, unexplained, ...): OK when every token's change is explained, AMBIGUOUS when an event falls in
    a snapshot's read interval (re-read), UNEXPLAINED otherwise."""
    if after.address != before.address or after.first_ms <= before.last_ms:
        raise ValueError('snapshots of one account, in time order, are required')
    between_fills, between_ledger, ambiguous = window_events(before, after, fills, ledger)
    flows = fill_flows(between_fills, instruments)
    moved, unclassified = ledger_flows(between_ledger, before.address)
    flows.update(moved)
    tokens = set(before.balances) | set(after.balances) | set(flows)
    unexplained = {}
    for token in sorted(tokens):
        diff = after.balances.get(token, Decimal(0)) - before.balances.get(token, Decimal(0)) - flows.get(token, 0)
        if abs(diff) > TOLERANCE:
            unexplained[token] = str(diff)
    status = 'AMBIGUOUS' if ambiguous else 'UNEXPLAINED' if unexplained else 'OK'
    return dict(status=status, from_ms=before.last_ms, to_ms=after.first_ms, fills=len(between_fills),
                ledger_updates=len(between_ledger), unclassified=unclassified, ambiguous=len(ambiguous),
                flows={k: str(v) for k, v in sorted(flows.items()) if v}, unexplained=unexplained)


def compare_orders(expected, snapshot):
    """The bot's expected resting orders {oid: (coin, side, price, size)} against the exchange's open orders."""
    actual = {o.oid: (o.coin, o.side, o.price, o.size) for o in snapshot.open_orders}
    return dict(missing=sorted(set(expected) - set(actual)), unexpected=sorted(set(actual) - set(expected)),
                different=sorted(oid for oid in set(expected) & set(actual) if expected[oid] != actual[oid]))
