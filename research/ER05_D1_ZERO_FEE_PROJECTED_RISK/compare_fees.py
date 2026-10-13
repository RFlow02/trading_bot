"""ER05-D1 Part A: exact comparison of two complete ER05-C replays (maker fee .001 vs 0).

Usage: python -B -s -m research.ER05_D1_ZERO_FEE_PROJECTED_RISK.compare_fees <TRACE_fee> <TRACE_zero> <out.json> <out.md>
"""
from decimal import Decimal
import json
import sys

from research.ER05_C_ETH_STATEFUL_REPLAY.summarize import summarize

D = Decimal


def load(path):
    return json.loads(open(path, encoding="utf-8").read())


def actions(c):
    return dict(commands=[x[0] + ":" + x[2] + ":" + x[3] + ":" + x[4] for x in c.get("commands", ())],
                risk=c.get("risk", {}).get("action"),
                fills=[(r["side"], r["price"], r["quantity"]) for r in c.get("responses", ()) if r.get("fill_id")])


def first_divergence(a, b, key):
    for ca, cb in zip(a["cycles"], b["cycles"]):
        if actions(ca)[key] != actions(cb)[key]:
            return dict(cycle=ca["cycle"], t_session_s=ca["t_session_s"], fee=actions(ca)[key], zero_fee=actions(cb)[key])
    return None


def fill_rows(trace):
    return [(c["cycle"], r["side"], r["price"], r["quantity"], r["cause"], r["crossed_arrival_order"])
            for c in trace["cycles"] for r in c.get("responses", ()) if r.get("fill_id")]


def compare(fee, zero):
    sa, sb = summarize(fee), summarize(zero)
    fa, fb = fill_rows(fee), fill_rows(zero)
    eq_a = [D(c["accounting"]["equity_at_mid"]) for c in fee["cycles"]]
    eq_b = [D(c["accounting"]["equity_at_mid"]) for c in zero["cycles"]]
    diff = [b - a for a, b in zip(eq_a, eq_b)]
    ac_a, ac_b = fee["final"]["accounting"], zero["final"]["accounting"]
    mid = D(fee["final"]["final_mark_mid"])
    assert mid == D(zero["final"]["final_mark_mid"])

    def money(s, f):
        turnover = D(s["fills"]["by_side"]["BID"]["notional"]) + D(s["fills"]["by_side"]["ASK"]["notional"])
        return dict(
            equity_at_mid_final=f["equity_at_mid"], equity_change=str(D(f["equity_at_mid"]) - D("1000")),
            realized_pnl=f["accounting"]["realized_pnl"], unrealized_at_mid=f["unrealized_at_mid"],
            fees_paid=f["accounting"]["fees_paid_quote"], quote_final=f["accounting"]["quote_quantity"],
            base_final=f["accounting"]["base_quantity"], average_cost=f["accounting"]["average_cost"],
            max_drawdown=s["equity_at_mid"]["max_drawdown"], min_equity=s["equity_at_mid"]["min"],
            max_base_exposure_at_mid=s["max_base_exposure_at_mid"],
            fills=s["fills"]["total"], fills_by_side={k: v["fills"] for k, v in s["fills"]["by_side"].items()},
            quantity_by_side={k: v["quantity"] for k, v in s["fills"]["by_side"].items()},
            notional_by_side={k: v["notional"] for k, v in s["fills"]["by_side"].items()},
            turnover_quote=str(turnover), turnover_over_initial_capital=str((turnover / D("1000")).quantize(D("0.01"))),
            recycle_cycles=s["recycle_cycles_buy_sell_buy"], fill_causes=s["fills"]["by_cause"],
            crossed_arrivals=s["crossed_arrivals"], fills_on_crossed_arrival_orders=s["fills"]["on_crossed_arrival_orders"],
            unknown_queue_opportunities=s["unknown_queue_opportunities"], planned_actions=s["planned_actions"],
            commands=s["commands"], order_outcomes=s["orders"]["outcomes"], risk_actions=s["risk_actions"],
            mean_reserved_quote=s["mean_reserved_quote"])

    a, b = money(sa, fee["final"]), money(sb, zero["final"])
    gross_fee_run = D(a["equity_change"]) + D(a["fees_paid"])
    return dict(
        maker_fee_0_001=a, maker_fee_0=b,
        identical_fill_sequence=fa == fb, fills_fee_run=len(fa), fills_zero_run=len(fb),
        first_divergence=dict(commands=first_divergence(fee, zero, "commands"), fills=first_divergence(fee, zero, "fills"),
                              risk=first_divergence(fee, zero, "risk")),
        equity_difference_zero_minus_fee=dict(final=str(diff[-1]), max=str(max(diff)), min=str(min(diff))),
        decomposition=dict(
            fee_run_equity_change=a["equity_change"], fee_run_fees=a["fees_paid"],
            fee_run_change_excluding_fees=str(gross_fee_run), zero_fee_equity_change=b["equity_change"],
            difference_between_zero_fee_run_and_fee_run_excluding_fees=str(D(b["equity_change"]) - gross_fee_run),
            note="Equal only if the zero-fee program executed the same trades; see identical_fill_sequence."),
        final_mark_mid=str(mid),
    )


def markdown(r):
    a, b = r["maker_fee_0_001"], r["maker_fee_0"]
    rows = [("Equity a mid finale (iniziale 1000)", "equity_at_mid_final"), ("Variazione equity", "equity_change"),
            ("P&L realizzato (Accounting)", "realized_pnl"), ("Non realizzato al mid finale", "unrealized_at_mid"),
            ("Fee pagate", "fees_paid"), ("USDT finali", "quote_final"), ("ETH finali", "base_final"),
            ("Costo medio residuo", "average_cost"), ("Max drawdown (equity a mid)", "max_drawdown"),
            ("Esposizione massima ETH a mid", "max_base_exposure_at_mid"), ("Fill totali", "fills"),
            ("Fill per lato", "fills_by_side"), ("Quantità per lato", "quantity_by_side"),
            ("Notional per lato", "notional_by_side"), ("Turnover (USDT)", "turnover_quote"),
            ("Turnover / capitale iniziale", "turnover_over_initial_capital"),
            ("Cicli BUY→SELL→BUY", "recycle_cycles"), ("Cause dei fill", "fill_causes"),
            ("Arrivi incrociati", "crossed_arrivals"), ("Fill su ordini arrivati incrociati (non certificabili maker)", "fills_on_crossed_arrival_orders"),
            ("Opportunità unknown_queue", "unknown_queue_opportunities"), ("Azioni OMS", "planned_actions"),
            ("Comandi", "commands"), ("Esito ordini", "order_outcomes"), ("Risk", "risk_actions"),
            ("Riserva USDT media", "mean_reserved_quote")]
    out = ["| Misura | Maker fee 0.001 (ER05-C) | Maker fee 0 |", "|---|---|---|"]
    for label, key in rows:
        out.append(f"| {label} | {a[key]} | {b[key]} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    result = compare(load(sys.argv[1]), load(sys.argv[2]))
    open(sys.argv[3], "w", encoding="utf-8").write(json.dumps(result, indent=1, sort_keys=True) + "\n")
    open(sys.argv[4], "w", encoding="utf-8").write(markdown(result))
    print(json.dumps({k: result[k] for k in ("identical_fill_sequence", "first_divergence", "equity_difference_zero_minus_fee", "decomposition")}, indent=1))
    print(markdown(result))
