"""Synthetic original wire inputs; these tests never open a network connection."""
from dataclasses import FrozenInstanceError
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from market_data.market_files.book_integrity import BookIntegrityError, BookSupervisor, BookValidity
from market_data.market_files.mexc_d1_decoder import DecodeLimits, MexcD1Decoder, MexcDecodeError
from market_data.market_files.mexc_feed_evidence import (
    FeedEvidenceError, MexcFrameBuffer, MexcFrameReceipt, ReceiveClock,
    clock_anomalies, sample_receive_clock,
)
from market_data.market_files.mexc_frame_tap import FrameTapMexc
from market_data.market_files.validated_mexc import ValidatedMexc
from market_data.market_tests.test_mexc_d1_decoder import deal, field, wrapper


def clock(n=0):
    return ReceiveClock(2_100_000_000 + n * 100, 1000 + n * 100, 1010 + n * 100)


class ProtobufBudgetTests(unittest.TestCase):
    def decode(self, raw, limits=None):
        decoder = MexcD1Decoder() if limits is None else MexcD1Decoder(limits=limits)
        return decoder.decode(raw, receive_wall_ms=2100, receive_monotonic_ns=1000)

    def test_structurally_valid_65_deal_batch_exposes_old_global_cap(self):
        raw = wrapper(b''.join(deal(trade_id=f'id-{i}', extra=field(6, i)) for i in range(65)))
        with self.assertRaisesRegex(MexcDecodeError, 'opaque wire field limit'):
            self.decode(raw, DecodeLimits(max_unknown_fields=64))
        envelope = self.decode(raw)
        self.assertEqual(len(envelope.trades), 65)
        self.assertEqual(len(envelope.opaque_fields), 65)
        self.assertEqual([item.data for item in envelope.opaque_fields], list(range(65)))

    def test_default_item_cap_with_one_opaque_field_each_is_accepted(self):
        raw = wrapper(b''.join(deal(trade_id=f'id-{i}', extra=field(6, i)) for i in range(4096)))
        self.assertLess(len(raw), DecodeLimits().max_frame_bytes)
        envelope = self.decode(raw)
        self.assertEqual(len(envelope.trades), 4096)
        self.assertEqual(len(envelope.opaque_fields), 4096)
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(b''.join(deal(trade_id=f'id-{i}') for i in range(4097))))

    def test_per_message_opaque_bound_accepts_64_rejects_65(self):
        self.assertEqual(len(self.decode(wrapper(deal(extra=field(6, 7) * 64))).opaque_fields), 64)
        with self.assertRaisesRegex(MexcDecodeError, 'per-message'):
            self.decode(wrapper(deal(extra=field(6, 7) * 65)))

    def test_total_opaque_cap_still_rejects_amplified_batch(self):
        # 66 * 64 = 4224 exceeds 4160, although each message meets its own cap.
        raw = wrapper(b''.join(deal(trade_id=f'id-{i}', extra=field(6, 7) * 64) for i in range(66)))
        with self.assertRaisesRegex(MexcDecodeError, 'opaque wire field limit'):
            self.decode(raw)

    def test_explicit_small_global_cap_retains_global_semantics(self):
        with self.assertRaises(MexcDecodeError):
            self.decode(wrapper(deal(extra=field(6, 7)), extra=field(999, 1)), DecodeLimits(max_unknown_fields=1))

    def test_new_bound_does_not_accept_wrong_known_wire_type_or_groups(self):
        for extra in (field(1, 42), bytes([6 << 3 | 3, 6 << 3 | 4])):
            with self.subTest(extra=extra), self.assertRaises(MexcDecodeError):
                self.decode(wrapper(deal(extra=extra)))

    def test_per_message_limit_requires_native_positive_integer(self):
        for value in (0, -1, True, 1.0):
            with self.subTest(value=value), self.assertRaises(MexcDecodeError):
                DecodeLimits(max_unknown_fields_per_message=value)

    def test_future_decode_cannot_mutate_prior_immutable_envelope(self):
        prior = self.decode(wrapper(deal()))
        original = repr(prior)
        self.decode(wrapper(deal(time=1999, trade_id='future'), send=3000))
        self.assertEqual(repr(prior), original)


class ReceiveContractTests(unittest.TestCase):
    def test_sampling_brackets_wall_call_in_order(self):
        calls, ticks = [], iter((10, 12))
        def mono(): calls.append('mono'); return next(ticks)
        def wall(): calls.append('wall'); return 9_000_001
        self.assertEqual(sample_receive_clock(wall_clock=wall, monotonic_clock=mono), ReceiveClock(9_000_001, 10, 12))
        self.assertEqual(calls, ['mono', 'wall', 'mono'])

    def test_native_integer_clock_and_order_validation(self):
        for values in ((True, 1, 2), (-1, 1, 2), (1, 2, 1), (1, 1.0, 2)):
            with self.subTest(values=values), self.assertRaises(FeedEvidenceError): ReceiveClock(*values)

    def test_clock_relation_uses_interval_and_declared_tolerance(self):
        previous = ReceiveClock(1000, 100, 110)
        self.assertEqual(clock_anomalies(previous, ReceiveClock(1105, 200, 210), tolerance_ns=0), ())
        self.assertEqual(clock_anomalies(previous, ReceiveClock(1111, 200, 210), tolerance_ns=0), ('WALL_MONOTONIC_DISAGREEMENT',))
        self.assertEqual(clock_anomalies(previous, ReceiveClock(1111, 200, 210), tolerance_ns=1), ())

    def test_wall_and_monotonic_regressions_are_distinct(self):
        issues = clock_anomalies(ReceiveClock(1000, 100, 110), ReceiveClock(900, 105, 115), tolerance_ns=1000)
        self.assertEqual(issues, ('MONOTONIC_RECEIPT_REGRESSION', 'WALL_RECEIPT_REGRESSION'))

    def test_receipt_identity_bytes_and_clock_are_immutable(self):
        receipt = MexcFrameReceipt('source', 'DIAGNOSTIC_WS', 1, 1, clock(), b'x')
        with self.assertRaises(FrozenInstanceError): receipt.sequence = 2
        for raw in ('x', bytearray(b'x'), b''):
            with self.subTest(raw=raw), self.assertRaises(FeedEvidenceError):
                MexcFrameReceipt('source', 'DIAGNOSTIC_WS', 1, 1, clock(), raw)
        for source, provenance, generation, sequence in (('', 'DIAGNOSTIC_WS', 1, 1), ('s', 'CCXT_BATCH', 1, 1), ('s', 'DIAGNOSTIC_WS', True, 1), ('s', 'DIAGNOSTIC_WS', 1, 0)):
            with self.subTest(source=source, provenance=provenance), self.assertRaises(FeedEvidenceError):
                MexcFrameReceipt(source, provenance, generation, sequence, clock(), b'x')

    def test_fifo_drain_preserves_total_sequence_and_prior_prefix(self):
        buffer = MexcFrameBuffer('s', provenance='DIAGNOSTIC_WS', max_frames=1)
        prior = buffer.capture(b'a', transport_generation=1, clock=clock())
        self.assertIs(buffer.pop(), prior)
        future = buffer.capture(b'b', transport_generation=1, clock=clock(1))
        self.assertEqual((future.sequence, buffer.total_bytes, buffer.buffered_bytes), (2, 2, 1))
        self.assertEqual((prior.sequence, prior.frame, prior.clock), (1, b'a', clock()))

    def test_buffer_overflow_is_terminal_and_never_evicts_prefix(self):
        for limits, raw in ((dict(max_frames=1), b'b'), (dict(max_bytes=1), b'b'), (dict(max_frame_bytes=1), b'bb')):
            with self.subTest(limits=limits):
                buffer = MexcFrameBuffer('s', provenance='DIAGNOSTIC_WS', **limits)
                prior = buffer.capture(b'a', transport_generation=1, clock=clock())
                with self.assertRaises(FeedEvidenceError): buffer.capture(raw, transport_generation=1, clock=clock(1))
                self.assertEqual((buffer.total_frames, buffer.buffered_bytes), (1, 1))
                self.assertIs(buffer.pop(), prior)
                with self.assertRaises(FeedEvidenceError): buffer.capture(b'c', transport_generation=1, clock=clock(2))
                self.assertEqual(len(buffer), 0)

    def test_generation_and_clock_fault_preserve_prefix_and_fail_closed(self):
        for generation, current in ((2, clock(1)), (1, ReceiveClock(1, 900, 910)), (1, ReceiveClock(3_000_000_000, 1100, 1110))):
            with self.subTest(generation=generation, current=current):
                buffer = MexcFrameBuffer('s', provenance='DIAGNOSTIC_WS')
                buffer.capture(b'a', transport_generation=1, clock=clock())
                with self.assertRaises(FeedEvidenceError): buffer.capture(b'b', transport_generation=generation, clock=current)
                self.assertEqual(buffer.total_frames, 1)
                self.assertIsNotNone(buffer.failure)


class SharedTapTests(unittest.TestCase):
    def setUp(self):
        self.supervisor = BookSupervisor()
        self.supervisor.register('ETH/USDT')
        self.client = SimpleNamespace(connection=object(), gunzip=False, inflate=False, decompressBinary=False)
        self.supervisor.attach_transport(self.client)
        self.buffer = MexcFrameBuffer('source', provenance='CCXT_SHARED_CLIENT')
        ticks = iter(clock(i) for i in range(10))
        self.exchange = FrameTapMexc(supervisor=self.supervisor, frame_buffer=self.buffer, clock_sampler=lambda: next(ticks))

    def test_original_bytes_are_captured_before_parent_and_same_client_is_passed(self):
        raw = wrapper(deal())
        def parent(client, message):
            self.assertIs(client, self.client)
            self.assertIs(message, raw)
            self.assertIs(self.buffer._frames[0].frame, raw)
            return 'parent-result'
        with patch.object(ValidatedMexc, 'handle_message', side_effect=parent):
            self.assertEqual(self.exchange.handle_message(self.client, raw), 'parent-result')
        self.assertEqual(self.buffer.pop().transport_generation, self.supervisor.transport_generation)

    def test_text_ack_is_forwarded_without_becoming_binary_evidence(self):
        with patch.object(ValidatedMexc, 'handle_message', return_value=3) as parent:
            self.assertEqual(self.exchange.handle_message(self.client, {'code': 0}), 3)
            parent.assert_called_once()
        self.assertEqual(self.buffer.total_frames, 0)

    def test_retired_client_fails_before_parent_and_invalidates_shared_book(self):
        with patch.object(ValidatedMexc, 'handle_message') as parent:
            with self.assertRaisesRegex(FeedEvidenceError, 'RETIRED'): self.exchange.handle_message(object(), b'x')
            parent.assert_not_called()
        self.assertEqual(self.supervisor.books['ETH/USDT'].state, BookValidity.FAIL_STOP)

    def test_binary_transform_is_rejected_before_capture_or_parent(self):
        for flag in ('gunzip', 'inflate', 'decompressBinary'):
            with self.subTest(flag=flag):
                self.setUp()
                setattr(self.client, flag, True)
                with patch.object(ValidatedMexc, 'handle_message') as parent:
                    with self.assertRaisesRegex(FeedEvidenceError, 'TRANSFORM'): self.exchange.handle_message(self.client, b'x')
                    parent.assert_not_called()
                self.assertEqual(self.buffer.total_frames, 0)

    def test_same_client_with_replaced_physical_connection_cannot_mix_capture(self):
        with patch.object(ValidatedMexc, 'handle_message') as parent:
            self.exchange.handle_message(self.client, b'a')
            self.client.connection = object()
            with self.assertRaisesRegex(FeedEvidenceError, 'PHYSICAL_CONNECTION'): self.exchange.handle_message(self.client, b'b')
            self.assertEqual(parent.call_count, 1)
        self.assertEqual(self.buffer.total_frames, 1)

    def test_overflow_and_clock_sampling_failure_never_reach_book_decode(self):
        for kind in ('overflow', 'clock'):
            with self.subTest(kind=kind):
                self.setUp()
                if kind == 'overflow': self.buffer.max_frame_bytes = 1
                else:
                    def bad_clock(): raise FeedEvidenceError('CLOCK_FAILURE')
                    self.exchange.clock_sampler = bad_clock
                with patch.object(ValidatedMexc, 'handle_message') as parent:
                    with self.assertRaises(FeedEvidenceError): self.exchange.handle_message(self.client, b'xx')
                    parent.assert_not_called()
                self.assertFalse(self.supervisor.transport_healthy)
                # Cached ticker/trade reads must hit the inherited channel gate,
                # as well as the terminal evidence-buffer failure.
                with self.assertRaises(BookIntegrityError):
                    self.exchange._check_channel('ETH/USDT')

    def test_intentional_close_ignores_late_messages_and_transport_error_fails_prefix(self):
        with patch.object(ValidatedMexc, 'on_error') as parent:
            self.exchange.on_error(self.client, RuntimeError('transport'))
            parent.assert_called_once()
        self.assertEqual(self.buffer.failure, 'OBSERVED_TRANSPORT_ERROR')
        self.exchange._intentional_close = True
        with patch.object(ValidatedMexc, 'handle_message') as parent:
            self.exchange.handle_message(self.client, b'x')
            parent.assert_not_called()


if __name__ == '__main__': unittest.main()
