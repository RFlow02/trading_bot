from dataclasses import replace

import pytest

from replay.replay_files.raw_market_models import ClockSample, RawMarketRecord, RawRecordType, ReceiveTiming
from replay.replay_files.raw_market_timing import profile_raw_market_timing
from replay.replay_tests.test_raw_market_timing import records_for_delays


def probe(midpoint, offset, rtt=100):
    return ClockSample(midpoint - rtt // 2, (midpoint - rtt // 2) * 1_000_000,
                       midpoint + offset, midpoint + rtt // 2, (midpoint + rtt // 2) * 1_000_000)


def capture(probes, walls=(1500,), delays=(578,)):
    base = list(records_for_delays(delays))
    result = [base[0]]
    for sample in probes:
        stamp = sample.response_received_monotonic_ns
        result.append(RawMarketRecord(RawRecordType.CLOCK_SAMPLE, "session", sample,
                                     timing=ReceiveTiming(sample.server_timestamp_ms, sample.response_received_wall_clock_ms, stamp, stamp, stamp)))
    for record, wall, delay in zip(base[1:-1], walls, delays):
        result.append(replace(record, timing=ReceiveTiming(None if delay is None else wall - delay,
                                                          wall, wall * 1_000_000, wall * 1_000_000 + 2000, wall * 1_000_000 + 7000)))
    result.append(replace(base[-1], payload=replace(base[-1].payload, clock_sample_count=len(probes))))
    return result


def test_constant_offset_two_probes_and_correct_sign_leave_raw_unchanged():
    profile = profile_raw_market_timing(iter(capture([probe(1000, -422), probe(2000, -422)])))
    family = profile.families[0]
    assert family.observed_exchange_to_local_delay_ms.p50 == 578
    assert family.estimated_clock_corrected_delay_ms.p50 == 156
    assert family.corrected_coverage_ratio == 1
    assert family.interpolated_offset_ms.p50 == -422
    assert profile.clock_correction.valid_clock_probe_count == 2
    assert profile.clock_correction.valid_probe_uncertainty_ms.p50 == 50


def test_linear_drift_interpolates_by_wall_time_and_preserves_negative_estimates():
    profile = profile_raw_market_timing(capture([probe(1000, -500), probe(2000, -300)],
                                               (1000, 1250, 1500, 1750, 2000), (400, 400, 400, 400, 400)))
    result = profile.families[0].estimated_clock_corrected_delay_ms
    assert (result.minimum, result.p50, result.maximum) == (-100, 0, 100)
    assert result.negative_delay_count == 2
    assert profile.clock_correction.first_server_minus_local_offset_ms == -500
    assert profile.clock_correction.last_server_minus_local_offset_ms == -300


def test_positive_offset_is_added_without_sign_inversion():
    family = profile_raw_market_timing(capture([probe(1000, 100), probe(2000, 100)])).families[0]
    assert family.estimated_clock_corrected_delay_ms.p50 == 678


def test_fewer_than_two_valid_probes_make_corrected_estimates_unavailable():
    for probes in ([], [probe(1000, -422)]):
        family = profile_raw_market_timing(capture(probes)).families[0]
        assert family.estimated_clock_corrected_delay_ms is None
        assert family.corrected_coverage_ratio is None
        assert family.corrected_sample_count == 0 and family.raw_sample_count == 1


def test_explicit_rtt_filter_rejects_outlier_and_reports_policy_and_counts():
    probes = [probe(1000, -422), probe(1500, 0, 800), probe(2000, -422)]
    profile = profile_raw_market_timing(capture(probes), max_clock_probe_rtt_ms=330)
    assert profile.families[0].estimated_clock_corrected_delay_ms.p50 == 156
    quality = profile.clock_correction
    assert quality.max_clock_probe_rtt_ms == 330
    assert quality.valid_clock_probe_count == 2 and quality.rejected_clock_probe_count == 1
    assert quality.rejection_reasons == (("rtt_above_threshold", 1),)
    assert quality.all_probe_rtt_ms.maximum == 800 and quality.valid_probe_rtt_ms.maximum == 100


def test_no_rtt_threshold_retains_outlier_and_raw_distribution_unchanged():
    probes = [probe(1000, -422), probe(1500, 0, 800), probe(2000, -422)]
    profile = profile_raw_market_timing(capture(probes))
    assert profile.clock_correction.valid_clock_probe_count == 3
    assert profile.clock_correction.rejected_clock_probe_count == 0
    assert profile.families[0].estimated_clock_corrected_delay_ms.p50 == 578
    filtered = profile_raw_market_timing(capture(probes), max_clock_probe_rtt_ms=330)
    assert profile.families[0].observed_exchange_to_local_delay_ms == filtered.families[0].observed_exchange_to_local_delay_ms


def test_no_extrapolation_before_after_probes_and_exact_endpoints_are_covered():
    family = profile_raw_market_timing(capture([probe(1000, -422), probe(2000, -422)],
                                               (900, 1000, 2000, 2100), (578,) * 4)).families[0]
    assert family.corrected_sample_count == 2 and family.raw_sample_count == 4
    assert family.corrected_coverage_ratio == 0.5
    assert family.estimated_clock_corrected_delay_ms.p50 == 156


def test_corrected_coverage_excludes_missing_exchange_timestamps_from_denominator():
    family = profile_raw_market_timing(capture([probe(1000, -422), probe(2000, -422)],
                                               (1100, 1200, 2100, 1300), (578, 578, 578, None))).families[0]
    assert family.raw_sample_count == 3 and family.corrected_sample_count == 2
    assert family.corrected_coverage_ratio == pytest.approx(2 / 3)
    assert family.missing_exchange_timestamp_count == 1


def test_nonincreasing_probe_midpoints_rejected_explicitly_in_delivered_order():
    profile = profile_raw_market_timing(capture([probe(1000, -422), probe(1000, -300), probe(2000, -422)]))
    assert profile.clock_correction.rejection_reasons == (("non_increasing_probe_midpoint", 1),)
    assert profile.families[0].estimated_clock_corrected_delay_ms.p50 == 156


def test_invalid_rtt_threshold_rejected_and_old_api_remains_usable_without_probes():
    for invalid in (-1, float("nan"), float("inf"), True):
        with pytest.raises(ValueError, match="max_clock_probe_rtt"):
            profile_raw_market_timing(iter(capture([])), max_clock_probe_rtt_ms=invalid)
    profile = profile_raw_market_timing(records_for_delays([10]))
    assert profile.interpretation == "PUBLIC_FEED_INGESTION_TIMING_NOT_ORDER_EXECUTION_LATENCY"
    assert profile.families[0].observed_exchange_to_local_delay_ms.p50 == 10
    assert profile.symbols[0].families[0].raw_sample_count == 1
