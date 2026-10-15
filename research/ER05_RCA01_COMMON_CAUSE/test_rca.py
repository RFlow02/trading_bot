"""ER05-RCA-01 deterministic tests: timestamps, signs, causal availability, classifications,
accounting consistency with EXE-01, and deliberate falsification of the decision rules."""
from fractions import Fraction

import pytest

from research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.diagnose import decompose
from research.ER05_RCA01_COMMON_CAUSE import evaluate
from research.ER05_RCA01_COMMON_CAUSE.rca import (blind_flags, first_after_gap, gap_index, outcome, quote_metrics,
    resting_deterioration, spearman, timing_terms, venue_age_identity_error)

P = Fraction(100)


# ---- signs: attractiveness to Stark versus competitiveness to takers ---------------------

def test_market_moving_away_from_a_bid_improves_edge_and_reduces_competitiveness():
    m = quote_metrics('BID', P, mid_dec=Fraction(101), mid_arr=Fraction(102), touch_dec_same=Fraction(1005, 10),
                      touch_arr_same=Fraction(1015, 10), touch_arr_opposite=Fraction(1025, 10))
    assert m['displacement_bps'] == pytest.approx(100.0) and m['deterioration_bps'] == pytest.approx(-100.0)
    assert m['competitiveness_change_bps'] == pytest.approx(-100.0)       # further behind the touch
    assert m['cross_margin_arr_bps'] < 0


def test_market_moving_toward_an_ask_deteriorates_it_and_makes_it_more_competitive():
    m = quote_metrics('ASK', P, mid_dec=Fraction(99), mid_arr=Fraction(995, 10), touch_dec_same=Fraction(995, 10),
                      touch_arr_same=Fraction(100), touch_arr_opposite=Fraction(99))
    assert m['edge_dec_bps'] == pytest.approx(100.0) and m['edge_arr_bps'] == pytest.approx(50.0)
    assert m['deterioration_bps'] == pytest.approx(50.0) and m['displacement_bps'] == pytest.approx(-50.0)
    assert m['competitiveness_change_bps'] == pytest.approx(50.0)        # now at the touch
    assert m['cross_margin_arr_bps'] == pytest.approx(-100.0)            # best bid 99 below our ask 100: not crossed


def test_cross_margin_flags_a_crossing_arrival_for_each_side():
    bid = quote_metrics('BID', P, Fraction(99), Fraction(99), Fraction(99), Fraction(99), touch_arr_opposite=Fraction(100))
    ask = quote_metrics('ASK', P, Fraction(101), Fraction(101), Fraction(101), Fraction(101), touch_arr_opposite=Fraction(100))
    assert bid['cross_margin_arr_bps'] == 0 and ask['cross_margin_arr_bps'] == 0     # locked: maker-reject region
    resting = quote_metrics('BID', P, Fraction(101), Fraction(101), Fraction(100), Fraction(100), touch_arr_opposite=Fraction(102))
    assert resting['cross_margin_arr_bps'] < 0
    assert quote_metrics('BID', P, Fraction(101), Fraction(101), Fraction(100), None, None)['cross_margin_arr_bps'] is None


def test_deterioration_is_exactly_minus_displacement():
    for side in ('BID', 'ASK'):
        m = quote_metrics(side, Fraction(2516), Fraction(25163, 10), Fraction(25159, 10), Fraction(2516), Fraction(2516), Fraction(25162, 10))
        assert m['deterioration_bps'] == pytest.approx(-m['displacement_bps'], abs=1e-12)


# ---- accounting consistency with EXE-01 -----------------------------------------------------

def test_resting_deterioration_equals_minus_exe01_B_per_unit():
    q = Fraction(3)
    for side in ('BID', 'ASK'):
        parts = decompose(side, q, P, Fraction(1005, 10), Fraction(99), Fraction(98), Fraction(101))
        exact, in_bps = resting_deterioration(side, P, Fraction(1005, 10), Fraction(99))
        assert exact * q == -parts['B']
        assert in_bps == pytest.approx(float(exact / P * 10000))


# ---- timestamps and causal availability --------------------------------------------------------

def test_information_age_uses_only_the_local_clock_and_venue_age_identity_holds():
    anchor_local, first_pub = 6_728_911_208_900, 1_791_966_486_606_000_000
    t = timing_terms(6_734_911_208_900, 6_734_894, 1_791_966_492_600, anchor_local, first_pub)
    assert t['information_age_ms'] == 17                              # cutoff 6734911 - receipt 6734894
    assert t['rs_raw_ms'] == (6_734_894 - 6_728_911) - (1_791_966_492_600 - 1_791_966_486_606)
    venue_age = 1_791_966_493_756 - 1_791_966_492_600                  # recorded arrival - view publication
    assert abs(venue_age_identity_error(venue_age, 1000, 150, t['information_age_ms'], t['rs_raw_ms'])) <= 1
    # falsification: a different anchor offset breaks the identity
    assert abs(venue_age_identity_error(venue_age, 500, 150, t['information_age_ms'], t['rs_raw_ms'])) > 1


def test_a_frame_received_after_the_cutoff_would_give_negative_age():
    t = timing_terms(1_000_000_000, 1001, 5, 0, 0)
    assert t['information_age_ms'] < 0                                # the invariant counts this as a causal violation


# ---- classifications -------------------------------------------------------------------------

def test_outcomes():
    assert outcome('REJECTED', Fraction(0), Fraction(1)) == 'REJECTED'
    assert outcome('FILLED', Fraction(1), Fraction(1)) == 'FILLED'
    assert outcome('REMOVED', Fraction(1, 2), Fraction(1)) == 'PARTIAL_CANCELLED'
    assert outcome('REMOVED', Fraction(0), Fraction(1)) == 'UNFILLED_CANCELLED'
    assert outcome('RESTING', Fraction(0), Fraction(1)) == 'UNFILLED_AT_END'


def test_first_after_gap_uses_every_earlier_order():
    index = gap_index([(0, 50_000), (60_000, 60_500), (60_000, 60_700)])     # a long-lived first order
    assert first_after_gap(index, 0) is True                                # nothing before
    assert first_after_gap(index, 40_000) is False                           # long-lived order still active
    assert first_after_gap(index, 51_000) is True                            # it ended > 1000 ms before
    assert first_after_gap(index, 60_000) is True                            # same-ms siblings do not count
    assert first_after_gap(index, 61_400) is False and first_after_gap(index, 61_800) is True


def test_blind_fills_need_a_pending_earlier_fill():
    flags = blind_flags([(0, 500, 'a'), (100, 600, 'b'), (700, 1200, 'c'), (2000, 2500, 'd')])
    assert flags == dict(a=False, b=True, c=False, d=False)


def test_spearman_with_ties_and_degenerate_inputs():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40])['rho'] == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1])['rho'] == pytest.approx(-1.0)
    assert spearman([1, 2, 2, 3], [1, 2, 2, 3])['rho'] == pytest.approx(1.0)
    assert spearman([0, 0, 0, 1], [1, 2, 3, 4]) is None                    # fewer than 3 distinct values
    assert spearman([1, None, 3, 4, 5], [1, 2, None, 4, 5])['n'] == 3


# ---- decision rules: deliberate falsification ---------------------------------------------------

def stats(mean, ci=None, evaluable=True, n=100, blocks=10):
    return dict(mean=mean, ci95=ci, evaluable=evaluable, n=n, blocks=blocks)


def comparison(diff, ci, evaluable=True):
    return dict(difference=diff, ci95=ci, evaluable=evaluable, a=stats(0), b=stats(0))


def market(reject=None, det=None, lifecycle=None, share=0.3):
    return dict(H1=dict(reject_rate=reject or comparison(0, [-1, 1]), deterioration=det or comparison(0, [-1, 1])),
                H3=dict(lifecycle=dict(lifecycle or comparison(0, [-1, 1]), share=share, matched=dict(cells=1, difference=0, weight=1)),
                        reject_vs_accepted_deterioration=comparison(1, [0.5, 2]), first_after_gap_vs_continuous_fills=comparison(0, [-1, 1])))


def test_h1_mixed_signs_are_not_evaluable_and_two_positive_markets_support():
    p = {m: market() for m in evaluate.MARKETS}
    assert evaluate.h1(p)['verdict'] == 'NOT_SUPPORTED'
    p['APR'] = market(reject=comparison(0.1, [0.05, 0.2]))
    p['ETH'] = market(det=comparison(0.1, [0.01, 0.3]))
    assert evaluate.h1(p)['verdict'] == 'SUPPORTED'
    p['PAID'] = market(det=comparison(-0.1, [-0.3, -0.01]))                  # one market contradicts
    assert evaluate.h1(p)['verdict'] == 'NOT_EVALUABLE'


def test_h3_requires_scenario_robustness():
    p = {m: market() for m in evaluate.MARKETS}
    p['ETH'] = market(lifecycle=comparison(1.0, [0.2, 1.8]), share=0.3)
    robust = {m: dict(TIMING_FAST=0.5, TIMING_SLOW=0.4) for m in evaluate.MARKETS}
    assert evaluate.h3_rule(p, robust)['verdict'] == 'SUPPORTED'
    fragile = dict(robust, ETH=dict(TIMING_FAST=0.5, TIMING_SLOW=-0.1))
    assert evaluate.h3_rule(p, fragile)['verdict'] == 'NOT_EVALUABLE'
    p['ETH'] = market(lifecycle=comparison(1.0, [0.2, 1.8]), share=0.05)      # positive but gaps too rare
    assert evaluate.h3_rule(p, robust)['verdict'] == 'NOT_EVALUABLE'


def test_classification_and_next_experiment_tables():
    v = lambda **kw: {h: dict(verdict=kw.get(h, 'NOT_SUPPORTED')) for h in ('H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'H7')}
    assert evaluate.classify(v(H7='NOT_SUPPORTED'), True)[0] == 'COMMON_CAUSE_SUPPORTED'
    assert evaluate.classify(v(H7='SUPPORTED', H3='SUPPORTED', H2='SUPPORTED'), True)[0] == 'MULTIPLE_INTERACTING_CAUSES'
    assert evaluate.classify(v(H7='SUPPORTED', H3='SUPPORTED'), True)[0] == 'INDEPENDENT_CAUSES_SUPPORTED'
    assert evaluate.classify(v(H7='NOT_EVALUABLE'), True)[0] == 'INSUFFICIENT_EVIDENCE'
    assert evaluate.classify(v(H7='NOT_SUPPORTED'), False)[0] == 'INSUFFICIENT_EVIDENCE'
    assert evaluate.next_experiment(v(H1='SUPPORTED', H3='SUPPORTED'), True)[0] == 'QUOTE-QUALITY-01'
    assert evaluate.next_experiment(v(H3='SUPPORTED', H4='SUPPORTED'), True)[0] == 'LIFECYCLE-01'
    assert evaluate.next_experiment(v(H4='SUPPORTED', H6='SUPPORTED'), True)[0] == 'INV-02'
    assert evaluate.next_experiment(v(H6='SUPPORTED'), True)[0] == 'NEW-INDEPENDENT-CAPTURE'
    assert evaluate.next_experiment(v(), True)[0] == 'NO_POLICY_CHANGE'
    assert evaluate.next_experiment(v(H1='SUPPORTED'), False)[0] == 'NO_POLICY_CHANGE'


def test_h7_needs_different_dominant_components():
    comps = lambda b, c, d: dict(pnl_components_quote=dict(B=str(b), C=str(c), D=str(d)))
    none = {h: dict(verdict='NOT_SUPPORTED') for h in ('H1', 'H2', 'H3', 'H5')}
    same = {m: comps(-5, -1, -1) for m in evaluate.MARKETS}
    assert evaluate.h7(same, none)['verdict'] == 'NOT_EVALUABLE'             # same component, no universal mechanism
    mixed = dict(same, APR=comps(-1, -1, -5))
    assert evaluate.h7(mixed, none)['verdict'] == 'SUPPORTED'
    universal = dict(none, H2=dict(verdict='SUPPORTED', evaluable_markets=list(evaluate.MARKETS)))
    assert evaluate.h7(same, universal)['verdict'] == 'NOT_SUPPORTED'
