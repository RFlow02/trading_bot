"""Descriptive summary of one ER05-C TRACE.json (no inference; single ~6-minute session).

Usage: python -B -s -m research.ER05_C_ETH_STATEFUL_REPLAY.summarize <TRACE.json> <SUMMARY.json>
"""
from collections import Counter
from decimal import Decimal
import json
import sys

D = Decimal


def summarize(trace):
    cycles = [c for c in trace["cycles"] if "accounting" in c]
    fills = [r for c in cycles for r in c["responses"] if r.get("fill_id")]
    own = [dict(e, cycle=c["cycle"]) for c in cycles for e in c["paper"]["own_events"]]
    commands = [dict(zip(("type", "id", "side", "price", "qty"), x), cycle=c["cycle"]) for c in cycles for x in c["commands"]]
    places = {c["id"]: c for c in commands if c["type"] == "PLACE"}
    arrival = {e["client_order_id"]: e["at_ms"] for e in own if e["event"] == "PLACE_ARRIVAL"}
    cancelled = {r["client_order_id"]: c["cycle"] for c in cycles for r in c["responses"] if r["type"] == "CANCEL_CONFIRMED"}
    rejected = {r["client_order_id"] for c in cycles for r in c["responses"] if r["type"] == "ORDER_REJECTED"}  # ER05-D3
    effective = {e["client_order_id"]: e["at_ms"] for e in own if e["event"] == "CANCEL_EFFECTIVE"}
    filled = {}
    for f in fills:
        filled.setdefault(f["client_order_id"], []).append(f)
    lifetimes, outcome = [], Counter()
    for cid in places:
        qty_filled = sum(D(f["quantity"]) for f in filled.get(cid, ()))
        if qty_filled == D(places[cid]["qty"]):
            outcome["FILLED"] += 1
            end = max(f["exchange_ms"] for f in filled[cid])
        elif cid in rejected:
            outcome["REJECTED"] += 1
            end = None
        elif cid in cancelled:
            outcome["CANCELLED_PARTIAL" if qty_filled else "CANCELLED_UNFILLED"] += 1
            end = effective.get(cid)
        else:
            outcome["NOT_ARRIVED_OR_OPEN"] += 1
            end = None
        if end is not None and cid in arrival:
            lifetimes.append(end - arrival[cid])
    by_side = {}
    for side in ("BID", "ASK"):
        sf = [f for f in fills if f["side"] == side]
        qty = sum((D(f["quantity"]) for f in sf), D(0))
        notional = sum((D(f["quantity"]) * D(f["price"]) for f in sf), D(0))
        by_side[side] = dict(fills=len(sf), quantity=str(qty), notional=str(notional),
                             vwap=None if not qty else str((notional / qty).quantize(D("0.0001"))))
    # Recycling automaton (measurement only): BUY fill -> SELL fill accounted -> later BUY fill.
    state, recycles = "START", 0
    for f in fills:
        if state in ("START", "AFTER_RECYCLE") and f["side"] == "BID":
            state = "BOUGHT"
        elif state == "BOUGHT" and f["side"] == "ASK":
            state = "SOLD"
        elif state == "SOLD" and f["side"] == "BID":
            recycles += 1
            state = "BOUGHT"
    equity = [D(c["accounting"]["equity_at_mid"]) for c in cycles]
    peak, drawdown = equity[0], D(0)
    for value in equity:
        peak = max(peak, value)
        drawdown = max(drawdown, peak - value)
    exposure = [D(c["accounting"]["base"]) * D(c["accounting"]["mark_mid"]) for c in cycles]
    reserved = [D(c["accounting"]["quote"]) - D(c["capital"]["available_quote"]) for c in cycles]
    stock_cost = [D(c["accounting"]["base"]) * D(c["accounting"]["average_cost"]) if c["accounting"]["average_cost"] else D(0)
                  for c in cycles]
    final = trace["final"]
    lifetimes.sort()
    return dict(
        cycles=len(trace["cycles"]), executed_cycles=len(cycles), stop=trace["stop"],
        risk_actions=dict(Counter(c["risk"]["action"] for c in cycles)),
        risk_reason_sets=dict(Counter(",".join(c["risk"]["reasons"]) or "-" for c in cycles)),
        planned_actions=dict(Counter(p[0] for c in cycles for p in c["planned"])),
        commands=dict(Counter(f"{c['type']}_{c['side']}" for c in commands)),
        paper_own_events=dict(Counter(e["event"] for e in own)),
        responses=dict(Counter(r["type"] + ("" if not r["reason"] else ":" + r["reason"]) for c in cycles for r in c["responses"])),
        fills=dict(total=len(fills), by_side=by_side,
                   by_cause=dict(Counter(f"{f['side']}:{f['cause']}" for f in fills)),
                   on_crossed_arrival_orders=sum(f["crossed_arrival_order"] for f in fills)),
        crossed_arrivals=len(final["crossed_arrivals"]) if final else None,
        unknown_queue_opportunities=final["unmodeled_opportunities_total"] if final else None,
        orders=dict(placed=len(places), outcomes=dict(outcome),
                    arrival_to_terminal_ms=dict(n=len(lifetimes), p50=lifetimes[len(lifetimes) // 2] if lifetimes else None,
                                                max=lifetimes[-1] if lifetimes else None)),
        recycle_cycles_buy_sell_buy=recycles,
        equity_at_mid=dict(initial="1000", final=final["equity_at_mid"] if final else None,
                           min=str(min(equity)), max=str(max(equity)), max_drawdown=str(drawdown)),
        max_base_exposure_at_mid=str(max(exposure)),
        mean_reserved_quote=str((sum(reserved) / len(reserved)).quantize(D("0.0001"))),
        mean_stock_cost=str((sum(stock_cost) / len(stock_cost)).quantize(D("0.0001"))),
        final_accounting=final["accounting"] if final else None,
        final_unrealized_at_mid=final["unrealized_at_mid"] if final else None,
        final_mark_mid=final["final_mark_mid"] if final else None,
        oracle=final["oracle"] if final else None,
    )


if __name__ == "__main__":
    trace = json.loads(open(sys.argv[1], encoding="utf-8").read())
    out = summarize(trace)
    open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps(out, indent=1, sort_keys=True))
