"""Economic report of one supervised Paper trial, from its journal and evidence only.

python -B -m research.paper_trial_report --trial <trial output directory>

Every number is read from the authoritative journal (GENESIS fees, PREPARED
intents, FEEDBACK responses, CHECKPOINT accounting via the cycle evidence) or
from the diagnostic evidence rows (market top at D). Nothing is interpolated or
invented: a markout horizon beyond the trial is UNAVAILABLE. Simulated fills
come from PaperExchange's model over a best-effort public feed; they are not
realizable fills and their economics stay conditional.
"""
import argparse
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path

import sqlite3

from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.trial_evidence import read_evidence, verify_trial_evidence

MARKOUT_CYCLES = (1, 5, 10, 25)
CONDITIONS = ("SIMULATED_FILLS_FROM_PAPER_MODEL_NOT_REALIZABLE_FILLS",
              "PUBLIC_TRADE_FEED_COMPLETENESS_NOT_PROVEN",
              "MARKOUT_LIMITED_TO_TRIAL_DECISIONS")


def _mid(top):
    if top.get("best_bid") is None or top.get("best_ask") is None:
        return None
    return (Decimal(repr(top["best_bid"])) + Decimal(repr(top["best_ask"]))) / 2


def _bps(value, reference):
    return None if value is None or reference in (None, 0) else float(value / reference * 10000)


def trial_report(evidence_path, journal_path=None, *, fee_schedule=None, expected_final_sha256=None):
    rows = read_evidence(evidence_path)
    header = rows[0]["payload"] if rows and rows[0]["kind"] == "TRIAL_HEADER" else {}
    journal_path = journal_path or header.get("journal_path")
    verification = verify_trial_evidence(evidence_path, journal_path, expected_final_sha256=expected_final_sha256)
    if fee_schedule is None and journal_path:
        with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
            genesis = json.loads(DurableJournal._read_checked(connection)[0].payload_json)
        fee_schedule = genesis["configuration"]["fee_schedule"]
    cycles = [r["payload"] for r in rows if r["kind"] == "CYCLE"]
    end = next((r["payload"] for r in rows if r["kind"] == "TRIAL_END"), None)
    side, placed_at = {}, {}
    counts = dict(decisions=len(cycles), quotes_original=0, quotes_effective=0, place=0, cancel=0,
                  ORDER_ACCEPTED=0, ORDER_REJECTED=0, CANCEL_CONFIRMED=0, CANCEL_REJECTED=0, FILL_RECEIVED=0)
    fills, inventory = [], []
    for index, cycle in enumerate(cycles):
        counts["quotes_original"] += cycle["quotes"]["original"] or 0
        counts["quotes_effective"] += cycle["quotes"]["effective"]
        for kind, client, order_side, *_ in cycle["intents"]:
            counts["place" if kind == "PLACE" else "cancel"] += 1
            side.setdefault(client, order_side)
            if kind == "PLACE":
                placed_at.setdefault(client, index)
        for response in cycle["responses"]:
            counts[response["type"]] += 1
            if response["type"] == "FILL_RECEIVED":
                fills.append(dict(response, observed_cycle=index))
        accounting = cycle["accounting"]
        inventory.append(dict(cycle=index, base_quantity=accounting["base_quantity"],
                              mid=None if _mid(cycle["market_top"]) is None else str(_mid(cycle["market_top"]))))
    maker = Decimal(fee_schedule["maker_rate"]) if fee_schedule else None
    detailed = []
    for fill in fills:
        price, quantity = Decimal(repr(fill["fill_price"])), Decimal(repr(fill["fill_quantity"]))
        sign = 1 if "BID" in side.get(fill["client_order_id"], "") else -1  # bought: later mid above price is good
        at_place = _mid(cycles[placed_at[fill["client_order_id"]]]["market_top"]) if fill["client_order_id"] in placed_at else None
        at_observe = _mid(cycles[fill["observed_cycle"]]["market_top"])
        markouts = {}
        for horizon in MARKOUT_CYCLES:
            later = fill["observed_cycle"] + horizon
            mid = _mid(cycles[later]["market_top"]) if later < len(cycles) else None
            markouts[str(horizon)] = None if mid is None else dict(bps=_bps(sign * (mid - price), price),
                elapsed_ms=cycles[later]["decision_local_ms"] - cycles[fill["observed_cycle"]]["decision_local_ms"])
        detailed.append(dict(fill_id=fill["fill_id"], client_order_id=fill["client_order_id"], side="BUY" if sign > 0 else "SELL",
            price=str(price), quantity=str(quantity), notional=str(price * quantity),
            model_maker_fee=None if maker is None else str(price * quantity * maker),
            spread_capture_vs_mid_at_place_bps=None if at_place is None else _bps(sign * (at_place - price), at_place),
            spread_capture_vs_mid_at_observation_bps=None if at_observe is None else _bps(sign * (at_observe - price), at_observe),
            markout=markouts))
    final = cycles[-1]["accounting"] if cycles else None
    pnl = None
    if final is not None:
        base, average = Decimal(final["base_quantity"]), final["average_cost"]
        mid = _mid(cycles[-1]["market_top"])
        unrealized = (base * (mid - Decimal(average)) if base and average not in (None, "None") and mid is not None
                      else Decimal(0) if not base else None)
        realized, fees = Decimal(final["realized_pnl"]), Decimal(final["fees_paid_quote"])
        net = None if unrealized is None else realized + unrealized  # fees already inside cash flows and cost
        pnl = dict(realized=str(realized), unrealized_at_final_mid=None if unrealized is None else str(unrealized),
                   fees_paid_quote=str(fees), net=None if net is None else str(net),
                   gross_before_fees=None if net is None else str(net + fees), final_base_quantity=str(base),
                   final_mid=None if mid is None else str(mid))
    exposures = [abs(Decimal(r["base_quantity"])) * Decimal(r["mid"]) for r in inventory if r["mid"] is not None]
    events = dict(risk_not_allow=sum(c["risk"]["action"] != "ALLOW" for c in cycles),
                  risk_reasons=sorted({x for c in cycles for x in c["risk"]["reasons"]}),
                  skips=sum(r["kind"] == "SKIP" for r in rows), failed_cycles=sum(r["kind"] == "CYCLE_FAILED" for r in rows),
                  preflights_failed=sum(r["kind"] == "PREFLIGHT" and not r["payload"]["passed"] for r in rows),
                  stop_reason=None if end is None else end["stop_reason"], halt=None if end is None else end["halt"],
                  unadmitted_events_on_close=None if end is None else end["adapter"]["unadmitted_on_close"])
    return dict(evidence=verification, counts=counts, fills=detailed, inventory=inventory,
                max_abs_exposure_quote=str(max(exposures)) if exposures else None, pnl=pnl, events=events,
                fee_schedule=fee_schedule, conditions=list(CONDITIONS),
                qualified=verification["status"] == "QUALIFIED_EVIDENCE")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", required=True)
    args = parser.parse_args()
    summary = json.loads((Path(args.trial) / "summary.json").read_text(encoding="utf-8"))
    report = trial_report(Path(args.trial) / "trial_evidence.ndjson",
                          expected_final_sha256=summary.get("evidence_final_sha256"))
    print(json.dumps(report, indent=1))
    return 0 if report["qualified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
