"""D1.4B-3 Gate A: original public frames -> TimedMarketEvent -> native timed Paper session.

Actual pinned MEXC driver fed with synthetic wire, native Clock-owned Recovery,
QuoteEngine/Risk/OMS/PaperExchange/Accounting and real SQLite. No network.
"""
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest

from integration.integration_files.causal_clock import TimedMarketEvent
from integration.integration_files.market_event_adapter import MarketEventAdapter, MarketEventAdapterError
from integration.integration_tests.test_causal_clock import observation
from market_data.market_tests.test_mexc_d1_decoder import deal, depth, wrapper
from paper_execution.paper_files.paper_models import AggressiveTradeEvent, BookLevelUpdate, TopOfBookUpdate
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.fresh_session import TimedCycleResult
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, initialize, runtime
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import cycle_samples, profile, timed_market
from risk.risk_files.risk_models import ControlInputs

SYMBOL = 'ETH/USDT'


class Samples:
    def __init__(self):
        self.items = [observation(90)]

    def cycle(self, at):
        self.items = list(cycle_samples(at))

    def __call__(self):
        return self.items.pop(0)


class MarketEventAdapterTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='stark-d14b3-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)
        self.source = self.feed.driver
        self.output = io.BytesIO()
        self.consumed = self.source.metrics['consumed']
        self.written = 0

    def boot(self, *, capacity=64, start=1000):
        owner = RecoveryCoordinator()
        self.owner, self.samples = owner, Samples()
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        self.snapshot = initialize(self.owner, self.root / 'domain', timed_profile=profile(clock_sampler=self.samples),
                                   market_data_source=self.source, health_policy=POLICY)
        self.session = private_session(self.owner)
        self.adapter = MarketEventAdapter(self.source, execution_constraints=self.session.fixed['execution_constraints'],
            start_frontier_ms=start, session_start=observation(89), max_pending_events=capacity)
        return self.adapter

    def at(self, ms):
        self.source.clock_sampler = lambda: observation(ms)

    def publish_depth(self, send, *, bids=(), asks=()):
        nonce = self.source.orderbooks[SYMBOL]['nonce']
        self.source.handle_message(self.feed.client, wrapper(depth(head=str(nonce + 1), tail=str(nonce + 1),
            bids=bids, asks=asks), 'depth', send=send))

    def publish_trades(self, send, *trades):
        self.source.handle_message(self.feed.client, wrapper(b''.join(deal(**value) for value in trades), send=send))

    def drain(self):
        _, self.consumed, self.written = self.adapter.drain(self.output, count=self.consumed, written_bytes=self.written,
            max_frames=1000, max_bytes=1 << 22, metrics=defaultdict(list))

    def cycle(self, at, *, offer=True):
        top = self.source.health_book().top
        market = replace(timed_market(at), best_bid=top[0], best_ask=top[1], bid_quantity=top[2], ask_quantity=top[3])
        self.samples.cycle(at)
        events = self.adapter.offer() if offer else ()
        try:
            result = self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False), market_events=events)
        except BaseException as error:
            if offer:
                self.adapter.abandon(error)
            raise
        if offer:
            self.adapter.settle(result)
        return result, events

    def feedback_metadata(self):
        rows = [json.loads(r.payload_json) for r in records(self.snapshot.journal_path) if r.event_type == 'PAPER_FEEDBACK_OBSERVED']
        return [event for row in rows for event in row['processed_event_metadata'] if event['market_symbol']]

    def assert_quarantined(self):
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        self.assertTrue((Path(self.snapshot.journal_path).parent / 'quarantine.json').exists())

    def test_valid_ordered_available_events_reach_paper_with_original_values(self):
        adapter = self.boot()
        self.at(80)
        self.cycle(100, offer=False)  # places the native quotes at F=1000
        self.at(290)
        self.publish_depth(1180, bids=(('99.95', '7.5'),), asks=(('100.06', '3'),))
        self.publish_trades(1200, dict(price='99.00', quantity='0.3', side=2, time=1200, trade_id='t-1'))
        self.drain()
        result, events = self.cycle(300)
        self.assertIs(type(result), TimedCycleResult)
        self.assertEqual(result.deferred_events, ())
        kinds = [type(item.event) for item in events]
        self.assertEqual(kinds, [BookLevelUpdate, BookLevelUpdate, TopOfBookUpdate, AggressiveTradeEvent])
        for item in events:
            frame_clock = item.received
            self.assertIs(type(item), TimedMarketEvent)
            self.assertLessEqual(item.available.monotonic_after_ns, observation(300).monotonic_before_ns)
            self.assertGreaterEqual(item.available.monotonic_before_ns, frame_clock.monotonic_after_ns)
            if item.provenance.original_quantity is not None:
                self.assertEqual(Decimal(str(getattr(item.event, 'quantity', getattr(item.event, 'displayed_quantity', None)))),
                                 Decimal(item.provenance.original_quantity))
        trade = events[-1]
        self.assertEqual((trade.event.taker_side, trade.event.price, trade.event.quantity, trade.event.trade_id,
                          trade.event.exchange_timestamp_ms, trade.provenance.time_semantics), ('SELL', 99.0, .3, 't-1', 1200, 'TRADE_TIME'))
        self.assertEqual({item.provenance.time_semantics for item in events[:3]}, {'DEPTH_PUBLICATION_TIME'})
        self.assertEqual(events[2].event, TopOfBookUpdate(SYMBOL, 99.95, 100.05, 1180))
        metadata = self.feedback_metadata()
        self.assertEqual([(e['event_type'], e['market_exchange_timestamp_ms'], e['trade_id']) for e in metadata],
            [('BOOK_UPDATE', 1180, None), ('BOOK_UPDATE', 1180, None), ('TOP_OF_BOOK_UPDATE', 1180, None),
             ('MARKET_TRADE', 1200, 't-1')])
        fills = [r for r in result.step.feedback_result.remapped_responses if r.response_type.value == 'FILL_RECEIVED']
        self.assertEqual(len(fills), 1)
        self.assertEqual(self.session.accounting.base_quantity, Decimal('0.3'))
        self.assertEqual(adapter.counts['admitted'], 4)
        self.assertEqual(adapter.pending, [])

    def test_duplicate_trade_is_never_offered_and_conflict_is_a_feed_fault(self):
        adapter = self.boot()
        self.at(80)
        self.cycle(100, offer=False)
        self.at(290)
        trade = dict(price='99.00', quantity='0.1', side=2, time=1150, trade_id='dup')
        self.publish_trades(1150, trade)
        self.publish_trades(1160, trade)  # exact redelivery: the driver's dedup drops it
        self.drain()
        _, events = self.cycle(300)
        self.assertEqual([item.event.trade_id for item in events], ['dup'])
        self.assertEqual(self.source.metrics['duplicate_trades'], 1)
        self.at(490)
        with self.assertRaises(Exception):
            self.publish_trades(1300, dict(trade, quantity='0.2'))  # same ID, different content
        with self.assertRaisesRegex(MarketEventAdapterError, 'FEED_FAULT'):
            self.drain()
        with self.assertRaises(MarketEventAdapterError):
            adapter.offer()

    def test_late_unavailable_and_future_available_events_fail_closed_or_defer(self):
        for case in ('after_D_in_frontier', 'after_D_beyond_frontier', 'before_frontier'):
            with self.subTest(case):
                self.setUp()
                adapter = self.boot()
                self.at(80)
                self.cycle(100, offer=False)
                self.at(305 if case.startswith('after_D') else 290)  # D of the next cycle is observation(300)
                time = dict(after_D_in_frontier=1200, after_D_beyond_frontier=1300, before_frontier=1005)[case]
                self.publish_trades(time, dict(price='99.00', quantity='0.1', side=2, time=time, trade_id='x'))
                self.drain()
                before = records(self.snapshot.journal_path)
                if case == 'after_D_beyond_frontier':
                    result, offered = self.cycle(300)
                    self.assertEqual(result.deferred_events, offered)
                    self.assertEqual(adapter.pending, list(offered))  # retained, original objects and order
                    self.at(490)
                    result, again = self.cycle(500)
                    self.assertEqual(again, offered)
                    self.assertEqual(result.deferred_events, ())
                    self.assertEqual([e['trade_id'] for e in self.feedback_metadata()], ['x'])
                else:
                    with self.assertRaises((fresh.FreshSessionError, ValueError)):
                        self.cycle(300)
                    self.assert_quarantined()
                    self.assertEqual(records(self.snapshot.journal_path), before)
                    with self.assertRaises(MarketEventAdapterError):
                        adapter.offer()
                    self.assertEqual(adapter.close()['unadmitted_on_close'], 0)

    def test_out_of_order_publication_inside_the_frontier_is_ordered_by_exchange_time(self):
        self.boot()
        self.at(80)
        self.cycle(100, offer=False)
        self.at(290)
        self.publish_trades(1190, dict(price='101.00', quantity='0.1', side=1, time=1190, trade_id='late-print'))
        self.publish_trades(1195, dict(price='101.00', quantity='0.1', side=1, time=1120, trade_id='early-print'))
        self.drain()
        _, events = self.cycle(300)
        self.assertEqual([item.event.trade_id for item in events], ['late-print', 'early-print'])  # receipt order
        self.assertEqual([e['trade_id'] for e in self.feedback_metadata()], ['early-print', 'late-print'])  # Paper time order

    def test_session_start_frontier_separates_history_from_omission(self):
        adapter = self.boot(start=1000)
        self.at(80)  # available before session_start=observation(89)
        self.publish_trades(1000, dict(price='99.00', quantity='0.1', side=2, time=999, trade_id='history'))
        self.drain()
        self.assertEqual((adapter.counts['pre_session'], adapter.pending), (1, []))
        self.at(95)  # available after the session started, yet before its start frontier
        self.publish_trades(1001, dict(price='99.00', quantity='0.1', side=2, time=1000, trade_id='omitted'))
        with self.assertRaisesRegex(MarketEventAdapterError, 'LATE_FOR_SESSION_START_FRONTIER'):
            self.drain()

    def test_incompatible_numbers_and_incoherent_frames_are_rejected_before_paper(self):
        self.boot()
        self.at(80)
        self.cycle(100, offer=False)
        self.at(290)
        self.publish_trades(1150, dict(price='99.00', quantity='0.15', side=2, time=1150, trade_id='off-grid'))
        before = (self.session.paper.current_time_ms, self.session.paper.event_queue.pending_events())
        with self.assertRaisesRegex(MarketEventAdapterError, 'not representable on the Paper grid'):
            self.drain()
        self.assertEqual((self.session.paper.current_time_ms, self.session.paper.event_queue.pending_events()), before)
        self.assertEqual(self.adapter.pending, [])
        # Conversion is pure over original frames: incoherent availability, gaps and bootstrap state.
        adapter = MarketEventAdapter(self.source, execution_constraints=self.session.fixed['execution_constraints'],
            start_frontier_ms=1000, session_start=observation(89), max_pending_events=8)
        self.at(290)
        self.publish_depth(1180, bids=(('99.95', '2'),))
        frame = self.source._output[-1]
        with self.assertRaisesRegex(MarketEventAdapterError, 'AVAILABILITY'):
            adapter.convert(replace(frame, available_at=observation(10)))
        adapter.next_sequence = frame.receipt.sequence + 5
        with self.assertRaisesRegex(MarketEventAdapterError, 'SEQUENCE'):
            adapter.convert(frame)
        adapter.next_sequence = None
        bootstrap = adapter.convert(replace(frame, disposition='SUPERSEDED_BY_SNAPSHOT', book_state='VALIDATING', top=None))
        self.assertEqual((bootstrap.events, bootstrap.not_converted), ((), 'DEPTH_SUPERSEDED_BY_SNAPSHOT_VALIDATING'))

    def test_overflow_is_terminal_without_partial_admission(self):
        adapter = self.boot(capacity=2)
        self.at(80)
        self.cycle(100, offer=False)
        self.at(290)
        self.publish_depth(1180, bids=(('99.95', '7'),), asks=(('100.06', '3'),))  # two levels + top = 3 events
        with self.assertRaisesRegex(MarketEventAdapterError, 'CAPACITY'):
            self.drain()
        self.assertEqual(adapter.pending, [])
        self.assertEqual(self.consumed + 1, self.source.metrics['consumed'])  # persisted and transferred, then refused
        with self.assertRaises(MarketEventAdapterError):
            adapter.offer()

    def test_feed_fault_refuses_before_transfer(self):
        adapter = self.boot()
        self.at(290)
        self.publish_trades(1150, dict(price='99.00', quantity='0.1', side=2, time=1150, trade_id='kept'))
        retained = tuple(self.source._output)
        self.source.failure = 'INJECTED_TRANSPORT_FAULT'
        with self.assertRaisesRegex(MarketEventAdapterError, 'FEED_FAULT: INJECTED_TRANSPORT_FAULT'):
            self.drain()
        self.assertEqual(tuple(self.source._output), retained)
        self.assertEqual(self.output.getvalue(), b'')

    def test_stop_and_recovery_never_replay_or_carry_events(self):
        adapter = self.boot()
        self.at(80)
        self.cycle(100, offer=False)
        self.at(290)
        self.publish_trades(1300, dict(price='99.00', quantity='0.1', side=2, time=1300, trade_id='future'))
        self.drain()
        result, offered = self.cycle(300)
        self.assertEqual(result.deferred_events, offered)
        self.at(490)
        self.publish_trades(1350, dict(price='99.00', quantity='0.15', side=2, time=1350, trade_id='bad'))
        with self.assertRaises(MarketEventAdapterError):
            self.drain()
        with self.assertRaises(fresh.FreshSessionError):
            self.owner.halt()  # resting orders: native HALT_NOT_CLEAN, no implicit cancel
        counts = adapter.close()
        self.assertEqual(counts['unadmitted_on_close'], 1)
        with self.assertRaises(MarketEventAdapterError):
            adapter.offer()
        with self.assertRaises(fresh.FreshSessionError):  # quarantined domain refuses a successor
            initialize(RecoveryCoordinator(), self.root / 'domain', timed_profile=profile(*cycle_samples(100)),
                       market_data_source=self.source, health_policy=POLICY)


if __name__ == '__main__':
    unittest.main()
