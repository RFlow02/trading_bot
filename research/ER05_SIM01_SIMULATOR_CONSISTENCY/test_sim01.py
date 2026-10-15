"""ER05-SIM-01 deterministic tests: print positions, reflection, crossing, sweep arithmetic
and deliberate falsification of the preregistered verdict rules."""
from fractions import Fraction as Fr

import pytest

from research.ER05_SIM01_SIMULATOR_CONSISTENCY.audit import (crosses, hit_side, print_position, quantile, reflection,
    sweep_shift, verdicts)


def test_print_positions_for_both_sides():
    bid, ask = Fr(100), Fr(102)
    assert hit_side('SELL') == 'BID' and hit_side('BUY') == 'ASK'
    assert print_position('BID', Fr(100), bid, ask) == 'AT_TOUCH'
    assert print_position('BID', Fr(99), bid, ask) == 'BEYOND_TOUCH'          # sell sweep below the bid
    assert print_position('BID', Fr(101), bid, ask) == 'INSIDE_SPREAD'        # a bid the book did not show
    assert print_position('BID', Fr(102), bid, ask) == 'OPPOSITE_SIDE'        # sell at the published ask: stale book
    assert print_position('ASK', Fr(102), bid, ask) == 'AT_TOUCH'
    assert print_position('ASK', Fr(103), bid, ask) == 'BEYOND_TOUCH'
    assert print_position('ASK', Fr(101), bid, ask) == 'INSIDE_SPREAD'
    assert print_position('ASK', Fr(99), bid, ask) == 'OPPOSITE_SIDE'


def test_reflection_and_crossing():
    assert reflection(Fr(5), Fr(3)) == 'REFLECTED' and reflection(Fr(5), Fr(0)) == 'REFLECTED'
    assert reflection(Fr(5), Fr(5)) == 'NOT_DECREASED' and reflection(Fr(5), Fr(7)) == 'NOT_DECREASED'
    assert crosses('BID', Fr(102), Fr(100), Fr(102)) and not crosses('BID', Fr(101), Fr(100), Fr(102))
    assert crosses('ASK', Fr(100), Fr(100), Fr(102)) and not crosses('ASK', Fr(101), Fr(100), Fr(102))


def test_sweep_shift_removes_our_quantity_from_the_deepest_prints():
    sweep = [(Fr(100), Fr(2)), (Fr(99), Fr(1)), (Fr(98), Fr(1))]          # a sell sweep, best price first
    hist, cf, shift = sweep_shift(sweep, Fr(1), Fr(101))
    assert (hist, cf) == (Fr(98), Fr(99)) and shift == pytest.approx(float(Fr(1) / 101 * 10000))
    assert sweep_shift(sweep, Fr(1, 2), Fr(101))[1] == Fr(98)               # partial: the last print survives
    assert sweep_shift(sweep, Fr(2), Fr(101))[1] == Fr(100)
    assert sweep_shift(sweep, Fr(10), Fr(101))[1] == Fr(101)               # whole sweep would trade with us
    assert sweep_shift([(Fr(100), Fr(1))], Fr(1, 2), Fr(101))[2] == 0       # single print, partly absorbed: no shift


def test_quantile_ignores_missing_values():
    assert quantile([3, None, 1, 2], .5) == 2 and quantile([], .5) is None and quantile([5, 1], 1.0) == 5


def market(lag=50, inside=0.01, reflected=100, no_update=0.0, fills=100, shortened=0.1, order_touch=0.5, disagree=0.0, pnl='-1', pick=0.0):
    return dict(A=dict(reflected=reflected, reflection_lag_ms=dict(median=lag), inside_or_opposite_vs_paper_top=inside,
                       no_update_share_of_existing_level=no_update),
                B=dict(fills=fills, sweep_shortened_notional_share=shortened, order_over_touch_median=order_touch),
                D=dict(disagree_share=disagree, total_pnl_quote=pnl, pickoff_share_of_abs_pnl=pick))


CAPTURE = dict(status='COMPLETE', recovery_attempts=0, dropped=0, rejected=0)


def test_verdict_thresholds_and_overall_rows():
    base = {m: market() for m in ('APR', 'PAID', 'SMART', 'ETH')}
    v = verdicts(base, CAPTURE)
    assert (v['A']['verdict'], v['B']['verdict'], v['C']['content'], v['D']['verdict'], v['overall']) == \
           ('MINOR', 'MINOR', 'NOT_EVALUABLE', 'MINOR', 'FIT_WITH_DOCUMENTED_BIASES')
    assert verdicts(dict(base, ETH=market(lag=149)), CAPTURE)['A']['verdict'] == 'MINOR'
    assert verdicts(dict(base, ETH=market(lag=150)), CAPTURE)['overall'] == 'REQUIRES_MODEL_CORRECTION'
    assert verdicts(dict(base, ETH=market(inside=0.049)), CAPTURE)['A']['verdict'] == 'MINOR'
    assert verdicts(dict(base, ETH=market(inside=0.05)), CAPTURE)['A']['verdict'] == 'MATERIAL'
    assert verdicts(dict(base, ETH=market(no_update=0.10)), CAPTURE)['C']['content'] == 'MATERIAL'


def test_impact_alone_never_triggers_a_correction_and_needs_30_fills():
    base = {m: market() for m in ('APR', 'PAID', 'SMART', 'ETH')}
    v = verdicts(dict(base, APR=market(shortened=0.9)), CAPTURE)
    assert v['B']['verdict'] == 'MATERIAL' and v['overall'] == 'FIT_WITH_DOCUMENTED_BIASES'
    assert verdicts(dict(base, APR=market(shortened=0.9, fills=29)), CAPTURE)['B']['verdict'] == 'MINOR'


def test_pickoff_rule_only_counts_losing_markets_and_transport_failure_dominates():
    base = {m: market() for m in ('APR', 'PAID', 'SMART', 'ETH')}
    assert verdicts(dict(base, APR=market(pick=0.3, pnl='-5')), CAPTURE)['D']['verdict'] == 'MATERIAL'
    assert verdicts(dict(base, APR=market(pick=0.3, pnl='5')), CAPTURE)['D']['verdict'] == 'MINOR'
    assert verdicts(dict(base, APR=market(disagree=0.1)), CAPTURE)['D']['verdict'] == 'MATERIAL'
    broken = dict(CAPTURE, recovery_attempts=1)
    assert verdicts(dict(base, ETH=market(lag=500)), broken)['overall'] == 'NOT_EVALUABLE'
