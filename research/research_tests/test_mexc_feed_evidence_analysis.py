"""Offline evidence tests: tiny independent wire fixtures, no runtime captures."""
from dataclasses import asdict, replace
import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from market_data.market_files.mexc_d1_decoder import DESCRIPTOR_SHA256, SCHEMA_COMMIT
from market_data.market_files.mexc_feed_evidence import MexcFrameReceipt, ReceiveClock
from market_data.market_tests.test_mexc_d1_decoder import deal, field, wrapper, varint
from research.mexc_feed_evidence_analysis import analyse_mexc_receipts
from research.run_mexc_feed_validation import (
    _bounded_read, _clock_probe, capture_mexc_feed, load_mexc_receipts,
)


def receipt(raw, sequence=1, *, source='synthetic', wall=None, mono=None):
    # Receipt wall is independent of exchange event time; keep precision as int.
    wall = 2_100_000_007 + sequence * 1000 if wall is None else wall
    mono = sequence * 1000 if mono is None else mono
    return MexcFrameReceipt(source, 'DIAGNOSTIC_WS', 1, sequence, ReceiveClock(wall, mono, mono + 10), raw)


class OriginalEvidenceAnalysisTests(unittest.TestCase):
    def test_original_batch_and_opaque_repetition_wire_types_are_distinguished(self):
        extra = field(6, 42) + field(6, b'opaque') + varint(6 << 3 | 1) + b'\0' * 8 + varint(6 << 3 | 5) + b'\0' * 4
        result = analyse_mexc_receipts([receipt(wrapper(deal(extra=extra) + deal(trade_id='two')))])
        self.assertEqual(result['counters']['deals_per_frame'], {2: 1})
        self.assertEqual(result['counters']['tag6_repetitions_per_deal'], {4: 1, 0: 1})
        self.assertEqual(result['counters']['tag6_wire_types'], {0: 1, 2: 1, 1: 1, 5: 1})
        self.assertEqual(result['totals']['repeated_tag6_deals'], 1)
        self.assertEqual(result['counters']['decoder_rejections'], {})

    def test_missing_duplicate_and_conflicting_ids_are_observed_without_admission(self):
        rows = [receipt(wrapper(deal() + deal())),
                receipt(wrapper(deal(price='2483.35')), 2),
                receipt(wrapper(deal(trade_id=None)), 3)]
        result = analyse_mexc_receipts(rows)
        totals = result['totals']
        self.assertEqual((totals['missing_ids'], totals['identical_id_repeats'], totals['conflicting_id_repeats'], totals['within_frame_id_repeats']), (1, 1, 1, 1))
        self.assertEqual(result['unique_trade_ids'], 1)
        self.assertEqual(sum(result['counters']['decoder_rejections'].values()), 1)

    def test_exact_float_rate_is_counted_at_explicit_boundary(self):
        result = analyse_mexc_receipts([receipt(wrapper(deal(price='2483.3400000000000001')))])
        self.assertEqual(result['totals']['exact_float_attempts'], 2)
        self.assertEqual(sum(result['counters']['exact_float_rejections'].values()), 1)
        self.assertEqual(result['counters']['decoder_rejections'], {})

    def test_publication_and_trade_regressions_do_not_reorder_receipts(self):
        rows = [receipt(wrapper(deal(time=1900), send=2000)),
                receipt(wrapper(deal(time=1800, trade_id='late'), send=1950), 2)]
        result = analyse_mexc_receipts(rows)
        self.assertEqual((result['totals']['trade_event_regressions'], result['totals']['publication_regressions']), (1, 1))
        self.assertEqual([row['sequence'] for row in result['frames']], [1, 2])
        self.assertEqual(result['counters']['receipt_anomalies'], {})
        self.assertEqual(result['counters']['decoder_rejections'], {})

    def test_trade_after_publication_is_rejected_not_shifted_into_valid_time(self):
        result = analyse_mexc_receipts([receipt(wrapper(deal(time=2001), send=2000))])
        self.assertEqual(sum(result['counters']['decoder_rejections'].values()), 1)
        self.assertEqual(result['observed_ranges']['publication_minus_trade_ms'], (-1, -1))

    def test_wall_minus_publication_subtraction_preserves_nanoseconds(self):
        publication = 1_791_580_000_000
        result = analyse_mexc_receipts([receipt(wrapper(deal(time=publication-1), send=publication), wall=publication*1_000_000+7)])
        self.assertEqual(result['observed_ranges']['receive_wall_minus_publication_ns'], (7, 7))

    def test_receipt_clock_regression_is_reported_separately(self):
        result = analyse_mexc_receipts([receipt(wrapper(deal())), receipt(wrapper(deal()), 2, wall=1, mono=1)])
        self.assertIn('WALL_RECEIPT_REGRESSION', result['counters']['receipt_anomalies'])
        self.assertIn('MONOTONIC_RECEIPT_REGRESSION', result['counters']['receipt_anomalies'])

    def test_malformed_original_and_ccxt_batch_have_distinct_outcomes(self):
        result = analyse_mexc_receipts([receipt(b'\x0a\xff')])
        self.assertEqual(result['frames'][0]['wire_audit'], 'MALFORMED_PROTOBUF')
        self.assertEqual(sum(result['counters']['decoder_rejections'].values()), 1)
        with self.assertRaisesRegex(ValueError, 'original MEXC frame receipt'):
            analyse_mexc_receipts([[{'id': 'ccxt-batch', 'price': 2483.34}]])

    def test_ledger_frame_and_byte_capacity_fail_without_eviction(self):
        rows = [receipt(wrapper(deal())), receipt(wrapper(deal(trade_id='two')), 2)]
        for limits in (dict(max_trade_ids=1), dict(max_frames=1), dict(max_bytes=len(rows[0].frame))):
            with self.subTest(limits=limits), self.assertRaises(ValueError): analyse_mexc_receipts(rows, **limits)

    def test_rejected_wire_audit_is_also_resource_bounded(self):
        for raw in (wrapper(deal(extra=field(6, 1)*65)), wrapper(deal(price='1'*129))):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, 'capacity|budget'):
                analyse_mexc_receipts([receipt(raw)])

    def test_mixed_sources_generations_and_noncontiguous_sequences_rejected(self):
        first = receipt(wrapper(deal()))
        for second in (replace(first, sequence=2, source_id='other'), replace(first, sequence=2, transport_generation=2), replace(first, sequence=3)):
            with self.subTest(second=second), self.assertRaisesRegex(ValueError, 'provenance|sequence'):
                analyse_mexc_receipts([first, second])

    def test_future_suffix_cannot_mutate_finalized_analysis_of_prefix(self):
        rows = [receipt(wrapper(deal()))]
        prefix = analyse_mexc_receipts(rows)
        before = json.dumps(prefix, sort_keys=True)
        rows.append(receipt(wrapper(deal(trade_id='future', time=9999), send=10000), 2))
        analyse_mexc_receipts(rows)
        self.assertEqual(json.dumps(prefix, sort_keys=True), before)
        self.assertEqual(analyse_mexc_receipts(rows[:1]), prefix)
        self.assertNotIn('frontier', prefix)  # This proves audit isolation, not Paper causality.

    def test_invalid_audit_limits_reject_even_empty_input(self):
        for limits in (dict(max_frames=True), dict(max_trade_ids=0), dict(wall_monotonic_tolerance_ns=-1), dict(wall_monotonic_tolerance_ns=True)):
            with self.subTest(limits=limits), self.assertRaises(ValueError): analyse_mexc_receipts([], **limits)


class SavedEvidenceTests(unittest.TestCase):
    def write_capture(self, directory):
        directory = Path(directory)
        (directory / 'frames').mkdir()
        item = receipt(wrapper(deal()))
        (directory / 'frames/000001.bin').write_bytes(item.frame)
        intent = dict(source_id=item.source_id, provenance=item.provenance, schema_commit=SCHEMA_COMMIT, descriptor_sha256=DESCRIPTOR_SHA256)
        metadata = [dict(source_id=item.source_id, provenance=item.provenance, transport_generation=1, sequence=1, clock=asdict(item.clock), file='frames/000001.bin', bytes=len(item.frame), sha256=hashlib.sha256(item.frame).hexdigest())]
        self.save(directory, intent, metadata)
        return item, intent, metadata

    def save(self, directory, intent, metadata):
        (directory / 'intent.json').write_text(json.dumps(intent), encoding='utf-8')
        (directory / 'receipts.json').write_text(json.dumps(metadata), encoding='utf-8')

    def test_offline_load_reproduces_identical_raw_analysis(self):
        with tempfile.TemporaryDirectory() as temporary:
            item, _, _ = self.write_capture(temporary)
            self.assertEqual(load_mexc_receipts(temporary), (item,))
            self.assertEqual(analyse_mexc_receipts(load_mexc_receipts(temporary)), analyse_mexc_receipts([item]))

    def test_hash_pin_source_and_path_tampering_are_rejected(self):
        for mutation in ('hash', 'pin', 'source', 'path'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                _, intent, metadata = self.write_capture(directory)
                if mutation == 'hash': metadata[0]['sha256'] = '0'*64
                elif mutation == 'pin': intent['schema_commit'] = '0'*40
                elif mutation == 'source': metadata[0]['source_id'] = 'other'
                else: metadata[0]['file'] = 'intent.json'
                self.save(directory, intent, metadata)
                with self.assertRaises(ValueError): load_mexc_receipts(directory)

    def test_bounded_read_and_saved_frame_size_reject_oversized_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            self.write_capture(directory)
            frame = directory / 'frames/000001.bin'
            frame.write_bytes(b'x' * (1024*1024+1))
            with self.assertRaises(ValueError): load_mexc_receipts(directory)
            with self.assertRaises(ValueError): _bounded_read(frame, 1)

    def test_saved_receipt_count_is_bounded(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            _, intent, rows = self.write_capture(directory)
            self.save(directory, intent, rows * 513)
            with self.assertRaises(ValueError): load_mexc_receipts(directory)


class CaptureBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_mode_duration_and_repo_output_fail_before_network(self):
        repo = Path(__file__).resolve().parents[2]
        for options in (dict(mode='other'), dict(duration_seconds=0), dict(duration_seconds=True), dict(output=repo / 'forbidden_capture')):
            arguments = dict(output=repo / 'forbidden_capture')
            arguments.update(options)
            with self.subTest(options=options), patch('research.run_mexc_feed_validation._diagnostic') as network:
                with self.assertRaises(ValueError): await capture_mexc_feed(**arguments)
                network.assert_not_called()

    async def test_capture_failure_saves_bounded_prefix_with_no_operational_authority(self):
        async def failed(buffer, duration, evidence):
            buffer.capture(wrapper(deal()), transport_generation=1, clock=ReceiveClock(2_100_000_000, 1000, 1010))
            evidence['book_bound'] = False
            raise RuntimeError('diagnostic interrupted')
        with tempfile.TemporaryDirectory() as temporary, patch('research.run_mexc_feed_validation._diagnostic', side_effect=failed):
            output = Path(temporary) / 'capture'
            result = await capture_mexc_feed(output=output)
            self.assertFalse(result['receive_window_completed'])
            self.assertFalse(result['operational_authority'])
            self.assertFalse(result['paper_connected'])
            self.assertEqual(len(load_mexc_receipts(output)), 1)
            with self.assertRaises(ValueError): await capture_mexc_feed(output=output)

    async def test_clock_probe_is_coherent_and_never_creates_clock_authority(self):
        before, after = ReceiveClock(2_000_000_000, 100, 110), ReceiveClock(2_002_000_000, 2_000_100, 2_000_110)
        async def public_time(): return 2001
        with patch('research.run_mexc_feed_validation.sample_receive_clock', side_effect=[before, after]):
            result = await _clock_probe(public_time)
        self.assertEqual(result['observed_rtt_ms'], 2.00001)
        self.assertEqual(result['before'], asdict(before))
        self.assertFalse(result['operational_clock_bound'])

    async def test_clock_failure_is_retained_without_an_invented_offset(self):
        async def failed(): raise RuntimeError('no public clock sample')
        result = await _clock_probe(failed)
        self.assertIn('error', result)
        self.assertNotIn('approximate_midpoint_offset_ms', result)
        self.assertFalse(result['operational_clock_bound'])

    async def test_invalid_public_clock_never_becomes_an_offset_sample(self):
        for value in (0, True, 2000.0):
            async def invalid(): return value
            with self.subTest(value=value):
                result = await _clock_probe(invalid)
                self.assertIn('error', result)
                self.assertNotIn('sample', result)

    async def test_public_probe_records_clock_regression_without_authority(self):
        async def public_time(): return 2001
        before, after = ReceiveClock(2_000_000_000, 100, 110), ReceiveClock(1_999_000_000, 2_000_100, 2_000_110)
        with patch('research.run_mexc_feed_validation.sample_receive_clock', side_effect=[before, after]):
            result = await _clock_probe(public_time)
        self.assertIn('WALL_RECEIPT_REGRESSION', result['clock_anomalies'])
        self.assertFalse(result['operational_clock_bound'])


if __name__ == '__main__': unittest.main()
