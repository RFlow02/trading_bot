"""ER05-C invariants on the executed replay of the real D1.4B-6 capture (offline, deterministic)."""
from decimal import Decimal
import json

import pytest

from research.ER05_C_ETH_STATEFUL_REPLAY import replay as er


@pytest.fixture(scope="module")
def trace():
    return er.run()


@pytest.fixture(scope="module")
def executed(trace):
    return [c for c in trace["cycles"] if "accounting" in c]


def fills_of(trace):
    return [r for c in trace["cycles"] for r in c.get("responses", ()) if r.get("fill_id")]


def test_inputs_seed_and_clock_verified(trace):
    header = trace["header"]
    assert header["inputs"]["pass"] and header["seed"]["pass"]
    assert header["captured_events"]["availability_monotone_in_receipt_order"]
    assert header["clock"]["local_drift_ppm"] == 100  # the session's operational qualification (Addendum 1)


def test_replay_runs_to_the_end_without_stop(trace, executed):
    assert trace["stop"] is None
    assert executed and len(executed) == len(trace["cycles"])


def test_admission_and_market_snapshot_are_causal(executed):
    for c in executed:
        check = c["admission_check"]
        assert check["all_available_at_decision"] and check["all_inside_frontier"], c["cycle"]
        assert c["market"]["top_age_ms"] >= 0
        assert c["frontier_previous_ms"] < c["frontier_target_ms"] <= c["exchange_interval_ms"][0] - er.PARAMS["publication_delay_ms"]


def test_market_snapshot_ignores_future_frames():
    summary = json.loads((er.SHADOW / "summary.json").read_text(encoding="utf-8"))
    q = er.original_qualification(summary)
    rows = er.load_frame_rows()
    offsets = er.WallOffsets(q, rows)
    tops = [r for r in rows if r["disposition"] == "APPLIED" and r["state"] == "ACTIVE" and r["top"] is not None]
    decision = tops[len(tops) // 2]["available"].monotonic_after_ns + 37 * er.NS
    mutated = [r if r["available"].monotonic_after_ns <= decision else dict(r, top=(1.0, 2.0, 3.0, 4.0), send_time_ms=0)
               for r in tops]
    assert er.market_state_at(q, offsets, decision, tops, []) == er.market_state_at(q, offsets, decision, mutated, [])


def test_local_time_and_frontier_advance_monotonically(executed):
    locals_ = [c["decision_local_ms"] for c in executed]
    assert all(a < b for a, b in zip(locals_, locals_[1:]))
    assert all(a["frontier_target_ms"] == b["frontier_previous_ms"] for a, b in zip(executed, executed[1:]))


def test_fills_are_native_unique_and_after_arrival(trace):
    fills = fills_of(trace)
    ids = [f["fill_id"] for f in fills]
    assert len(ids) == len(set(ids)) == trace["final"]["fill_count"]
    applied = [i for c in trace["cycles"] for i in c.get("applied_fill_ids", ())]
    assert sorted(applied) == sorted(ids)
    for f in fills:
        assert f["order_arrival_ms"] is not None and f["exchange_ms"] >= f["order_arrival_ms"] > f["order_submitted_ms"]


def test_unknown_queue_opportunities_never_become_fills(trace):
    """An at-price trade with unknown queue is only an opportunity. A fill of the same order at the same
    millisecond must be caused by a distinct trade printed strictly through the order price."""
    trades = [i.event for i in er.captured_events(path=er.SHADOW / "frames.ndjson").timed
              if isinstance(i.event, er.AggressiveTradeEvent)]
    fills = {(f["client_order_id"], f["exchange_ms"]): f for f in fills_of(trace)}
    opportunities = [u for c in trace["cycles"] for u in c.get("unmodeled_opportunities", ())]
    assert opportunities
    for u in opportunities:
        assert u["reason"] == "unknown_queue"
        fill = fills.get((u["client_order_id"], u["exchange_ms"]))
        if fill is None:
            continue
        price = float(fill["price"])
        through = [t for t in trades if t.exchange_timestamp_ms == u["exchange_ms"]
                   and t.trade_id != u["trade_id"]
                   and (t.price < price if fill["side"] == "BID" else t.price > price)
                   and t.taker_side == ("SELL" if fill["side"] == "BID" else "BUY")]
        assert through, (u, fill)


def test_accounting_reconciles_with_independent_oracle(trace):
    oracle = trace["final"]["oracle"]
    assert oracle["quote_matches"] and oracle["base_matches"] and oracle["fees_match"]
    assert oracle["realized_abs_diff"] < 1e-18


def test_capital_reservations_consistent_every_cycle(executed):
    for c in executed:
        assert c["capital"]["ok"], c["cycle"]
        assert Decimal(c["accounting"]["quote"]) >= 0 and Decimal(c["accounting"]["base"]) >= 0
        assert not c["paper_failed"]


def test_drain_places_nothing_and_ends_flat_in_orders(trace, executed):
    for c in executed:
        if c["manual_kill"]:
            assert all(cmd[0] != "PLACE" for cmd in c["commands"]), c["cycle"]
            assert c["risk"]["action"] == "HARD_STOP"
    assert trace["final"]["active_orders_at_end"] == []


def test_ask_never_exceeds_owned_base(executed):
    for c in executed:
        asks = sum(Decimal(o[3]) - Decimal(o[4]) for o in c["active_orders"] if o[1] == "ASK")
        assert asks <= Decimal(c["accounting"]["base"]), c["cycle"]


def test_replay_is_deterministic_in_process(trace):
    assert er.canonical(er.run()) == er.canonical(trace)
