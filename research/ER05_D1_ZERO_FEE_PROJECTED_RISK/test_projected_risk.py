"""ER05-D1 deterministic tests: projected inventory exposure, reference guard, fee comparison (offline)."""
from fractions import Fraction as F
import json
from pathlib import Path

import pytest

from research.ER05_D1_ZERO_FEE_PROJECTED_RISK import compare_fees as cf
from research.ER05_D1_ZERO_FEE_PROJECTED_RISK import projected_risk as pr

HERE = Path(__file__).resolve().parent
FEE_TRACE = HERE.parent / "ER05_C_ETH_STATEFUL_REPLAY" / "results" / "TRACE.json"
ZERO_TRACE = HERE / "results" / "TRACE_ZERO_FEE.json"
L = F(9, 10)
GRID = dict(amount_step=F(1, 100), minimum_amount=F(1, 100), minimum_notional=F(1))


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def fee_analysis():
    return pr.analyse(load(FEE_TRACE))


@pytest.fixture(scope="module")
def zero_analysis():
    return pr.analyse(load(ZERO_TRACE))


# --- reference guard, synthetic -------------------------------------------------------------------------------

def test_guard_bounds_ratio_exactly_and_is_maximal_on_grid():
    base, quote, mark, fee = F(0), F(1000), F(100), F(1, 1000)
    proposed = [pr.Bid(F(99), F(95, 10))]          # 940.4 USDT with fee: funded, but R2 = 0.94 > 0.9
    assert pr.project(base, quote, mark, fee, proposed)["ratio"] > L
    kept, decisions, flag = pr.guard_new_bids(base, quote, mark, fee, [], proposed, limit_ratio=L, **GRID)
    assert flag == "OK" and decisions[0]["action"] == "TRIM"
    assert pr.project(base, quote, mark, fee, kept)["ratio"] <= L
    one_more = [pr.Bid(F(99), kept[0].quantity + GRID["amount_step"])]
    assert pr.project(base, quote, mark, fee, one_more)["ratio"] > L


def test_resting_and_cancel_pending_bids_are_counted_and_never_removed():
    base, quote, mark, fee = F(4), F(500), F(100), F(0)
    resting = [pr.Bid(F(99), F(2), cancel_pending=True), pr.Bid(F(98), F(1), cancelling_now=True)]
    new = [pr.Bid(F(99), F(2))]
    without = pr.guard_new_bids(base, quote, mark, fee, [], new, limit_ratio=L, **GRID)[0]
    with_resting, _, flag = pr.guard_new_bids(base, quote, mark, fee, resting, new, limit_ratio=L, **GRID)
    assert flag == "OK"
    assert sum(b.quantity for b in with_resting) < sum(b.quantity for b in without)
    assert all(b not in with_resting for b in resting)  # output contains only (possibly trimmed) NEW orders
    assert pr.project(base, quote, mark, fee, resting + with_resting)["ratio"] <= L


def test_resting_exposure_over_limit_is_flagged_non_preventable_without_fake_cancel():
    base, quote, mark, fee = F(8), F(150), F(100), F(1, 1000)
    resting = [pr.Bid(F(99), F(1), cancel_pending=True)]
    assert pr.project(base, quote, mark, fee, resting)["ratio"] > L
    kept, decisions, flag = pr.guard_new_bids(base, quote, mark, fee, resting, [pr.Bid(F(98), F(1, 10))], limit_ratio=L, **GRID)
    assert flag == "NON_PREVENTABLE_RESTING_EXPOSURE" and kept == [] and decisions[0]["action"] == "DROP"
    # The guard cannot reduce resting exposure: R1 is unchanged by any guard decision.
    assert pr.project(base, quote, mark, fee, resting)["ratio"] > L


def test_higher_fee_reduces_new_bid_room():
    args = dict(base=F(2), quote=F(800), mark=F(100), price=F(99), limit_ratio=L)
    low = pr.max_new_bid_quantity(fee=F(0), **args)
    high = pr.max_new_bid_quantity(fee=F(2, 1000), **args)
    assert F(0) < high < low


def test_notional_limit_can_bind_before_ratio():
    quantity = pr.max_new_bid_quantity(F(5), F(5000), F(100), F(0), F(99), L, max_notional=F(900))
    assert quantity == F(4)          # 900/100 - 5 base; the ratio alone would allow far more


def test_new_bid_below_minimum_after_trim_is_dropped():
    base, quote, mark, fee = F(894, 100), F(100), F(100), F(0)   # ratio just below 0.9
    kept, decisions, _ = pr.guard_new_bids(base, quote, mark, fee, [], [pr.Bid(F(99), F(1))], limit_ratio=L,
                                           amount_step=F(1, 100000), minimum_amount=F(1, 10000), minimum_notional=F(5))
    assert kept == [] and decisions[0]["action"] == "DROP"


def minimal_trace():
    header = dict(params=dict(fees=dict(maker_rate="0"), capital=dict(base="0", quote="1000")),
                  constraints=dict(amount_step=0.01, minimum_amount=0.01, min_notional=1.0))
    def cycle(k, commands, active, base, quote):
        return dict(cycle=k, t_session_s=float(k), market=dict(best_bid="99.5", best_ask="100.5"), commands=commands,
                    risk=dict(action="ALLOW"), responses=[], active_orders=active,
                    accounting=dict(base=base, quote=quote))
    active = [["b1", "BID", "99", "5", "2", "NEW", True], ["a1", "ASK", "101", "1", "0", "NEW", False]]
    return dict(header=header, cycles=[
        cycle(1, [["PLACE", "b1", "BID", "99", "5"]], active, "1", "800"),
        cycle(2, [["CANCEL", "b1", "BID", "99", "5"], ["PLACE", "b2", "BID", "98", "1"]], [], "1", "800"),
    ])


def test_projection_uses_partial_remainder_counts_cancelling_bids_and_ignores_asks():
    rows = pr.cycle_rows(minimal_trace())
    second = rows[1]
    assert second["resting_bids"] == 1 and second["resting_bid_quantity"] == 3.0   # 5 - 2 partial, ASK ignored
    assert second["resting_cancel_pending"] == 1 and second["resting_cancelled_this_cycle"] == 1
    base, quote, mark = F(1), F(800), F(100)
    expected = pr.project(base, quote, mark, F(0), [pr.Bid(F(99), F(3)), pr.Bid(F(98), F(1))])["ratio"]
    assert second["R2"] == float(expected)


# --- real ER05-C traces ----------------------------------------------------------------------------------------

def test_first_potential_breach_precedes_realized_breach_and_current_check_is_blind(fee_analysis):
    b = fee_analysis["first_breach"]
    assert b["strategic_max_ratio_0_9"]["batch_R2"] == 69
    assert b["strategic_max_ratio_0_9"]["resting_R1"] == 70
    assert b["strategic_max_ratio_0_9"]["realized_after_feedback"] == 73
    assert b["risk_hard_max_ratio_0_95"]["batch_R2"] == 69 and b["risk_hard_max_ratio_0_95"]["realized_after_feedback"] == 74
    assert b["risk_max_base_notional_900"]["batch_N2"] == 69
    row = next(r for r in fee_analysis["rows"] if r["cycle"] == 69)
    assert row["R0"] < 0.9 < row["R2"]          # today's binary ratio gate sees 0.80 and allows the full batch


def test_breach_fills_come_from_bids_placed_at_first_potential_breach():
    trace = load(FEE_TRACE)
    placed_69 = {x[1] for c in trace["cycles"] if c["cycle"] == 69 for x in c["commands"] if x[0] == "PLACE" and x[2] == "BID"}
    breach_fills = {r["client_order_id"] for c in trace["cycles"] if c["cycle"] in (73, 74)
                    for r in c["responses"] if r.get("fill_id") and r["side"] == "BID"}
    assert breach_fills and breach_fills <= placed_69


def test_cancel_requested_before_breach_cannot_prevent_fills(fee_analysis):
    trace = load(FEE_TRACE)
    cancel_cycle = {x[1]: c["cycle"] for c in trace["cycles"] for x in c["commands"] if x[0] == "CANCEL" and x[2] == "BID"}
    fills = [(c["cycle"], r["client_order_id"]) for c in trace["cycles"] if c["cycle"] in (73, 74)
             for r in c["responses"] if r.get("fill_id") and r["side"] == "BID"]
    assert all(cancel_cycle.get(cid) is not None and cancel_cycle[cid] < cycle for cycle, cid in fills)
    rows = {r["cycle"]: r for r in fee_analysis["rows"]}
    assert all(rows[k]["R1"] > 0.9 and rows[k]["guard_flag"] == "NON_PREVENTABLE_RESTING_EXPOSURE" for k in (70, 71, 72, 73))


def test_guard_acts_only_on_new_bids_and_bounds_every_preventable_batch(fee_analysis, zero_analysis):
    for analysis in (fee_analysis, zero_analysis):
        guard = analysis["guard"]
        assert guard["cycles_trimming_or_dropping"] == [69, 79]
        assert guard["guarded_R2_and_N2_within_limits_when_preventable"]
        assert analysis["max"]["R2_guarded_where_guard_can_act"] <= 0.9
    row = next(r for r in fee_analysis["rows"] if r["cycle"] == 69)
    assert [d["action"] for d in row["guard_decisions"]] == ["KEEP_AS_PROPOSED", "TRIM", "DROP"]


def test_zero_fee_replay_has_the_same_first_potential_and_realized_breach(zero_analysis):
    b = zero_analysis["first_breach"]["strategic_max_ratio_0_9"]
    assert (b["batch_R2"], b["resting_R1"], b["realized_after_feedback"]) == (69, 70, 73)


def test_fee_comparison_is_exact_and_reproducible():
    stored = load(HERE / "results" / "FEE_COMPARISON.json")
    recomputed = json.loads(json.dumps(cf.compare(load(FEE_TRACE), load(ZERO_TRACE)), sort_keys=True))
    assert recomputed == stored
    assert stored["first_divergence"]["commands"]["cycle"] == 69
    assert stored["first_divergence"]["fills"]["cycle"] == 73
    assert stored["maker_fee_0"]["fees_paid"] in ("0", "0E-7")
    assert stored["maker_fee_0_001"]["fills_on_crossed_arrival_orders"] == stored["maker_fee_0"]["fills_on_crossed_arrival_orders"] == 9
