"""Synthetic physical truth, adversarial clocks, and prefix/translation metamorphisms."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from market_data.market_files.mexc_feed_evidence import ReceiveClock
from .temporal import (Observation, AvailablePrefix, ClockScenario, LatencyScenario,
    visibility, order_window, feedback_window, proposed_projection, observation)
from .source import iter_frames
from .fixtures import fixture_decoder
from .test_native import raw, rows


def clock(offset=0, drift=0, *, width=0, expiry=10000000, declared=0):
    return ClockScenario(0, offset, offset+width, drift, expiry, declared, 'synthetic-clock')


def latency(outbound=0, *, upper=None, feedback=0, processing=0):
    return LatencyScenario(outbound, outbound if upper is None else upper, feedback, processing, 0, 'synthetic-latency')


def item(*, execution=80, publication=90, received=100, available=110, censored=False, lineage='a'):
    return Observation('fixture', execution, publication,
                       ReceiveClock(10**18+received, received, received), available,
                       'synthetic-processing' if available is not None else None, lineage, censored)


def test_original_projection_lower_bound_is_not_order_upper_bound():
    # E(L)=L, unknown downlink=100: projected D is 1400, physical D is 1500.
    p = proposed_projection(1500, [(1000, 900)])
    assert p == 1400
    assert p + 10 < 1500  # Original order scheduling time travels.
    assert order_window(1500).verdict.status == 'NOT_EVALUABLE'


def test_original_projection_drift_invalidates_even_nonanticipating_claim():
    # E(L)=L/2; zero network delay. Constant offset extrapolation is unjustified.
    p = proposed_projection(200, [(100, 50)])
    assert p == 150
    assert p > 100  # true E(200)=100, so P<=E(D) is false.


def test_rolling_window_can_drop_largest_visible_publication():
    # Constant E(L)=L+900, delays nonnegative; earlier observation remains known.
    p = proposed_projection(200, [(200, 900)])
    assert p == 900 < 1000  # publication from receive=100 is outside the window.


@pytest.mark.parametrize('offset', (-100000, -101, 0, 73, 100000))
@pytest.mark.parametrize('delay', (0, 1, 300, 10000))
def test_both_offset_signs_and_variable_latency_no_early_order(offset, delay):
    scenario = clock(offset, width=51)
    decision = 1000
    window = order_window(decision, clock=scenario, latency=latency(delay, upper=delay+13))
    assert window.verdict.status == 'PASS'
    assert window.arrival_lower_exchange_ns == decision + offset + delay
    for actual_offset in (offset, offset+25, offset+51):
        for actual_delay in (delay, delay+13):
            actual_arrival = decision+actual_offset+actual_delay
            assert actual_arrival >= decision+actual_offset
            assert window.arrival_lower_exchange_ns <= actual_arrival <= window.arrival_upper_exchange_ns
            assert window.conservative_arrival_exchange_ns >= actual_arrival


@pytest.mark.parametrize('drift', (1, 16, 50000, 999999))
def test_progressive_drift_and_silent_period_bounds(drift):
    scenario = clock(1000, drift=drift, width=10, expiry=10**12)
    for decision in (0, 1, 10**6, 10**9, 10**12):
        bounds = scenario.at(decision, decision_local_ns=decision)
        for rate in (1000000-drift, 1000000, 1000000+drift):
            truth = 1000 + decision * rate // 1000000
            assert scenario.validate_truth(decision, truth, decision_local_ns=decision).status == 'PASS'
            assert order_window(decision, clock=scenario, latency=latency(0)).conservative_arrival_exchange_ns >= truth
        assert bounds[0] <= bounds[1]


def test_bound_violation_is_explicit_failure():
    scenario = clock(drift=16)
    assert scenario.validate_truth(1000, 1002, decision_local_ns=1000).status == 'FAIL'
    assert visibility(item(publication=101), 120, clock=clock()).status == 'FAIL'
    assert visibility(item(publication=105), 120, clock=clock(width=10)).status == 'NOT_EVALUABLE'


@pytest.mark.parametrize('missing', ('availability', 'publication', 'both'))
def test_missing_timestamp_or_censorship_never_complete(missing):
    obs = item(available=None if missing in ('availability','both') else 110,
               publication=None if missing in ('publication','both') else 90)
    assert visibility(obs, 200).status == 'NOT_EVALUABLE'
    assert visibility(item(censored=True), 200).status == 'NOT_EVALUABLE'


def test_trade_execution_before_publication_is_not_available_early():
    obs = item(execution=1, publication=99, available=130)
    assert visibility(obs, 100).status == 'NOT_EVALUABLE'
    assert visibility(obs, 130).status == 'PASS'
    with pytest.raises(ValueError, match='execution follows publication'):
        item(execution=91)
    with pytest.raises(ValueError, match='availability precedes'):
        item(available=99)


def test_future_clock_parameters_and_expiry_unqualify():
    scenario = ClockScenario(1000, 1000, 1000, 0, 2000, 1000, 'future-declaration')
    assert order_window(999, clock=scenario, latency=latency()).verdict.status == 'NOT_EVALUABLE'
    assert order_window(2001, clock=scenario, latency=latency()).verdict.status == 'NOT_EVALUABLE'
    assert order_window(1000, clock=scenario, latency=replace(latency(), declared_local_ns=1001)).verdict.status == 'NOT_EVALUABLE'
    for supplied_clock, supplied_latency in ((None, latency()), (clock(), None), (None, None)):
        assert order_window(1000, clock=supplied_clock, latency=supplied_latency).conservative_arrival_exchange_ns is None


def test_fills_and_feedback_never_before_conservative_arrival():
    scenario, lag = clock(100, drift=100, width=20), latency(10, upper=30, feedback=100, processing=5)
    order = order_window(1000, clock=scenario, latency=lag)
    fill = order.conservative_arrival_exchange_ns
    assert order.require_execution(fill-1).status == 'FAIL'
    assert feedback_window(fill-1, order, clock=scenario, latency=lag).verdict.status == 'FAIL'
    response = feedback_window(fill, order, clock=scenario, latency=lag)
    assert response.verdict.status == 'PASS'
    assert scenario.at(response.receive_not_before_local_ns, decision_local_ns=1000)[0] >= fill+100
    assert response.visible(response.available_local_ns-1).status == 'NOT_EVALUABLE'
    assert response.visible(response.available_local_ns).status == 'PASS'
    assert feedback_window(fill, order, clock=scenario, latency=replace(lag, ref='other-scenario')).verdict.status == 'FAIL'


def test_feedback_horizon_missing_guarantee_blocks():
    scenario, lag = clock(expiry=1100), latency(feedback=200)
    order = order_window(1000, clock=scenario, latency=lag)
    assert feedback_window(1000, order, clock=scenario, latency=lag).verdict.status == 'NOT_EVALUABLE'
    assert feedback_window(1000, order_window(1000), clock=scenario, latency=lag).verdict.status == 'NOT_EVALUABLE'


def test_equal_timestamp_is_causally_admissible_without_fifo_claim():
    order = order_window(1000, clock=clock(), latency=latency())
    assert order.require_execution(1000).status == 'PASS'
    response = feedback_window(1000, order, clock=clock(), latency=latency())
    assert response.available_local_ns == 1000


@pytest.mark.parametrize('local_shift,exchange_shift', ((12345,0), (0,98765), (6789,-500), (200,200)))
def test_coherent_time_translation(local_shift, exchange_shift):
    base, lag = clock(1000, drift=16, width=27), latency(13, upper=71, feedback=400, processing=50)
    shifted = replace(base, anchor_local_ns=local_shift, expires_local_ns=base.expires_local_ns+local_shift,
        declared_local_ns=local_shift, anchor_exchange_lower_ns=1000+exchange_shift,
        anchor_exchange_upper_ns=1027+exchange_shift)
    shifted_lag = replace(lag, declared_local_ns=local_shift)
    before = order_window(5000, clock=base, latency=lag)
    after = order_window(5000+local_shift, clock=shifted, latency=shifted_lag)
    assert after.arrival_lower_exchange_ns == before.arrival_lower_exchange_ns+exchange_shift
    assert after.arrival_upper_exchange_ns == before.arrival_upper_exchange_ns+exchange_shift
    f1 = feedback_window(before.conservative_arrival_exchange_ns+100, before, clock=base, latency=lag)
    f2 = feedback_window(after.conservative_arrival_exchange_ns+100, after, clock=shifted, latency=shifted_lag)
    assert f2.receive_not_before_local_ns == f1.receive_not_before_local_ns+local_shift
    assert f2.available_local_ns == f1.available_local_ns+local_shift


def prefix_fixture(path, future_send=4000, future_symbol='ETHUSDT'):
    rows(path, [raw(send=2000), raw(send=2001), raw(send=future_send, symbol=future_symbol)],
         times=[1000000, 2000000, 1000000000])
    return AvailablePrefix(iter_frames(path, fixture_decoder()), processing_ns=100, processing_ref='fixed-synthetic-processing')


def test_prefix_independence_future_mutation_not_visible(tmp_path):
    a = prefix_fixture(tmp_path / 'a', future_send=4000)
    b = prefix_fixture(tmp_path / 'b', future_send=999999, future_symbol='APRUSDT')
    visible_a = [(f.receipt.sequence, f.envelope) for f in a.advance(3000000)]
    visible_b = [(f.receipt.sequence, f.envelope) for f in b.advance(3000000)]
    assert visible_a == visible_b
    assert (a.visible_digest,a.venue_now_lower_ns,a.lineage) == (b.visible_digest,b.venue_now_lower_ns,b.lineage)
    assert a.scheduling_qualification().status == 'NOT_EVALUABLE'
    assert list(a.advance(100000000)) == []  # silence does not fabricate information


def test_prefix_independence_includes_invalid_future_payload(tmp_path):
    a = prefix_fixture(tmp_path / 'a')
    records = rows(tmp_path / 'b', [raw(send=2000), raw(send=2001), b'\x80'],
                   times=[1000000, 2000000, 1000000000])
    b = AvailablePrefix(iter_frames(tmp_path / 'b', fixture_decoder()), processing_ns=100,
                        processing_ref='fixed-synthetic-processing')
    assert [f.envelope for f in a.advance(3000000)] == [f.envelope for f in b.advance(3000000)]
    assert a.visible_digest == b.visible_digest
    with pytest.raises(ValueError):
        list(b.advance(2000000000))


def test_delayed_reordered_publication_and_exact_availability(tmp_path):
    path = tmp_path / 'frame'
    rows(path, [raw(send=3000), raw(send=2000)], times=[1000000, 2000000])
    agent = AvailablePrefix(iter_frames(path, fixture_decoder()), processing_ns=100, processing_ref='declared')
    assert list(agent.advance(1000000)) == []
    assert len(list(agent.advance(1000101))) == 1
    assert len(list(agent.advance(2000101))) == 1
    assert agent.venue_now_lower_ns == 3000*1000000
    with pytest.raises(ValueError, match='decision local regression'):
        list(agent.advance(1))


def test_agent_prefix_does_not_resume_after_source_parser_failure(tmp_path):
    path = tmp_path / 'frames'
    rows(path, [raw()])
    with path.open('ab') as stream: stream.write(b'{broken-json}\n')
    agent = AvailablePrefix(iter_frames(path, fixture_decoder()), processing_ns=0, processing_ref='declared')
    with pytest.raises(ValueError): list(agent.advance(2000000))
    assert agent.failure
    with pytest.raises(ValueError, match='input prefix rejected'): list(agent.advance(3000000))


def test_frame_time_semantics_depth_execution_unknown(tmp_path):
    path = tmp_path / 'frame'
    rows(path, [raw('depth'), raw()])
    frames = list(iter_frames(path, fixture_decoder()))
    depth_observation = observation(frames[0])
    assert depth_observation.execution_exchange_ns is None
    assert depth_observation.available_local_ns is None
    trade_observation = observation(frames[1], trade_index=0, processing_ns=50, processing_ref='scenario')
    assert trade_observation.execution_exchange_ns == 1900*1000000
    assert trade_observation.publication_exchange_ns == 2000*1000000
    assert trade_observation.available_local_ns == frames[1].receipt.clock.monotonic_after_ns+50


def test_process_hash_seed_determinism(tmp_path):
    package = 'research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION'
    code = f'''import json
from {package}.temporal import *
from dataclasses import asdict
c=ClockScenario(0,100,151,16,100000,0,'synthetic')
l=LatencyScenario(10,300,200,5,0,'synthetic')
o=order_window(5000,clock=c,latency=l)
print(json.dumps([asdict(o),asdict(feedback_window(o.conservative_arrival_exchange_ns,o,clock=c,latency=l))],sort_keys=True))
'''
    result = []
    for seed in ('0','12345'):
        completed = subprocess.run([sys.executable, '-X','utf8','-B','-s','-c',code],
            cwd=Path(__file__).resolve().parents[2], env=dict(os.environ, PYTHONHASHSEED=seed, PYTHONDONTWRITEBYTECODE='1'),
            capture_output=True, check=True, timeout=30)
        result.append(completed.stdout)
    assert result[0] == result[1]
