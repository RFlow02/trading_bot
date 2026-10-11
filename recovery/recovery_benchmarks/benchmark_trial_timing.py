"""Opt-in D1.4B-5 timing evidence: durable journal I/O and full trial lifecycle.

python -B -m recovery.recovery_benchmarks.benchmark_trial_timing io --output <outside-repo> --journals 50 --cycles 40
python -B -m recovery.recovery_benchmarks.benchmark_trial_timing trial --output <outside-repo> --trials 60

`io` re-appends payloads of a real native trajectory through the unchanged
DurableJournal (DELETE + synchronous EXTRA) on the chosen volume. With
--compare-modes it repeats the same appends on raw SQLite connections in other
journal modes: measurements only, never adopted (the frozen contract is DELETE+EXTRA).
`trial` runs native timed sessions with a declared opening window and drain.
Clock and feed are synthetic; CPU and storage costs are real. Nothing here is a
deadline guarantee or authorizes a live trial.
"""
import argparse
from dataclasses import replace
from decimal import Decimal
import json
from pathlib import Path
import sqlite3
import time

from integration.integration_files.causal_clock import ClockQualification, TimedProfile
from integration.integration_files.shadow_consumer import percentiles
from integration.integration_files.timing_envelope import trial_risk_config
from integration.integration_tests.test_causal_clock import MS, observation
from market_data.market_tests.test_mexc_causal_driver import drain, send_depth
from oms.oms_files.order_normalizer import ExecutionConstraints
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from recovery.recovery_benchmarks import benchmark_paper_qualification as native
from recovery.recovery_files import durable_journal
from recovery.recovery_files.durable_journal import DurableJournal
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.trial_contract import LastTradeTracker, OpeningWindow, VenueContract
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, runtime
from recovery.recovery_tests.test_supervised_session import NAMES, private_session, records
from recovery.recovery_tests.test_timed_session import cycle_samples, timed_market
from replay.replay_files.raw_market_models import ClockSample
from risk.risk_files.risk_models import ControlInputs

MODES = (("DELETE", "EXTRA", "FROZEN_CONTRACT"), ("TRUNCATE", "EXTRA", "NOT_AUTHORIZED"),
         ("PERSIST", "EXTRA", "NOT_AUTHORIZED"), ("WAL", "FULL", "NOT_AUTHORIZED"), ("WAL", "EXTRA", "NOT_AUTHORIZED"))


def _outside(output):
    output = Path(output).resolve()
    repo = Path(durable_journal.__file__).resolve().parents[2]
    if output == repo or repo in output.parents:
        raise ValueError("benchmark evidence must stay outside repository")
    output.mkdir(parents=True, exist_ok=False)
    return output


def _payloads(output):
    """Payloads of one real native timed_churn trajectory (30 checkpoints)."""
    result = native.trajectory(output / "source", "timed_churn", max_checkpoint=30, reconciliation_repeats=1, instrumented=False)
    rows = records(result["journal_path"])
    return [(row.event_type, json.loads(row.payload_json)) for row in rows[1:]]


def io_benchmark(output, *, journals, cycles, compare_modes):
    output = _outside(output)
    payloads = _payloads(output)[:4 * cycles]
    results, raw = {}, {}
    for mode, sync, status in (MODES if compare_modes is True else [m for m in MODES if f"{m[0]}_{m[1]}" in compare_modes]
                               if compare_modes else MODES[:1]):
        name = f"{mode}_{sync}"
        samples = {}
        for index in range(journals):
            path = output / name / f"journal-{index}.sqlite3"
            path.parent.mkdir(parents=True, exist_ok=True)
            if status == "FROZEN_CONTRACT":
                journal = DurableJournal(path, storage_mode="DELETE")  # preserve the named historical baseline
                append = lambda **values: journal.append(**values)
                close = journal.close
            else:  # same schema/statement/transaction shape, other journal mode: comparison only
                connection = sqlite3.connect(path, isolation_level=None, timeout=1.0)
                connection.execute(f"PRAGMA journal_mode = {mode}")
                connection.execute(f"PRAGMA synchronous = {sync}")
                connection.execute(durable_journal._SCHEMA)
                def append(*, session_id, record_id, event_type, correlation_id, payload, _c=connection):
                    text = durable_journal._canonical_payload(payload)
                    _c.execute("BEGIN IMMEDIATE")
                    _c.execute("INSERT INTO journal_records (session_id, record_id, event_type, correlation_id, payload_json, "
                               "schema_version) VALUES (?, ?, ?, ?, ?, 1)", (session_id, record_id, event_type, correlation_id, text))
                    _c.execute("COMMIT")
                close = connection.close
            try:
                for number, (event_type, payload) in enumerate(payloads):
                    started = time.perf_counter_ns()
                    append(session_id="io-bench", record_id=f"{index}:{number}", event_type=event_type,
                           correlation_id=f"cycle:{number // 4}", payload=payload)
                    samples.setdefault(event_type, []).append((time.perf_counter_ns() - started) / 1e6)
            finally:
                close()
        every = [value for values in samples.values() for value in values]
        raw[name] = samples
        results[name] = dict(status=status, journals=journals, appends=len(every), all=_quantiles(every),
                             by_event_type={key: _quantiles(values) for key, values in samples.items()})
    (output / "samples.json").write_text(json.dumps({name: values for name, values in raw.items()}))
    summary = dict(kind="durable_io", payload_source="native timed_churn trajectory, 30 checkpoints",
                   cycles_per_journal=cycles, results=results, volume=str(output),
                   note="Raw comparison modes reuse schema and statements but not DurableJournal; never adopted")
    (output / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def _quantiles(values):
    rows = sorted(values)
    base = percentiles(rows)
    base["p99_9"] = rows[min(len(rows) - 1, int(0.999 * len(rows)))] if rows else None
    return base


def _venue_market():
    return json.dumps(dict(symbol="ETH/USDT", active=True, spot=True, precision=dict(price=.01, amount=.1),
        limits=dict(amount=dict(min=.1), cost=dict(min=1., max=4000000)),
        info=dict(tradeSideType=1, isSpotTradingAllowed=True, orderTypes=["LIMIT"],
                  filters=[dict(filterType="PERCENT_PRICE_BY_SIDE", bidMultiplierUp="0.005", askMultiplierDown="0.005")])),
        sort_keys=True)


def trial_run(directory, *, cadence, opening_cycles, max_cycles, deadline_ms, fill, routing_budget_ms=20,
              feedback_budget_ms=100, max_step_ms=200):
    """One native trial: P1000 / synthetic 300 ms RTT, 0 ETH / 1000 USDT, window, venue, drain, halt."""
    feed, owner, samples, names = FeedFixture(), RecoveryCoordinator(), [observation(400)], ["initialize"]
    points = {}
    def sample():
        name = names.pop(0)
        points[name] = time.perf_counter_ns()
        return samples.pop(0)
    q = ClockQualification(ClockSample(999980, 10 * MS, 2000, 1000280, 310 * MS), observation(330), 100000 * MS,
                           1, 50, 100, 0, "SYNTHETIC_300MS_RTT_NOT_PUBLIC_QUALIFICATION")
    profile = TimedProfile(qualification=q, clock_sampler=sample, publication_delay_ms=1000,
                           routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms, max_step_ms=max_step_ms,
                           expiry_margin_ms=10, completeness_ref="SYNTHETIC_P1000")
    values = runtime()
    instrument = InstrumentConstraints(0.01, 1.0)
    values.update(instrument_constraints=instrument, execution_constraints=ExecutionConstraints(instrument, 0.1, 0.1),
                  market_state=timed_market(400))
    config = trial_risk_config(values["risk_session"].risk_config, pending_new_ms=deadline_ms, cancel_pending_ms=deadline_ms)
    values["risk_session"] = replace(values["risk_session"], risk_config=config)
    tracker = LastTradeTracker()
    result = dict(cadence_ms=cadence, opening_cycles=opening_cycles, deadline_ms=deadline_ms, fill=fill,
                  routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms, cycles=[])
    try:
        owner.initialize_fresh_session(session_root=directory, initial_exchange_ms=q.exchange_interval(400 * MS)[0] - 1000,
            **{name: values[name] for name in NAMES}, timed_profile=profile, market_data_source=feed.driver,
            health_policy=POLICY, opening_window=OpeningWindow(opening_cycles), venue=VenueContract(_venue_market(), 2000, tracker))
        session = private_session(owner)
        for index in range(max_cycles):
            at = 600 + cadence * index
            source = feed.driver
            source.clock_sampler = lambda: observation(at - 10)
            old = source.health_book().top
            shift = .02 if index >= opening_cycles else 0.
            bid, ask = round(99.95 + shift, 2), round(100.05 + shift, 2)
            # One effective publication per cycle keeps the feed evidence fresh, as the native fixture does.
            quantity = str(10 + index % 2)
            nonce = source.orderbooks["ETH/USDT"]["nonce"]
            send_depth(source, feed.client, nonce + 1, nonce + 3,
                       bids=(((str(old[0]), "0"),) if old[0] != bid else ()) + ((str(bid), quantity),),
                       asks=(((str(old[1]), "0"),) if old[1] != ask else ()) + ((str(ask), "10"),))
            drain(source)
            exchange = q.exchange_interval((at - 20) * MS)[0]
            tracker.observe(trade_id=f"t{index}", price=Decimal("100.00"), exchange_timestamp_ms=exchange - 1100,
                            available=observation(at - 15))
            events = ()
            if fill and index == 12:  # resting, CANCEL pending: crossing SELL fills before effective
                from paper_execution.paper_files.paper_models import AggressiveTradeEvent
                from recovery.recovery_tests.test_timed_session import timed_event
                inside = session.paper.current_time_ms + 50  # strictly inside this cycle's frontier step
                events = (timed_event(AggressiveTradeEvent("ETH/USDT", "SELL", 99., .3, inside, f"fill-{index}"),
                                      at - 20, at - 15),)
            market = replace(timed_market(at), best_bid=bid, best_ask=ask, bid_quantity=float(quantity))
            samples[:] = cycle_samples(at)
            names[:] = ["reconciled", "D", "route_ready", "route_end", "feedback", "completion"]
            points.clear()
            started = time.perf_counter_ns()
            step = owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False), market_events=events)
            ended = time.perf_counter_ns()
            commands = [p.command.command_type.value for p in step.step.decision_result.oms_result.prepared_commands]
            result["cycles"].append(dict(cycle=index, owner_ms=(ended - started) / 1e6,
                D_to_route_ms=(points["route_end"] - points["D"]) / 1e6,
                D_to_completion_ms=(points["completion"] - points["D"]) / 1e6,
                opening=step.opening, commands=commands,
                responses=[r.response_type.value for r in step.step.feedback_result.remapped_responses]))
            if owner.drain_status()["complete"]:
                break
        result.update(drain=owner.drain_status(), completed_cycles=session.completed_cycles,
                      base_quantity=str(session.accounting.base_quantity))
        try:
            owner.halt()
            result["halt"] = "CLEAN"
        except Exception as error:
            result["halt"] = type(error).__name__ + ": " + str(error)
    except Exception as error:
        result["error"] = type(error).__name__ + ": " + str(error)
    finally:
        if private_session(owner):
            private_session(owner)._close()
        feed.close()
    return result


def trial_benchmark(output, *, trials, cadences, opening_cycles, max_cycles, deadline_ms, routing_budget_ms=20,
                    feedback_budget_ms=100):
    output = _outside(output)
    runs = []
    for number in range(trials):
        cadence = cadences[number % len(cadences)]
        runs.append(trial_run(output / f"{number:03d}_{cadence}", cadence=cadence, opening_cycles=opening_cycles[cadence],
                              max_cycles=max_cycles, deadline_ms=deadline_ms[cadence], fill=number % 4 == 3,
                              routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms))
        print(json.dumps({k: v for k, v in runs[-1].items() if k != "cycles"}), flush=True)
    every = [row for run in runs for row in run["cycles"]]
    summary = dict(kind="trial_lifecycle", trials=trials, cadences=list(cadences), opening_cycles=opening_cycles,
        routing_budget_ms=routing_budget_ms, feedback_budget_ms=feedback_budget_ms,
        D_to_route_over_budget=sum(r["D_to_route_ms"] > routing_budget_ms for r in every),
        D_to_completion_over_budget=sum(r["D_to_completion_ms"] > feedback_budget_ms for r in every),
        deadline_ms=deadline_ms, cycles=len(every), D_to_route_ms=_quantiles([r["D_to_route_ms"] for r in every]),
        D_to_completion_ms=_quantiles([r["D_to_completion_ms"] for r in every]),
        owner_ms=_quantiles([r["owner_ms"] for r in every]), runs=runs,
        limitations=["Synthetic Clock and feed; CPU and SQLite I/O real", "Not a live deadline guarantee"])
    (output / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("io", "trial"))
    parser.add_argument("--output", required=True)
    parser.add_argument("--journals", type=int, default=50)
    parser.add_argument("--cycles", type=int, default=40)
    parser.add_argument("--compare-modes", action="store_true")
    parser.add_argument("--modes", nargs="+", help="explicit subset, e.g. DELETE_EXTRA WAL_FULL PERSIST_EXTRA")
    parser.add_argument("--trials", type=int, default=60)
    parser.add_argument("--max-cycles", type=int, default=40)
    parser.add_argument("--plan", help="JSON with opening_cycles and deadline_ms per cadence")
    args = parser.parse_args()
    if args.kind == "io":
        io_benchmark(args.output, journals=args.journals, cycles=args.cycles,
                     compare_modes=tuple(args.modes) if args.modes else args.compare_modes)
    else:
        plan = json.loads(Path(args.plan).read_text())
        trial_benchmark(args.output, trials=args.trials, cadences=tuple(int(k) for k in plan["opening_cycles"]),
            opening_cycles={int(k): v for k, v in plan["opening_cycles"].items()},
            max_cycles=args.max_cycles, deadline_ms={int(k): v for k, v in plan["deadline_ms"].items()},
            routing_budget_ms=plan.get("routing_budget_ms", 20), feedback_budget_ms=plan.get("feedback_budget_ms", 100))
