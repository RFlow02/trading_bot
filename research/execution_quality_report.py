"""Execution-quality report of one supervised Paper trial: certified, model-diagnostic, observed, estimated.

python -B -m research.execution_quality_report --trial <trial output directory> [--replay]

Four strictly separated categories:
- CERTIFIED: the DurableJournal (PREPARED intents, FEEDBACK responses, Paper lifecycle events).
- MODEL_DIAGNOSTIC: PaperExchange's own report: the trial's verified execution diagnostics, or, for
  older trials, a NATIVE_REPLAY of PaperExchange accepted only if it reproduces the journal exactly
  (every processed event and every response).
- OBSERVED: the public frames the runner recorded and Paper received; observations, not outcomes.
- ESTIMATE: assumption-laden figures (naive FIFO from displayed size); never a fill, never certified.
Opportunities are never presented as executions. Nothing is written into the trial directory.
"""
import argparse
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

from paper_execution.paper_files.clock import SimulatedClock
from paper_execution.paper_files.event_queue import EventQueue
from paper_execution.paper_files.paper_exchange import PaperExchange
from paper_execution.paper_files.paper_models import (AggressiveTradeEvent, BookLevelUpdate, PaperEventType,
                                                      TopOfBookUpdate)
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.trial_evidence import read_evidence, verify_trial_evidence

MAX_BOOK_AGE_MS = 1000  # create_paper_exchange's default, as fresh_session constructs Paper
SYMBOLS = {"ETHUSDT": "ETH/USDT"}
ACTIVE_END = ("CANCEL_EFFECTIVE",)
ESTIMATE_ASSUMPTIONS = ("FIFO_POSITION_EQUALS_DISPLAYED_SIZE_AT_LAST_LEVEL_UPDATE_BEFORE_ARRIVAL",
                        "NO_HIDDEN_OR_LATER_ORDERS_AHEAD", "NO_CANCELLATIONS_AHEAD", "ALL_IMPACTING_VOLUME_REACHES_THE_QUEUE")


def _float(value):
    return float.fromhex(value["value"]) if type(value) is dict else value


def read_journal(path):
    with closing(sqlite3.connect(read_only_journal_uri(path), uri=True)) as connection:
        return [(r.record_id, r.event_type, json.loads(r.payload_json)) for r in DurableJournal._read_checked(connection)]


def lifecycle(records):
    """CERTIFIED order lifecycle from the journal alone."""
    orders, cycles, final_ms, responses = {}, [], None, Counter()
    starts = {}
    for _, kind, payload in records:
        if kind == "RECOVERY_CYCLE_STARTED":
            starts[payload["cycle_id"]] = payload
        elif kind == "OMS_PREPARED_BATCH":
            start = starts[payload["decision_id"]]
            cycles.append(start)
            for command in payload["commands"]:
                order = command["order"]
                entry = orders.setdefault(order["client_order_id"], dict(client_order_id=order["client_order_id"],
                    side=order["side"], price=_float(order["price"]), quantity=_float(order["original_quantity"]),
                    events={}, responses=[], fills=[]))
                entry["events"].setdefault(command["command_type"] + "_SUBMITTED", start["previous_frontier_ms"])
                entry.setdefault("place_cycle", payload["decision_id"])
        elif kind == "PAPER_FEEDBACK_OBSERVED":
            final_ms = payload["final_time_ms"]
            for event in payload["processed_event_metadata"]:
                if event["client_order_id"]:
                    orders[event["client_order_id"]]["events"][event["event_type"]] = event["scheduled_at_ms"]
            for response in payload["execution_responses"]:
                responses[response["response_type"]] += 1
                order = orders[response["client_order_id"]]
                order["responses"].append(response["response_type"])
                if response["response_type"] == "FILL_RECEIVED":
                    order["fills"].append(dict(quantity=_float(response["fill_quantity"]), price=_float(response["fill_price"]),
                                               exchange_timestamp_ms=response["exchange_timestamp_ms"]))
    for order in orders.values():
        events = order["events"]
        arrival = events.get("PLACE_ARRIVAL")
        end = events.get("CANCEL_EFFECTIVE")
        filled = sum((Decimal(repr(f["quantity"])) for f in order["fills"]), Decimal(0))
        if end is None and filled >= Decimal(repr(order["quantity"])):
            end = order["fills"][-1]["exchange_timestamp_ms"]
        order.update(arrival_at_ms=arrival, end_at_ms=end if end is not None else final_ms,
                     open_at_end=arrival is not None and end is None, filled_quantity=str(filled),
                     resting_ms=None if arrival is None else (end if end is not None else final_ms) - arrival)
    return orders, responses, final_ms, cycles


def frame_events(frames_path):
    """The Paper market events of the recorded frames, converted exactly as MarketEventAdapter does."""
    events, excluded = [], Counter()
    with Path(frames_path).open(encoding="utf-8") as stream:
        for line in stream:
            frame = json.loads(line)
            envelope = frame["envelope"]
            symbol = SYMBOLS.get(envelope["symbol"])
            for index in frame["accepted_trade_indices"]:
                trade = envelope["trades"][index]
                events.append(AggressiveTradeEvent(symbol, "BUY" if trade["trade_type"] == 1 else "SELL",
                    float(Decimal(trade["price"]["text"])), float(Decimal(trade["quantity"]["text"])),
                    trade["exchange_timestamp_ms"], trade["trade_id"]))
            excluded["trades_not_accepted_by_driver"] += len(envelope["trades"]) - len(frame["accepted_trade_indices"])
            depth = envelope.get("depth")
            if depth is not None:
                if frame["disposition"] != "APPLIED" or frame["book_state"] != "ACTIVE":
                    excluded[f"depth_frames_{frame['disposition']}_{frame['book_state']}"] += 1
                    continue
                for side, levels in (("ASK", depth["asks"]), ("BID", depth["bids"])):
                    for level in levels:
                        events.append(BookLevelUpdate(symbol, side, float(Decimal(level["price"]["text"])),
                            float(Decimal(level["quantity"]["text"])), envelope["send_time_ms"]))
                if frame["top"] is not None:
                    events.append(TopOfBookUpdate(symbol, frame["top"][0], frame["top"][1], envelope["send_time_ms"]))
            elif envelope.get("book_ticker") is not None:
                excluded["book_ticker_frames_not_a_paper_source"] += 1
    return events, excluded


def _kind(event):
    return (PaperEventType.MARKET_TRADE if type(event) is AggressiveTradeEvent else
            PaperEventType.BOOK_UPDATE if type(event) is BookLevelUpdate else PaperEventType.TOP_OF_BOOK_UPDATE)


def native_replay(records, events, amount_step, symbol="ETH/USDT"):
    """Re-run PaperExchange on the reconstructed events and the journal's own submissions.

    FAITHFUL only if every cycle processes exactly the journal's events (type, time,
    trade id, order) and emits exactly its responses; otherwise nothing is claimed.
    """
    genesis = records[0][2]
    starts = [p for _, k, p in records if k == "RECOVERY_CYCLE_STARTED"]
    prepared = {p["decision_id"]: p for _, k, p in records if k == "OMS_PREPARED_BATCH"}
    feedback = {p["observing_cycle_id"]: p for _, k, p in records if k == "PAPER_FEEDBACK_OBSERVED"}
    if not starts:
        return dict(status="NO_CYCLES")
    lifecycle_events = {}
    for payload in feedback.values():
        for event in payload["processed_event_metadata"]:
            if event["client_order_id"]:
                lifecycle_events[(event["client_order_id"], event["event_type"])] = event["scheduled_at_ms"]
    exchange = PaperExchange(SimulatedClock(starts[0]["previous_frontier_ms"]), EventQueue(), max_book_age_ms=MAX_BOOK_AGE_MS,
                             amount_steps={symbol: amount_step}, execution_session_id=genesis["session_id"])
    mismatches, queue_at_arrival = [], {}
    for start in starts:
        cycle_id, previous, target = start["cycle_id"], start["previous_frontier_ms"], start["target_exchange_ms"]
        if cycle_id not in feedback:
            mismatches.append(f"{cycle_id}: no FEEDBACK")
            break
        for event in events:
            if previous < event.exchange_timestamp_ms <= target:
                exchange.event_queue.schedule(event.exchange_timestamp_ms, _kind(event), None, previous,
                    **{dict(MARKET_TRADE="trade", BOOK_UPDATE="book_update", TOP_OF_BOOK_UPDATE="top_of_book")[_kind(event).name]: event})
        for command in prepared[cycle_id]["commands"]:
            client = command["order"]["client_order_id"]
            if command["command_type"] == "PLACE":
                order = command["order"]
                exchange.submit_place(client, order["symbol"], order["side"], _float(order["price"]), _float(order["original_quantity"]),
                    lifecycle_events[(client, "PLACE_ARRIVAL")] - previous, lifecycle_events[(client, "ORDER_ACK")] - previous)
            else:
                exchange.submit_cancel(client, lifecycle_events[(client, "CANCEL_ARRIVAL")] - previous,
                                       lifecycle_events[(client, "CANCEL_EFFECTIVE")] - previous)
        processed, responses = [], []
        stops = sorted({t for (client, kind), t in lifecycle_events.items() if kind == "PLACE_ARRIVAL" and previous < t <= target})
        for stop in stops + [target]:
            result = exchange.advance_to(stop)
            processed += result.processed_events
            responses += result.execution_responses
            for order in exchange.orders_snapshot():
                if order.arrival_at_ms == stop and order.client_order_id not in queue_at_arrival:
                    queue_at_arrival[order.client_order_id] = "KNOWN" if order.queue_initialized else "UNKNOWN"
        expected = [(e["event_type"], e["scheduled_at_ms"], e["trade_id"], e["client_order_id"])
                    for e in feedback[cycle_id]["processed_event_metadata"]]
        actual = [(e.event_type.value, e.scheduled_at_ms, e.trade.trade_id if e.trade is not None else None, e.client_order_id)
                  for e in processed]
        if actual != expected:
            mismatches.append(f"{cycle_id}: processed events differ ({len(actual)} vs {len(expected)})")
        expected = [(r["response_type"], r["client_order_id"], r["exchange_order_id"], r["processed_at_ms"],
                     r["exchange_timestamp_ms"], _float(r["fill_quantity"]), _float(r["fill_price"]))
                    for r in feedback[cycle_id]["execution_responses"]]
        actual = [(r.response_type.value, r.client_order_id, r.exchange_order_id, r.processed_at_ms, r.exchange_timestamp_ms,
                   r.fill_quantity, r.fill_price) for r in responses]
        if actual != expected:
            mismatches.append(f"{cycle_id}: responses differ")
    status = "FAITHFUL" if not mismatches else "NOT_FAITHFUL"
    return dict(status=status, mismatches=mismatches[:10], queue_at_arrival=queue_at_arrival if status == "FAITHFUL" else None,
                unmodeled=None if status != "FAITHFUL" else [dict(client_order_id=u.client_order_id, reason=u.reason,
                    trade_id=u.trade.trade_id, taker_side=u.trade.taker_side, price=repr(u.trade.price),
                    quantity=repr(u.trade.quantity), available_quantity=repr(u.available_quantity),
                    exchange_timestamp_ms=u.trade.exchange_timestamp_ms) for u in exchange.unmodeled_fill_opportunities()])


def observed(order, events, processed_trade_ids, start_frontier_ms):
    """OBSERVED feed facts around one order; Paper only ever knew events after the start frontier."""
    side, price, arrival, end = order["side"], order["price"], order["arrival_at_ms"], order["end_at_ms"]
    impacting = "SELL" if side == "BID" else "BUY"
    trades = [e for e in events if type(e) is AggressiveTradeEvent and arrival is not None and arrival <= e.exchange_timestamp_ms <= end]
    used = [t for t in trades if t.trade_id in processed_trade_ids]
    through = [t for t in used if t.taker_side == impacting and (t.price < price if side == "BID" else t.price > price)]
    at_price = [t for t in used if t.price == price]
    levels = [e for e in events if type(e) is BookLevelUpdate and e.side == side and e.price == price]
    before = [e for e in levels if arrival is not None and e.exchange_timestamp_ms <= arrival]
    admitted_before = [e for e in before if e.exchange_timestamp_ms > start_frontier_ms]
    tops = [e for e in events if type(e) is TopOfBookUpdate and arrival is not None
            and start_frontier_ms < e.exchange_timestamp_ms <= arrival]
    top = tops[-1] if tops else None
    best = None if top is None else top.best_bid if side == "BID" else top.best_ask
    position = (None if best is None else "AT_BEST" if best == price else
                "INSIDE_SPREAD" if (price > best if side == "BID" else price < best) else "BEHIND_BEST")
    level = admitted_before[-1] if admitted_before else None
    volume = lambda items: str(sum((Decimal(repr(t.quantity)) for t in items), Decimal(0)))

    def level_view(value, fresh):
        return None if value is None else dict(displayed_quantity=repr(value.displayed_quantity),
            exchange_timestamp_ms=value.exchange_timestamp_ms, age_ms=arrival - value.exchange_timestamp_ms, **fresh(value))
    return dict(
        trades_in_life=len(trades), trades_not_processed_by_paper=len(trades) - len(used),
        at_price_impacting=dict(count=sum(t.taker_side == impacting for t in at_price),
                                volume=volume([t for t in at_price if t.taker_side == impacting])),
        at_price_non_impacting=dict(count=sum(t.taker_side != impacting for t in at_price),
                                    volume=volume([t for t in at_price if t.taker_side != impacting])),
        through_limit_impacting=dict(count=len(through), volume=volume(through)),
        position_vs_top_at_arrival=position, top_at_arrival=None if top is None else [top.best_bid, top.best_ask],
        # What Paper itself could know: levels admitted after the session's start frontier.
        level_at_arrival=level_view(level, lambda v: dict(fresh_for_paper=arrival - v.exchange_timestamp_ms <= MAX_BOOK_AGE_MS)),
        # The feed's last word on the level, including pre-session history Paper never received.
        last_feed_level_before_arrival=level_view(before[-1] if before else None,
            lambda v: dict(pre_session=v.exchange_timestamp_ms <= start_frontier_ms)),
        level_updates_in_life=sum(arrival <= e.exchange_timestamp_ms <= end for e in levels) if arrival is not None else 0)


def estimate(order, facts):
    """ESTIMATE only: whether impacting volume at price exceeded the displayed size (naive FIFO)."""
    level = facts["level_at_arrival"] or facts["last_feed_level_before_arrival"]
    if level is None:
        return dict(status="NOT_ESTIMABLE_NO_LEVEL_DATA", assumptions=list(ESTIMATE_ASSUMPTIONS))
    excess = Decimal(facts["at_price_impacting"]["volume"]) - Decimal(level["displayed_quantity"])
    return dict(status="ESTIMATE_NOT_CERTIFIED", impacting_minus_displayed=str(excess),
                level_source="PAPER_ADMITTED_LEVEL" if facts["level_at_arrival"] else "PRE_SESSION_FEED_LEVEL",
                level_age_ms=level["age_ms"],
                naive_fifo_reaches_order=excess > 0,
                naive_fill_upper_bound=str(min(max(excess, Decimal(0)), Decimal(repr(order["quantity"])))),
                assumptions=list(ESTIMATE_ASSUMPTIONS))


def _stats(values):
    values = sorted(values)
    if not values:
        return None
    return dict(n=len(values), min=values[0], median=values[len(values) // 2], max=values[-1])


def execution_quality_report(trial, *, journal_path=None, replay=False):
    trial = Path(trial)
    summary = json.loads((trial / "summary.json").read_text(encoding="utf-8"))
    evidence_path = trial / "trial_evidence.ndjson"
    rows = read_evidence(evidence_path)
    header = rows[0]["payload"]
    if journal_path is None:
        candidates = sorted((trial / "recovery").glob("session-*/journal.sqlite3"))
        journal_path = candidates[0] if candidates else header["journal_path"]
    verification = verify_trial_evidence(evidence_path, journal_path, expected_final_sha256=summary.get("evidence_final_sha256"))
    records = read_journal(journal_path)
    orders, responses, final_ms, cycles = lifecycle(records)
    start_frontier = cycles[0]["previous_frontier_ms"] if cycles else None
    processed_trades = {e["trade_id"] for _, k, p in records if k == "PAPER_FEEDBACK_OBSERVED"
                        for e in p["processed_event_metadata"] if e["event_type"] == "MARKET_TRADE"}
    diagnostics = [r["payload"]["execution_diagnostics"] for r in rows
                   if r["kind"] == "CYCLE" and "execution_diagnostics" in r["payload"]]
    model = dict(source="NOT_RECORDED", unmodeled=None, queue_at_arrival=None)
    if verification.get("diagnostics") not in (None, "NOT_RECORDED"):
        recorded = [i for d in diagnostics if d.get("status") == "RECORDED" for i in d["unmodeled"]["recorded"]]
        first_views = {}
        for d in diagnostics:
            for view in d.get("orders", ()):
                if view["queue"] is not None:
                    first_views.setdefault(view["client_order_id"], view["queue"])
        model = dict(source="TRIAL_EXECUTION_DIAGNOSTICS" if verification["status"] == "QUALIFIED_EVIDENCE"
                     else "TRIAL_EXECUTION_DIAGNOSTICS_UNQUALIFIED", unmodeled=recorded,
                     unmodeled_truncated=sum(d["unmodeled"]["truncated"] for d in diagnostics if d.get("status") == "RECORDED"),
                     queue_at_arrival=None, queue_end_of_first_cycle=first_views)
    frames = trial / "frames.ndjson"
    events, excluded = frame_events(frames) if frames.exists() else ([], Counter(frames_missing=1))
    replayed = None
    if replay and events:
        plan = json.loads((trial / "plan.json").read_text(encoding="utf-8"))
        replayed = native_replay(records, events, plan["owner_inputs"]["execution_constraints"]["amount_step"])
        if model["source"] == "NOT_RECORDED" and replayed["status"] == "FAITHFUL":
            model = dict(source="NATIVE_REPLAY_FAITHFUL_TO_JOURNAL", unmodeled=replayed["unmodeled"],
                         queue_at_arrival=replayed["queue_at_arrival"])
        elif model["source"] != "NOT_RECORDED" and replayed["status"] == "FAITHFUL":
            model["queue_at_arrival"] = replayed["queue_at_arrival"]
    per_order = []
    for order in orders.values():
        facts = observed(order, events, processed_trades, start_frontier) if events else None
        mine = [u for u in model["unmodeled"] or () if u["client_order_id"] == order["client_order_id"]]
        per_order.append(dict(client_order_id=order["client_order_id"], side=order["side"], price=repr(order["price"]),
            quantity=repr(order["quantity"]),
            certified=dict(events=order["events"], responses=order["responses"], fills=order["fills"],
                           filled_quantity=order["filled_quantity"], resting_ms=order["resting_ms"], open_at_end=order["open_at_end"],
                           quote_exposure_quote_seconds=None if order["resting_ms"] is None else
                           str(Decimal(repr(order["price"])) * Decimal(repr(order["quantity"])) * order["resting_ms"] / 1000)),
            model_diagnostic=dict(source=model["source"],
                queue_at_arrival=(model.get("queue_at_arrival") or {}).get(order["client_order_id"]),
                unmodeled_count=None if model["unmodeled"] is None else len(mine),
                unmodeled_available_volume=None if model["unmodeled"] is None else
                    str(sum((Decimal(u["available_quantity"]) for u in mine), Decimal(0)))),
            observed=facts, estimate=None if facts is None else estimate(order, facts)))
    known = [o for o in per_order if o["model_diagnostic"]["queue_at_arrival"] == "KNOWN"]
    unknown = [o for o in per_order if o["model_diagnostic"]["queue_at_arrival"] == "UNKNOWN"]
    indeterminacy = Counter()
    for o in per_order:
        if o["model_diagnostic"]["queue_at_arrival"] == "UNKNOWN":
            level = (o["observed"] or {}).get("level_at_arrival")
            indeterminacy["UNKNOWN_QUEUE_" + ("NO_LEVEL_SINCE_SESSION_START" if level is None else
                          "LEVEL_STALE_AT_ARRIVAL" if not level["fresh_for_paper"] else "AMBIGUOUS_TOP_OR_LEVEL")] += 1
        if o["model_diagnostic"]["queue_at_arrival"] is None:
            indeterminacy["QUEUE_KNOWLEDGE_NOT_RECORDED"] += 1
    return dict(
        trial=str(trial), evidence=dict(status=verification["status"], diagnostics=verification.get("diagnostics"),
                                        problems=verification["problems"][:10]),
        certified=dict(orders_created=sum("PLACE_SUBMITTED" in o["events"] for o in orders.values()),
            orders_accepted=responses["ORDER_ACCEPTED"], orders_rejected=responses["ORDER_REJECTED"],
            orders_cancelled=responses["CANCEL_CONFIRMED"], fills=responses["FILL_RECEIVED"],
            filled_quantity=str(sum((Decimal(o["filled_quantity"]) for o in orders.values()), Decimal(0))),
            resting_ms=_stats([o["resting_ms"] for o in orders.values() if o["resting_ms"] is not None]),
            final_frontier_ms=final_ms),
        model_diagnostic=dict(source=model["source"], fifo_known=len(known), fifo_unknown=len(unknown),
            unmodeled_opportunities=None if model["unmodeled"] is None else len(model["unmodeled"]),
            unmodeled_available_volume=None if model["unmodeled"] is None else
                str(sum((Decimal(u["available_quantity"]) for u in model["unmodeled"]), Decimal(0))),
            native_replay=None if replayed is None else dict(status=replayed["status"], mismatches=replayed["mismatches"])),
        observed=dict(source="RECORDED_PUBLIC_FRAMES" if events else "NOT_AVAILABLE",
            through_limit_events=sum(o["observed"]["through_limit_impacting"]["count"] for o in per_order if o["observed"]),
            level_age_at_arrival_ms=_stats([o["observed"]["last_feed_level_before_arrival"]["age_ms"] for o in per_order
                                            if o["observed"] and o["observed"]["last_feed_level_before_arrival"]]),
            queue_displayed_at_arrival=[o["observed"]["last_feed_level_before_arrival"]["displayed_quantity"]
                                        for o in per_order if o["observed"] and o["observed"]["last_feed_level_before_arrival"]],
            at_price_impacting_volume=[o["observed"]["at_price_impacting"]["volume"] for o in per_order if o["observed"]],
            excluded_for_missing_data=dict(excluded) | dict(trades_in_life_not_processed_by_paper=sum(
                o["observed"]["trades_not_processed_by_paper"] for o in per_order if o["observed"]))),
        indeterminacy=dict(indeterminacy), orders=per_order,
        statement="Unmodeled opportunities and estimates are NOT executions; only CERTIFIED fills are simulated fills.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--trial", required=True)
    parser.add_argument("--journal")
    parser.add_argument("--replay", action="store_true", help="native PaperExchange replay validated against the journal")
    args = parser.parse_args()
    report = execution_quality_report(args.trial, journal_path=args.journal, replay=args.replay)
    print(json.dumps(report, indent=1, default=str))
    return 0 if report["evidence"]["status"] == "QUALIFIED_EVIDENCE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
