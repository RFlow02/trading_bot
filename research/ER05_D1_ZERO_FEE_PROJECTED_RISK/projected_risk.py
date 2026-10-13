"""ER05-D1 Part B: projected inventory exposure on executed ER05-C traces, plus a reference pre-trade guard.

Read-only analysis. No production owner is imported, modified or replaced. The prudential scenario assumes every
executable BUY fills at its limit price and no SELL fills. Executable BUYs include partial remainders, orders still
pending arrival, cancel-pending orders and BIDs the same cycle is cancelling (a CANCEL is effective only later).
Exact rational arithmetic; same base-ratio definition as calculate_base_ratio and Risk v1.

Usage: python -B -s -m research.ER05_D1_ZERO_FEE_PROJECTED_RISK.projected_risk <TRACE.json> <out.json> <out.md>
"""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction as F
import json
import sys

STRATEGIC_MAX_RATIO = F(9, 10)       # InventoryConfig.max_base_ratio (ER05-C protocol)
RISK_HARD_MAX_RATIO = F(95, 100)     # Risk max_inventory.hard_max_base_ratio
RISK_MAX_BASE_NOTIONAL = F(900)      # Risk max_inventory.max_base_notional


def fr(value):
    return F(Decimal(str(value)))


@dataclass(frozen=True)
class Bid:
    price: F
    quantity: F          # remaining (resting) or proposed quantity
    cancel_pending: bool = False
    cancelling_now: bool = False


def project(base, quote, mark, fee, bids):
    """Base, quote, ratio and base notional if every BID in bids fills at its price and no SELL fills."""
    b = base + sum((x.quantity for x in bids), F(0))
    q = quote - sum((x.quantity * x.price * (1 + fee) for x in bids), F(0))
    value = b * mark
    total = value + q
    return dict(base=b, quote=q, ratio=None if total == 0 else value / total, notional=value)


# ---------------------------------------------------------------------------
# Reference proposal: projected pre-trade guard for NEW BID placements only
# ---------------------------------------------------------------------------

def max_new_bid_quantity(base, quote, mark, fee, price, limit_ratio, max_notional=None):
    """Largest BID quantity at price keeping the prudential ratio <= limit_ratio (and notional <= max_notional),
    given base/quote that already include every executable resting BID. Closed form, exact rationals."""
    value, total = base * mark, base * mark + quote
    if total <= 0 or value >= limit_ratio * total:
        return F(0)
    k = mark / price
    # value + k*N <= L*(total + (k - 1 - fee)*N), N = quote notional spent at price (before fee)
    notional = (limit_ratio * total - value) / (k * (1 - limit_ratio) + limit_ratio * (1 + fee))
    quantity = notional / price
    if max_notional is not None:
        quantity = min(quantity, max(F(0), max_notional / mark - base))
    return max(F(0), quantity)


def guard_new_bids(base, quote, mark, fee, resting, proposed, *, limit_ratio, amount_step, minimum_amount,
                   minimum_notional, max_notional=None):
    """Apply the proposed guard to NEW BIDs only. Resting/cancel-pending BIDs are never removed (no fake cancel).

    Returns (kept, decisions, flag). New BIDs are considered nearest-to-touch first (highest price) and trimmed to
    the amount grid; a BID below the venue minimums after trimming is dropped.
    """
    state = project(base, quote, mark, fee, resting)
    flag = "OK"
    if state["ratio"] is not None and state["ratio"] >= limit_ratio:
        flag = "NON_PREVENTABLE_RESTING_EXPOSURE"
    if max_notional is not None and state["notional"] >= max_notional:
        flag = "NON_PREVENTABLE_RESTING_EXPOSURE"
    b, q = state["base"], state["quote"]
    kept, decisions = [], []
    for bid in sorted(proposed, key=lambda x: -x.price):
        room = F(0) if flag != "OK" else max_new_bid_quantity(b, q, mark, fee, bid.price, limit_ratio, max_notional)
        allowed = min(bid.quantity, (room // amount_step) * amount_step)
        if allowed < minimum_amount or allowed * bid.price < minimum_notional:
            allowed = F(0)
        decisions.append(dict(price=str(Decimal(bid.price.numerator) / Decimal(bid.price.denominator)),
                              proposed=float(bid.quantity), allowed=float(allowed),
                              action="KEEP_AS_PROPOSED" if allowed == bid.quantity else "TRIM" if allowed > 0 else "DROP"))
        if allowed > 0:
            kept.append(Bid(bid.price, allowed))
            b += allowed
            q -= allowed * bid.price * (1 + fee)
    return kept, decisions, flag


# ---------------------------------------------------------------------------
# Trace analysis
# ---------------------------------------------------------------------------

def cycle_rows(trace):
    """Pre-trade projection per executed cycle k (state after cycle k-1 feedback, mark at D_k, batch of cycle k)."""
    header = trace["header"]
    fee = fr(header["params"]["fees"]["maker_rate"])
    constraints = header["constraints"]
    step, min_amount, min_notional = fr(constraints["amount_step"]), fr(constraints["minimum_amount"]), fr(constraints["min_notional"])
    base, quote = fr(header["params"]["capital"]["base"]), fr(header["params"]["capital"]["quote"])
    active = []
    rows = []
    for c in trace["cycles"]:
        if "accounting" not in c:
            continue
        mark = (fr(c["market"]["best_bid"]) + fr(c["market"]["best_ask"])) / 2
        cancelling = {x[1] for x in c["commands"] if x[0] == "CANCEL"}
        resting = [Bid(fr(o[2]), fr(o[3]) - fr(o[4]), bool(o[6]), o[0] in cancelling) for o in active if o[1] == "BID"]
        new = [Bid(fr(x[3]), fr(x[4])) for x in c["commands"] if x[0] == "PLACE" and x[2] == "BID"]
        p0, p1, p2 = project(base, quote, mark, fee, []), project(base, quote, mark, fee, resting), project(base, quote, mark, fee, resting + new)
        kept, decisions, flag = guard_new_bids(base, quote, mark, fee, resting, new, limit_ratio=STRATEGIC_MAX_RATIO,
                                               amount_step=step, minimum_amount=min_amount, minimum_notional=min_notional,
                                               max_notional=RISK_MAX_BASE_NOTIONAL)
        guarded = project(base, quote, mark, fee, resting + kept)
        acc = c["accounting"]
        after_base, after_quote = fr(acc["base"]), fr(acc["quote"])
        realized = after_base * mark / (after_base * mark + after_quote)
        rows.append(dict(
            cycle=c["cycle"], t_session_s=c["t_session_s"], mark=float(mark),
            base_before=float(base), quote_before=float(quote),
            resting_bids=len(resting), resting_bid_quantity=float(sum((x.quantity for x in resting), F(0))),
            resting_cancel_pending=sum(x.cancel_pending for x in resting), resting_cancelled_this_cycle=sum(x.cancelling_now for x in resting),
            new_bids=len(new), new_bid_quantity=float(sum((x.quantity for x in new), F(0))),
            R0=float(p0["ratio"]), R1=float(p1["ratio"]), R2=float(p2["ratio"]),
            N1=float(p1["notional"]), N2=float(p2["notional"]),
            R2_guarded=float(guarded["ratio"]), N2_guarded=float(guarded["notional"]),
            guard_flag=flag, guard_decisions=decisions,
            realized_ratio_after_feedback=float(realized), realized_notional_after_feedback=float(after_base * mark),
            risk_action=c["risk"]["action"],
            fills=[(r["side"], r["price"], r["quantity"], r["client_order_id"]) for r in c["responses"] if r.get("fill_id")],
            _exact=dict(R1=p1["ratio"], R2=p2["ratio"], R2_guarded=guarded["ratio"], N2_guarded=guarded["notional"]),
        ))
        base, quote = after_base, after_quote
        active = c["active_orders"]
    return rows


def first_exceed(rows, key, limit):
    """First cycle whose value exceeds limit. Guarded keys are evaluated only where the guard can act (flag OK):
    the static timeline keeps the ORIGINAL unguarded resting orders afterwards, so later rows are not counterfactual."""
    for r in rows:
        if key.endswith("_guarded") and r["guard_flag"] != "OK":
            continue
        exact = r["_exact"].get(key)
        value = exact if exact is not None else F(Decimal(repr(r[key])))
        if value > limit:
            return r["cycle"]
    return None


def analyse(trace):
    rows = cycle_rows(trace)
    limits = dict(strategic_max_ratio_0_9=("ratio", STRATEGIC_MAX_RATIO), risk_hard_max_ratio_0_95=("ratio", RISK_HARD_MAX_RATIO),
                  risk_max_base_notional_900=("notional", RISK_MAX_BASE_NOTIONAL))
    breaches = {}
    for name, (kind, limit) in limits.items():
        if kind == "ratio":
            keys = dict(current_R0="R0", resting_R1="R1", batch_R2="R2", realized_after_feedback="realized_ratio_after_feedback",
                        guarded_R2_where_guard_can_act="R2_guarded")
        else:
            keys = dict(resting_N1="N1", batch_N2="N2", realized_after_feedback="realized_notional_after_feedback", guarded_N2_where_guard_can_act="N2_guarded")
        breaches[name] = {label: first_exceed(rows, key, limit) for label, key in keys.items()}
    guarded_ok = all(r["_exact"]["R2_guarded"] <= STRATEGIC_MAX_RATIO and r["_exact"]["N2_guarded"] <= RISK_MAX_BASE_NOTIONAL
                     for r in rows if r["guard_flag"] == "OK")
    return dict(
        fee=trace["header"]["params"]["fees"]["maker_rate"], cycles=len(rows), first_breach=breaches,
        max=dict(R0=max(r["R0"] for r in rows), R1=max(r["R1"] for r in rows), R2=max(r["R2"] for r in rows),
                 realized=max(r["realized_ratio_after_feedback"] for r in rows), N2=max(r["N2"] for r in rows),
                 R2_guarded_where_guard_can_act=max(r["R2_guarded"] for r in rows if r["guard_flag"] == "OK")),
        cycles_R2_over_0_9=[r["cycle"] for r in rows if r["_exact"]["R2"] > STRATEGIC_MAX_RATIO],
        cycles_R1_over_0_9=[r["cycle"] for r in rows if r["_exact"]["R1"] > STRATEGIC_MAX_RATIO],
        guard=dict(cycles_trimming_or_dropping=[r["cycle"] for r in rows if any(d["action"] != "KEEP_AS_PROPOSED" for d in r["guard_decisions"])],
                   non_preventable_cycles=[r["cycle"] for r in rows if r["guard_flag"] != "OK"],
                   guarded_R2_and_N2_within_limits_when_preventable=guarded_ok),
        rows=[{k: v for k, v in r.items() if k != "_exact"} for r in rows],
    )


def markdown(result, start=60, end=80):
    out = [f"Maker fee {result['fee']}. R0 = rapporto attuale; R1 = con BID già eseguibili (inclusi cancel-pending e "
           "quelli che il ciclo sta cancellando); R2 = R1 + nuovi BID del batch; R2g = R2 con la guardia proposta; "
           "realizzato = dopo il feedback del ciclo. Mark = mid a D.", "",
           "| Ciclo | t (s) | Mark | ETH prima | BID eseguibili (qty, di cui cancel-pending / in cancellazione ora) | Nuovi BID (qty) | R0 | R1 | R2 | R2g | Guardia | Realizzato | Risk | Fill del ciclo |",
           "|---:|---:|---:|---:|---|---|---:|---:|---:|---:|---|---:|---|---|"]
    for r in result["rows"]:
        if start <= r["cycle"] <= end:
            guard = r["guard_flag"] if r["guard_flag"] != "OK" else ", ".join(d["action"] for d in r["guard_decisions"]) or "—"
            fills = "; ".join(f"{s} {q}@{p}" for s, p, q, _ in r["fills"]) or "—"
            out.append(f"| {r['cycle']} | {r['t_session_s']:.0f} | {r['mark']:.3f} | {r['base_before']:.5f} | "
                       f"{r['resting_bids']} ({r['resting_bid_quantity']:.5f}; {r['resting_cancel_pending']}/{r['resting_cancelled_this_cycle']}) | "
                       f"{r['new_bids']} ({r['new_bid_quantity']:.5f}) | {r['R0']:.3f} | {r['R1']:.3f} | {r['R2']:.3f} | {r['R2_guarded']:.3f} | "
                       f"{guard} | {r['realized_ratio_after_feedback']:.3f} | {r['risk_action']} | {fills} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    result = analyse(json.loads(open(sys.argv[1], encoding="utf-8").read()))
    open(sys.argv[2], "w", encoding="utf-8").write(json.dumps(result, indent=1, sort_keys=True) + "\n")
    open(sys.argv[3], "w", encoding="utf-8").write(markdown(result))
    print(json.dumps({k: v for k, v in result.items() if k != "rows"}, indent=1))
