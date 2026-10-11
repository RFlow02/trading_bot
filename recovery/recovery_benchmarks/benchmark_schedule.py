"""Opt-in D1.4B-7 Gate B: decision calendars against the native timed session.

python -B -m recovery.recovery_benchmarks.benchmark_schedule --output <outside-repo>

Deterministic replay. The monotonic timeline (wake jitter, pre-D work, stalls,
COMMIT offsets) is synthetic and declared per scenario; the session, CycleClock,
Risk, OMS, PaperExchange, Accounting and WAL journal are native and unchanged.
Every frontier, compensation, visibility and Risk value is read from the owned
session or its journal, never recomputed by this harness. No network, no order
endpoint, no live Paper.
"""
import argparse
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import random

from integration.integration_files.causal_clock import ClockQualification, TimedProfile
from integration.integration_files.decision_schedule import DecisionSchedule
from integration.integration_files.timing_envelope import trial_risk_config
from integration.integration_tests.test_causal_clock import MS, observation
from market_data.market_tests.test_mexc_causal_driver import drain, send_depth
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.paper_models import AggressiveTradeEvent
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from recovery.recovery_benchmarks.benchmark_trial_timing import _outside, _venue_market
from recovery.recovery_files.fresh_session import TimedCycleResult
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.trial_contract import LastTradeTracker, OpeningWindow, VenueContract
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, runtime
from recovery.recovery_tests.test_supervised_session import NAMES, private_session, records
from recovery.recovery_tests.test_timed_session import timed_event, timed_market
from replay.replay_files.raw_market_models import ClockSample
from risk.risk_files.risk_models import ControlInputs

P = 1000
CALENDARS = {"A_relative_step200": ("RELATIVE", 200), "B_absolute_step200": ("ABSOLUTE", 200),
             "C_absolute_step250": ("ABSOLUTE", 250), "D_relative_step250": ("RELATIVE", 250)}
OFFSETS = (10, 15, 20, 30)  # route_ready, route_end, feedback, completion after D (synthetic ms)


def scenario(name, index, rng):
    """(wake jitter ms, pre-D ms, cycle offsets) for cycle index. Declared, deterministic."""
    jitter, pre, offsets = 1, 5, OFFSETS
    if name == "small_persistent_jitter":
        jitter, pre = rng.randint(2, 9), rng.randint(4, 12)
    elif name == "cumulative_delay":
        pre = 25  # every cycle spends 25 ms before D (e.g. slow reconciliation)
    elif name == "stall_175" and index == 5:
        jitter = 175
    elif name == "stall_over_cadence" and index == 5:
        jitter = 450
    elif name == "repeated_stalls" and index in (3, 4, 9, 10):
        jitter = 230
    elif name == "extreme_commit" and index == 6:
        offsets = (10, 15, 20, 77 + 40)  # completion beyond Bfeedback: must fail closed
    elif name == "extreme_route" and index == 6:
        offsets = (10, 55 + 20, 80, 90)  # route_end beyond Broute: must fail closed
    return jitter, pre, offsets


def scheduled_run(directory, *, calendar, cadence, max_step, scenario_name, opening=13, deadline_ms=1877,
                  routing_budget_ms=55, feedback_budget_ms=77, max_cycles=60, fill=True, deferred=True,
                  expires_ms=100000, seed=7):
    mode = calendar
    rng = random.Random(seed)
    feed, owner, names, samples = FeedFixture(), RecoveryCoordinator(), ["initialize"], [observation(400)]
    def sample():
        names.pop(0)
        return samples.pop(0)
    q = ClockQualification(ClockSample(999980, 10 * MS, 2000, 1000280, 310 * MS), observation(330), expires_ms * MS,
                           1, 50, 100, 0, "SYNTHETIC_300MS_RTT_NOT_PUBLIC_QUALIFICATION")
    profile = TimedProfile(qualification=q, clock_sampler=sample, publication_delay_ms=P,
                           routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms,
                           max_step_ms=max_step, expiry_margin_ms=10, completeness_ref="SYNTHETIC_P1000")
    values = runtime()
    instrument = InstrumentConstraints(0.01, 1.0)
    values.update(instrument_constraints=instrument, execution_constraints=ExecutionConstraints(instrument, 0.1, 0.1),
                  market_state=timed_market(400))
    values["risk_session"] = replace(values["risk_session"], risk_config=trial_risk_config(
        values["risk_session"].risk_config, pending_new_ms=deadline_ms, cancel_pending_ms=deadline_ms))
    tracker = LastTradeTracker()
    schedule = DecisionSchedule(origin_ns=400 * MS, cadence_ms=cadence, mode=mode)
    result = dict(calendar=mode, cadence_ms=cadence, max_step_ms=max_step, scenario=scenario_name, opening=opening,
                  deadline_ms=deadline_ms, routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms,
                  fill=fill, deferred=deferred, expires_ms=expires_ms, cycles=[], skips=[])
    carried, injected = (), False
    try:
        owner.initialize_fresh_session(session_root=directory, initial_exchange_ms=q.exchange_interval(400 * MS)[0] - P,
            **{name: values[name] for name in NAMES}, timed_profile=profile, market_data_source=feed.driver,
            health_policy=POLICY, opening_window=OpeningWindow(opening), venue=VenueContract(_venue_market(), 2000, tracker))
        session = private_session(owner)
        now = 400
        for index in range(max_cycles):
            due = schedule.due_ns // MS
            jitter, pre, offsets = scenario(scenario_name, index, rng)
            wake = max(now, due) + jitter
            slot = schedule.start(wake * MS)
            at = wake + pre
            source = feed.driver
            source.clock_sampler = lambda: observation(at - 10)
            old = source.health_book().top
            shift = .02 if index >= opening else 0.
            bid, ask = round(99.95 + shift, 2), round(100.05 + shift, 2)
            quantity = str(10 + index % 2)
            nonce = source.orderbooks["ETH/USDT"]["nonce"]
            send_depth(source, feed.client, nonce + 1, nonce + 3,
                       bids=(((str(old[0]), "0"),) if old[0] != bid else ()) + ((str(bid), quantity),),
                       asks=(((str(old[1]), "0"),) if old[1] != ask else ()) + ((str(ask), "10"),))
            drain(source)
            lower = q.exchange_interval(at * MS)[0]
            tracker.observe(trade_id=f"t{index}", price=Decimal("100.00"), exchange_timestamp_ms=lower - 1100,
                            available=observation(at - 15))
            events = list(carried)
            frontier = session.paper.current_time_ms
            if fill and index == 12:  # resting order, crossing SELL inside this cycle's step
                events.append(timed_event(AggressiveTradeEvent("ETH/USDT", "SELL", 99., .3, frontier + 50, f"fill-{index}"),
                                          at - 20, at - 15))
            if deferred and index == 2 and not injected:  # beyond the cutoff now: DEFER, admitted later
                injected = True
                events.append(timed_event(AggressiveTradeEvent("ETH/USDT", "BUY", 101., .1, lower - P + 120, "late-1"),
                                          at - 20, at - 15))
                events.append(timed_event(AggressiveTradeEvent("ETH/USDT", "BUY", 101., .1, lower - P + 150, "late-2"),
                                          at + 2, at + 3))  # not yet available at D
            market = replace(timed_market(at), best_bid=bid, best_ask=ask, bid_quantity=float(quantity))
            samples[:] = (observation(at - 1), observation(at)) + tuple(observation(at + o) for o in offsets)
            names[:] = ["reconciled", "D", "route_ready", "route_end", "feedback", "completion"]
            row = dict(cycle=index, slot=slot["slot"], due_ms=slot["due_ns"] // MS, wake_ms=wake, D_ms=at,
                       lateness_ms=slot["lateness_ns"] / MS, cutoff_ms=lower - P, previous_frontier_ms=frontier)
            try:
                step = owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False),
                                             market_events=tuple(events))
            except Exception as error:
                row["error"] = type(error).__name__ + ": " + str(error)
                result["cycles"].append(row)
                result["stop"] = "CYCLE_FAILED"
                break
            if type(step) is not TimedCycleResult:
                result["skips"].append(dict(cycle=index, D_ms=at, reason=step.reason))
                carried = tuple(step.market_events) if hasattr(step, "market_events") else tuple(events)
                if step.reason == "QUALIFICATION_EXPIRING":
                    result["stop"] = "QUALIFICATION_EXPIRING"
                    break
                now = at + 5
                schedule.next_due(now * MS)
                continue
            carried = step.deferred_events
            decision = step.step.decision_result.risk_result.risk_decision
            row.update(target_frontier_ms=session.paper.current_time_ms,
                       lag_after_ms=lower - P - session.paper.current_time_ms,
                       commands=[(p.command.command_type.value, p.order.client_order_id)
                                 for p in step.step.decision_result.oms_result.prepared_commands],
                       responses=[(r.response_type.value, r.client_order_id)
                                  for r in step.step.feedback_result.remapped_responses],
                       risk=dict(action=decision.action.name, reasons=list(decision.reason_codes)),
                       deferred=len(step.deferred_events), admitted=len(events) - len(step.deferred_events),
                       window_closed=step.opening["window_closed"], base_quantity=str(session.accounting.base_quantity))
            result["cycles"].append(row)
            now = at + offsets[-1] + 5
            schedule.next_due(now * MS)
            if owner.drain_status()["complete"]:
                result["stop"] = "DRAINED"
                break
        else:
            result["stop"] = "MAX_CYCLES"
        if owner.state.value == "RUNNING":
            result["drain"] = owner.drain_status()
            try:
                owner.halt()
                result["halt"] = "CLEAN"
            except Exception as error:
                result["halt"] = "HALT_NOT_CLEAN: " + str(error)
        else:
            result["halt"] = "QUARANTINED"
        result["skipped_slots"] = schedule.skipped_slots
        path = next(Path(directory).rglob("journal.sqlite3"))
        starts = {json.loads(r.payload_json)["cycle_id"].rsplit(":", 1)[1]: json.loads(r.payload_json)
                  for r in records(path) if r.event_type == "RECOVERY_CYCLE_STARTED"}
        for row in result["cycles"]:
            start = starts.get(str(row["cycle"] - sum(s["cycle"] < row["cycle"] for s in result["skips"])))
            if start:  # authoritative START evidence of the same cycle
                row.update(compensation_ms=start["compensation_ms"], journal_target_ms=start["target_exchange_ms"],
                           journal_previous_ms=start["previous_frontier_ms"])
        result["markers"] = sorted(p.name for p in Path(directory).rglob("*.json"))
    except Exception as error:
        result["error"] = type(error).__name__ + ": " + str(error)
    finally:
        if private_session(owner):
            private_session(owner)._close()
        feed.close()
    result.update(summarize(result))
    return result


def summarize(run):
    rows = [r for r in run["cycles"] if "target_frontier_ms" in r]
    placed, acked, cancel_routed, confirmed = {}, {}, {}, {}
    for r in rows:
        for kind, cid in r["commands"]:
            (placed if kind == "PLACE" else cancel_routed).setdefault(cid, r["D_ms"])
        for kind, cid in r["responses"]:
            if kind == "ORDER_ACCEPTED":
                acked.setdefault(cid, r["D_ms"])
            elif kind == "CANCEL_CONFIRMED":
                confirmed.setdefault(cid, r["D_ms"])
    spacing = [b["D_ms"] - a["D_ms"] for a, b in zip(run["cycles"], run["cycles"][1:])]
    invariants = dict(
        target_within_cutoff=all(r["target_frontier_ms"] <= r["cutoff_ms"] for r in rows),
        frontier_strictly_increasing=all(r["target_frontier_ms"] > r["previous_frontier_ms"] for r in rows),
        journal_matches_session=all(r.get("journal_target_ms", r["target_frontier_ms"]) == r["target_frontier_ms"]
                                    for r in rows),
        no_burst=all(value >= run["cadence_ms"] // 2 for value in spacing) if run["calendar"] == "ABSOLUTE" else None)
    return dict(invariants=invariants,
        max_lag_ms=max((r["lag_after_ms"] for r in rows), default=None),
        final_lag_ms=rows[-1]["lag_after_ms"] if rows else None,
        max_compensation_ms=max((r.get("compensation_ms", 0) for r in rows), default=None),
        max_lateness_ms=max((r["lateness_ms"] for r in run["cycles"]), default=None),
        min_spacing_ms=min(spacing, default=None),
        ack_age_ms=[acked[c] - placed[c] for c in acked if c in placed],
        cancel_age_ms=[confirmed[c] - cancel_routed[c] for c in confirmed if c in cancel_routed],
        risk_actions=sorted({r["risk"]["action"] for r in rows}),
        risk_reasons=sorted({x for r in rows for x in r["risk"]["reasons"]}),
        completed=len(rows), skips=len(run["skips"]))


def campaign(output, *, cadence=200, scenarios=None, opening=13, deadline_ms=1877, routing=55, feedback=77):
    output = _outside(output)
    scenarios = scenarios or ("nominal", "small_persistent_jitter", "cumulative_delay", "stall_175", "stall_over_cadence",
                              "repeated_stalls", "extreme_commit", "extreme_route", "near_clock_expiry")
    runs = []
    for name in scenarios:
        for label, (mode, step) in CALENDARS.items():
            run = scheduled_run(output / f"{name}_{label}", calendar=mode, cadence=cadence, max_step=step,
                scenario_name=name, opening=opening, deadline_ms=deadline_ms, routing_budget_ms=routing,
                feedback_budget_ms=feedback, expires_ms=2650 if name == "near_clock_expiry" else 100000)
            run["label"] = label
            runs.append(run)
            print(json.dumps({k: run.get(k) for k in ("scenario", "label", "stop", "halt", "completed", "max_lag_ms",
                "final_lag_ms", "max_compensation_ms", "ack_age_ms", "cancel_age_ms", "invariants", "error")}), flush=True)
    (output / "summary.json").write_text(json.dumps(dict(kind="schedule_comparison", cadence_ms=cadence,
        calendars=CALENDARS, runs=runs, limitation="synthetic monotonic timeline; native owners and WAL journal"), indent=1))
    return runs


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--cadence", type=int, default=200)
    parser.add_argument("--opening", type=int, default=13)
    parser.add_argument("--deadline", type=int, default=1877)
    parser.add_argument("--route", type=int, default=55)
    parser.add_argument("--feedback", type=int, default=77)
    parser.add_argument("--scenarios", nargs="*")
    args = parser.parse_args()
    campaign(args.output, cadence=args.cadence, scenarios=args.scenarios, opening=args.opening,
             deadline_ms=args.deadline, routing=args.route, feedback=args.feedback)
