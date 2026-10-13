"""ER05-D3 Phase B: full stateful ETH replay with maker-only arrival validation.

Runs the native ER05-C replay twice with the projected inventory guard active:
the ER05-D2 program (historical arrival policy, must equal the archived D2
trace byte for byte) and the maker-only program. Every reject changes the OMS,
capital, Risk and all later decisions; nothing is removed from a table.

Usage: python -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.qualify_maker --maker-fee 0|0.001 --output <new dir>
"""
import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path

from paper_execution.paper_files.paper_models import PlaceArrivalPolicy
from research.ER05_C_ETH_STATEFUL_REPLAY import replay
from research.ER05_C_ETH_STATEFUL_REPLAY.render import render
from research.ER05_D2_PROJECTED_INVENTORY_GUARD.qualify import projected_trace, qualify

HERE = Path(__file__).resolve().parent
D = Decimal


def executed(trace):
    return [c for c in trace["cycles"] if "accounting" in c]


def arrivals(trace):
    """Every PLACE_ARRIVAL with its causal top and, when recorded, the Paper assessment."""
    rows = []
    for c in executed(trace):
        reports = {r["client_order_id"]: r for r in c["responses"] if r["type"] in ("ORDER_ACCEPTED", "ORDER_REJECTED")}
        for e in c["paper"]["own_events"]:
            if e["event"] != "PLACE_ARRIVAL":
                continue
            assessed = e.get("maker_arrival") or {}
            report = reports.get(e["client_order_id"])
            rows.append(dict(cycle=c["cycle"], client_order_id=e["client_order_id"], side=e["side"], price=e["price"],
                             quantity=e["quantity"], arrival_ms=e["at_ms"], top_at_arrival=e["top_at_arrival"],
                             crossed_top_flag=e["crossed_top"], status=assessed.get("status"),
                             reason=assessed.get("reason"), rejected=assessed.get("rejected", False),
                             report=None if report is None else report["type"],
                             report_reason=None if report is None else report["reason"]))
    return rows


def fills(trace):
    return [dict(r, cycle=c["cycle"]) for c in executed(trace) for r in c["responses"] if r.get("fill_id")]


def fill_key(f):
    return (f["side"], f["price"], f["quantity"], f["exchange_ms"])


def ratio(c):
    a = c["accounting"]
    value = D(a["base"]) * D(a["mark_mid"])
    total = value + D(a["quote"])
    return value / total if total else None


def measures(trace):
    cycles = executed(trace)
    rows = arrivals(trace)
    all_fills = fills(trace)
    assessed = {r["client_order_id"]: r for r in rows}
    reserved = [D(c["accounting"]["quote"]) - D(c["capital"]["available_quote"]) for c in cycles]
    oms_reasons = Counter()
    for c in cycles:
        for p in c["planned"]:
            oms_reasons[p[0]] += 1
    return dict(
        place_arrivals=len(rows),
        arrival_status=dict(Counter(r["status"] or "NOT_RECORDED" for r in rows)),
        arrival_reasons=dict(Counter(r["reason"] or "NOT_RECORDED" for r in rows)),
        accepted_orders=sum(r["report"] == "ORDER_ACCEPTED" for r in rows),
        rejected_orders=sum(r["report"] == "ORDER_REJECTED" for r in rows),
        rejected_by_side=dict(Counter(r["side"] for r in rows if r["report"] == "ORDER_REJECTED")),
        crossed_top_flag_arrivals=sum(r["crossed_top_flag"] for r in rows),
        fills_on_unverifiable_arrivals=sum(assessed.get(f["client_order_id"], {}).get("status") == "UNVERIFIABLE"
                                           for f in all_fills),
        fills_on_crossed_flag_orders=sum(f["crossed_arrival_order"] for f in all_fills),
        fills_on_rejected_orders=sum(assessed.get(f["client_order_id"], {}).get("report") == "ORDER_REJECTED"
                                     for f in all_fills),
        risk_reason_sets=dict(Counter(",".join(c["risk"]["reasons"]) or "-" for c in cycles)),
        reject_burst_cycles=[c["cycle"] for c in cycles if "REJECT_BURST" in c["risk"]["reasons"]],
        mean_reserved_quote=str((sum(reserved) / len(reserved)).quantize(D("0.0001"))),
        max_reserved_quote=str(max(reserved)),
        min_available_quote=str(min(D(c["capital"]["available_quote"]) for c in cycles)),
        max_realized_base_ratio=str(max(r for r in map(ratio, cycles) if r is not None).quantize(D("0.000001"))),
        capital_checks_ok=all(c["capital"]["ok"] for c in cycles),
        min_quote=str(min(D(c["accounting"]["quote"]) for c in cycles)),
        min_base=str(min(D(c["accounting"]["base"]) for c in cycles)),
        planned_actions=dict(oms_reasons),
    )


def compare_programs(d2, maker):
    """D2 (historical arrival) versus maker-only, both guarded, same data and parameters."""
    result, projection = qualify(d2, maker)
    d2_fills, maker_fills = fills(d2), fills(maker)
    maker_keys = Counter(map(fill_key, maker_fills))
    d2_crossed = [f for f in d2_fills if f["crossed_arrival_order"]]
    result = dict(
        maker_fee=result["maker_fee"], d2_guarded_historical_arrival=result["baseline"],
        d3_guarded_maker_only=result["guarded"], first_divergence=result["first_divergence"],
        first_accounting_divergence=result["first_accounting_divergence"],
        projection_d2=result["projection_baseline"], projection_d3=result["projection_guarded"],
        oracle=result["oracle"], unique_fill_ids=result["unique_fill_ids"], stop=result["stop"], cycles=result["cycles"],
        summaries=dict(d2=result["summaries"]["baseline"], d3=result["summaries"]["guarded"]),
        arrivals=dict(d2=measures(d2), d3=measures(maker)),
        d2_fills_on_crossed_arrivals=[dict(cycle=f["cycle"], side=f["side"], price=f["price"], quantity=f["quantity"],
                                           exchange_ms=f["exchange_ms"], cause=f["cause"],
                                           same_fill_in_d3=maker_keys[fill_key(f)] > 0) for f in d2_crossed],
        identical_fill_sequence=[fill_key(f) for f in d2_fills] == [fill_key(f) for f in maker_fills],
        common_fills=sum((Counter(map(fill_key, d2_fills)) & maker_keys).values()),
    )
    return result, projection


def table(r):
    a, b = r["d2_guarded_historical_arrival"], r["d3_guarded_maker_only"]
    x, y = r["arrivals"]["d2"], r["arrivals"]["d3"]
    rows = [("Arrivi PLACE", x["place_arrivals"], y["place_arrivals"]),
            ("Ordini accettati / rifiutati", f"{x['accepted_orders']} / {x['rejected_orders']}",
             f"{y['accepted_orders']} / {y['rejected_orders']}"),
            ("Esito valutazione all'arrivo", x["arrival_status"], y["arrival_status"]),
            ("Arrivi incrociati (flag ER05-C)", x["crossed_top_flag_arrivals"], y["crossed_top_flag_arrivals"]),
            ("Fill totali (BID/ASK)", f"{a['fills']} ({a['fills_by_side']})", f"{b['fills']} ({b['fills_by_side']})"),
            ("Cause dei fill", a["fill_causes"], b["fill_causes"]),
            ("Fill su ordini con flag incrociato", x["fills_on_crossed_flag_orders"], y["fills_on_crossed_flag_orders"]),
            ("Fill su ordini rifiutati", x["fills_on_rejected_orders"], y["fills_on_rejected_orders"]),
            ("Fill su arrivi non verificabili", x["fills_on_unverifiable_arrivals"], y["fills_on_unverifiable_arrivals"]),
            ("Turnover (USDT)", a["turnover_quote"], b["turnover_quote"]),
            ("Cicli BUY→SELL→BUY", a["recycle_cycles"], b["recycle_cycles"]),
            ("P&L realizzato", a["realized_pnl"], b["realized_pnl"]),
            ("Non realizzato al mid finale", a["unrealized_at_mid"], b["unrealized_at_mid"]),
            ("Fee pagate", a["fees_paid"], b["fees_paid"]),
            ("Equity finale a mid (mark-to-market)", a["equity_at_mid_final"], b["equity_at_mid_final"]),
            ("Variazione equity", a["equity_change"], b["equity_change"]),
            ("Max drawdown", a["max_drawdown"], b["max_drawdown"]),
            ("ETH / USDT finali", f"{a['base_final']} / {a['quote_final']}", f"{b['base_final']} / {b['quote_final']}"),
            ("Esposizione ETH massima a mid", a["max_base_exposure_at_mid"], b["max_base_exposure_at_mid"]),
            ("Rapporto base massimo realizzato", x["max_realized_base_ratio"], y["max_realized_base_ratio"]),
            ("R2 massimo proiettato (batch ammessi)", r["projection_d2"]["maximum_R2"], r["projection_d3"]["maximum_R2"]),
            ("Interventi della guardia (cicli)", len(r["projection_d2"]["interventions"]), len(r["projection_d3"]["interventions"])),
            ("Riserva USDT media / massima", f"{x['mean_reserved_quote']} / {x['max_reserved_quote']}",
             f"{y['mean_reserved_quote']} / {y['max_reserved_quote']}"),
            ("USDT disponibile minimo", x["min_available_quote"], y["min_available_quote"]),
            ("Risk", a["risk_actions"], b["risk_actions"]),
            ("Cicli con REJECT_BURST", len(x["reject_burst_cycles"]), len(y["reject_burst_cycles"])),
            ("Azioni OMS", a["planned_actions"], b["planned_actions"]),
            ("Comandi", a["commands"], b["commands"]),
            ("Esito ordini", a["order_outcomes"], b["order_outcomes"]),
            ("Opportunità UNKNOWN (unknown_queue)", a["unknown_queue_opportunities"], b["unknown_queue_opportunities"])]
    out = [f"| Misura (maker fee {r['maker_fee']}) | ER05-D2 (guardia, arrivo storico) | ER05-D3 (guardia, maker-only) |",
           "|---|---|---|"]
    out += [f"| {label} | {u} | {v} |" for label, u, v in rows]
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--maker-fee", required=True, choices=["0.001", "0"])
    args = parser.parse_args()
    out = Path(args.output); out.mkdir(parents=True, exist_ok=False)
    fees = dict(maker_rate=args.maker_fee, taker_rate="0.002")
    archived = json.loads((HERE.parent / "ER05_D2_PROJECTED_INVENTORY_GUARD/results"
                           / ("fee_0_001" if args.maker_fee == "0.001" else "fee_0") / "TRACE.json").read_text(encoding="utf-8"))
    d2 = replay.run(fees=fees, projected_inventory_guard=True)
    assert replay.canonical(d2) == replay.canonical(archived), "ER05-D2 guarded program changed"
    maker = replay.run(fees=fees, projected_inventory_guard=True,
                       place_arrival_policy=PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED)
    assert maker["stop"] is None and maker["final"] is not None, maker["stop"]
    result, projection = compare_programs(d2, maker)
    result["d2_reproduced"] = True
    result["d2_canonical_sha256"] = hashlib.sha256(replay.canonical(d2).encode()).hexdigest()
    result["d3_canonical_sha256"] = hashlib.sha256(replay.canonical(maker).encode()).hexdigest()
    for name, value in (("TRACE.json", replay.canonical(maker)), ("TRACE.md", render(maker)),
                        ("COMPARISON.json", json.dumps(result, sort_keys=True, indent=1) + "\n"),
                        ("COMPARISON_TABLE.md", table(result)),
                        ("MAKER_ARRIVALS.json", json.dumps(dict(d2=arrivals(d2), d3=arrivals(maker)), sort_keys=True, indent=1) + "\n"),
                        ("PROJECTED_TRACE.json", json.dumps(projection, sort_keys=True, indent=1) + "\n")):
        (out / name).write_text(value, encoding="utf-8", newline="\n")
    print(json.dumps({k: result[k] for k in ("cycles", "stop", "d2_reproduced", "d3_canonical_sha256", "first_divergence")}))
    print(table(result))


if __name__ == "__main__":
    main()
