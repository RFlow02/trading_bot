"""D1.4B-5: declared opening window, native drain and last-trade venue gate.

Native Clock-owned Recovery, QuoteEngine/Risk/OMS/PaperExchange/Accounting and
real SQLite with the pinned driver fed synthetic wire. No network.
"""
from collections import Counter, defaultdict
from dataclasses import replace
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration.integration_files import paper_closed_loop
from integration.integration_files.market_event_adapter import MarketEventAdapter
from integration.integration_files.timing_envelope import trial_risk_config
from integration.integration_tests.test_causal_clock import observation
from market_data.market_tests.test_mexc_causal_driver import send_depth, drain
from market_data.market_tests.test_mexc_d1_decoder import deal, wrapper
from oms.oms_files.order_normalizer import ExecutionConstraints
from paper_execution.paper_files.paper_models import AggressiveTradeEvent
from quote_engine.quote_files.quote_engine import InstrumentConstraints
from recovery.recovery_files import fresh_session as fresh
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_bridge import RecoveryStateError, restore_owners
from recovery.recovery_files.trial_contract import (
    LastTradeTracker, OpeningWindow, TrialContractError, VenueContract,
)
from recovery.recovery_tests.health_fixture import FeedFixture, POLICY, initialize, runtime
from recovery.recovery_tests.test_supervised_session import private_session, records
from recovery.recovery_tests.test_timed_session import cycle_samples, profile, timed_event, timed_market
from risk.risk_files.risk_models import ControlInputs, LatchPhase, RiskAction

SYMBOL = 'ETH/USDT'
INSTRUMENT = InstrumentConstraints(0.01, 1.0)
EXECUTION = ExecutionConstraints(INSTRUMENT, 0.1, 0.1)


def venue_market(**changes):
    market = dict(symbol=SYMBOL, active=True, spot=True, precision=dict(price=.01, amount=.1),
        limits=dict(amount=dict(min=.1), cost=dict(min=1., max=4000000)),
        info=dict(tradeSideType=1, isSpotTradingAllowed=True, orderTypes=['LIMIT'],
                  filters=[dict(filterType='PERCENT_PRICE_BY_SIDE', bidMultiplierUp='0.005', askMultiplierDown='0.005')]))
    market.update(changes)
    return json.dumps(market, sort_keys=True)


class Samples:
    def __init__(self):
        self.items = [observation(90)]

    def cycle(self, at):
        self.items = list(cycle_samples(at))

    def __call__(self):
        return self.items.pop(0)


class TrialLifecycleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='stark-d14b5-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def boot(self, name='domain', *, window=None, venue=False, max_age=1000, tracker=None, market_json=None):
        self.feed = FeedFixture()
        self.addCleanup(self.feed.close)
        owner, self.samples = RecoveryCoordinator(), Samples()
        self.owner = owner
        self.addCleanup(lambda: private_session(owner) is not None and private_session(owner)._close())
        values = runtime()
        config = trial_risk_config(values['risk_session'].risk_config, pending_new_ms=1000, cancel_pending_ms=1000)
        session = replace(values['risk_session'], risk_config=config)
        self.tracker = tracker or LastTradeTracker()
        contract = VenueContract(market_json or venue_market(), max_age, self.tracker) if venue else None
        self.snapshot = initialize(owner, self.root / name, timed_profile=profile(clock_sampler=self.samples),
            market_data_source=self.feed.driver, health_policy=POLICY, risk_session=session,
            instrument_constraints=INSTRUMENT, execution_constraints=EXECUTION, opening_window=window, venue=contract)
        self.session = private_session(owner)
        return self.session

    def cycle(self, index, *, shift=0., events=(), kill=False):
        at = 100 + 200 * index
        source = self.feed.driver
        source.clock_sampler = lambda: observation(at - 10)
        top = source.health_book().top
        bid, ask = round(99.95 + shift, 2), round(100.05 + shift, 2)
        if (bid, ask) != (top[0], top[1]):
            nonce = source.orderbooks[SYMBOL]['nonce']
            send_depth(source, self.feed.client, nonce + 1, nonce + 3,
                bids=((str(top[0]), '0'), (str(bid), '10')), asks=((str(top[1]), '0'), (str(ask), '10')))
            drain(source)
            top = source.health_book().top
        market = replace(timed_market(at), best_bid=top[0], best_ask=top[1], bid_quantity=top[2], ask_quantity=top[3])
        self.samples.cycle(at)
        timed = tuple(timed_event(event, at - 20, at - 15) for event in events)
        return self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(kill), market_events=timed)

    @staticmethod
    def commands(result):
        return Counter(p.command.command_type.value for p in result.step.decision_result.oms_result.prepared_commands)

    def trade(self, price, at_ms, available_ms, trade_id):
        self.tracker.observe(trade_id=trade_id, price=Decimal(price), exchange_timestamp_ms=at_ms,
                             available=observation(available_ms))

    def quarantine(self):
        self.assertIs(self.owner.state, RecoveryState.HALTED)
        marker = Path(self.snapshot.journal_path).parent / 'quarantine.json'
        return json.loads(marker.read_text())

    def test_legacy_genesis_is_unchanged_and_trial_is_fingerprinted(self):
        legacy = self.boot('legacy')
        self.assertNotIn('trial', json.loads(legacy.genesis.payload_json)['configuration'])
        self.assertIsNone(self.cycle(0).opening)
        declared = self.boot('declared', window=OpeningWindow(2, 5_000_000), venue=True)
        configuration = json.loads(declared.genesis.payload_json)['configuration']
        self.assertEqual(configuration['trial']['opening_window'], dict(max_opening_cycles=2, close_at_local_ms=5_000_000))
        self.assertEqual(configuration['trial']['venue']['max_last_trade_age_ms'], 1000)
        inspect_recovery_history(declared.path, declared.risk.risk_config, verified_genesis=declared.genesis)
        tampered = replace(declared.genesis, payload_json=declared.genesis.payload_json.replace(
            '"max_opening_cycles":2', '"max_opening_cycles":9'))
        with self.assertRaises(RecoveryStateError):
            restore_owners(declared.path, declared.risk.risk_config, verified_genesis=tampered)
        with self.assertRaises(TrialContractError):
            OpeningWindow(-1)
        with self.assertRaises(TrialContractError):
            VenueContract(venue_market(), 1000, self.tracker).require_execution_constraints(
                ExecutionConstraints(InstrumentConstraints(0.01, 1.0), 0.01, 0.1))

    def test_closed_window_drains_with_native_cancels_and_halts_clean_when_flat(self):
        self.boot(window=OpeningWindow(2))
        opened = [self.commands(self.cycle(0)), self.commands(self.cycle(1))]
        self.assertEqual(opened[0], Counter(PLACE=1))
        closing = self.cycle(2, shift=.02)  # a moved market would REPLACE; the window forbids any PLACE
        self.assertTrue(closing.opening['window_closed'])
        self.assertEqual(self.commands(closing), Counter(CANCEL=1))
        self.assertIs(closing.step.decision_result.risk_result.risk_decision.action, RiskAction.ALLOW)
        status = []
        for index in range(3, 8):
            result = self.cycle(index, shift=.02)
            self.assertNotIn('PLACE', self.commands(result))
            status.append(self.owner.drain_status())
            if status[-1]['complete']:
                break
        self.assertTrue(status[-1]['complete'])
        self.assertEqual(self.session.risk.latch.phase, LatchPhase.NORMAL)
        self.owner.halt()
        self.assertTrue((Path(self.snapshot.journal_path).parent / 'clean_halt.json').exists())
        successor = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(successor) is not None and private_session(successor)._close())
        initialize(successor, self.root / 'domain', timed_profile=profile(*cycle_samples(100)),
                   market_data_source=self.feed.driver, health_policy=POLICY, empty=True,
                   risk_session=replace(runtime()['risk_session'], risk_config=self.session.risk.risk_config))

    def test_time_cutoff_closes_monotonically_before_the_cycle_count(self):
        self.boot(window=OpeningWindow(10, close_at_local_ms=1_000_270))  # decision of cycle 1 is 1_000_270
        self.assertFalse(self.cycle(0).opening['window_closed'])
        self.assertTrue(self.cycle(1).opening['window_closed'])
        self.assertTrue(self.session.openings_closed)
        self.assertTrue(self.cycle(2).opening['window_closed'])

    def test_place_after_closure_is_refused_before_prepared_keeping_start(self):
        self.boot(window=OpeningWindow(0))  # closed from the first cycle
        original = paper_closed_loop.run_paper_closed_loop_step
        def keep_quotes(**arguments):  # simulate a broken closure that would still quote
            return original(**dict(arguments, quote_config=self.session.fixed['quote_config']))
        before = records(self.snapshot.journal_path)
        with patch.object(fresh, 'run_paper_closed_loop_step', keep_quotes):
            with self.assertRaisesRegex(fresh.FreshSessionError, 'opening window'):
                self.cycle(0)
        after = records(self.snapshot.journal_path)
        self.assertEqual(after[:-1], before)
        self.assertEqual(after[-1].event_type, 'RECOVERY_CYCLE_STARTED')
        self.assertEqual(self.session.paper.orders_snapshot(), ())
        self.assertEqual(self.quarantine()['reason'], 'CYCLE_FAILED')

    def test_storage_fault_in_a_draining_cycle_is_terminal(self):
        from recovery.recovery_files.durable_journal import JournalStorageError
        self.boot(window=OpeningWindow(1))
        self.cycle(0)
        self.cycle(1)
        orders = self.session.paper.orders_snapshot()
        original, error = self.session.journal.append, JournalStorageError('injected persistence failure')
        def append(*args, **kwargs):
            if kwargs['event_type'] == 'OMS_PREPARED_BATCH':
                raise error
            return original(*args, **kwargs)
        with patch.object(self.session.journal, 'append', side_effect=append):
            with self.assertRaises(JournalStorageError):
                self.cycle(2, shift=.02)  # the closed window would CANCEL; PREPARED cannot be made durable
        self.assertEqual(records(self.snapshot.journal_path)[-1].event_type, 'RECOVERY_CYCLE_STARTED')
        self.assertEqual(self.session.paper.orders_snapshot(), orders)  # nothing routed
        self.assertEqual(self.quarantine()['reason'], 'CYCLE_FAILED')

    def test_residual_inventory_drains_but_never_certifies_clean(self):
        self.boot(window=OpeningWindow(2))
        self.cycle(0)
        self.cycle(1, events=(AggressiveTradeEvent(SYMBOL, 'SELL', 99., .4, 1200, 'fill-1'),))
        self.assertEqual(self.session.accounting.base_quantity, Decimal('0.4'))
        for index in range(2, 8):
            self.cycle(index)
            if self.owner.drain_status()['complete']:
                break
        status = self.owner.drain_status()
        self.assertTrue(status['complete'])
        self.assertEqual(status['base_quantity'], '0.4')
        with self.assertRaises(fresh.FreshSessionError):
            self.owner.halt()
        marker = self.quarantine()
        self.assertEqual(marker['reason'], 'HALT_NOT_CLEAN')
        self.assertFalse(marker['paper_events_pending'])
        with self.assertRaises(fresh.FreshSessionError):
            initialize(RecoveryCoordinator(), self.root / 'domain', timed_profile=profile(*cycle_samples(100)),
                       market_data_source=self.feed.driver, health_policy=POLICY, empty=True)

    def test_manual_kill_during_drain_keeps_native_hard_stop(self):
        self.boot(window=OpeningWindow(1))
        self.cycle(0)
        self.cycle(1)
        result = self.cycle(2, kill=True)
        self.assertIs(result.step.decision_result.risk_result.risk_decision.action, RiskAction.HARD_STOP)
        self.assertEqual(self.quarantine()['reason'], 'HARD_STOP')

    def test_venue_reference_gates_openings_without_blocking_cancels(self):
        cases = dict(unavailable=([], 'VENUE_LAST_TRADE_UNAVAILABLE'),
                     stale=([('100.00', 1, 80)], 'VENUE_LAST_TRADE_STALE'),
                     outside_band=([('99.00', 1150, 80)], 'VENUE_BOOK_OUTSIDE_LAST_TRADE_BAND'),
                     lookahead=([('100.00', 1150, 120)], 'VENUE_LAST_TRADE_UNAVAILABLE'),
                     # the in-band price arrives last: the far tied price must still block
                     ambiguous_tie=([('99.00', 1150, 70), ('100.00', 1150, 75)], 'VENUE_BOOK_OUTSIDE_LAST_TRADE_BAND'),
                     fresh=([('100.00', 1150, 80)], None))
        for name, (trades, reason) in cases.items():
            with self.subTest(name):
                self.boot(name, venue=True)
                for index, (price, at_ms, available_ms) in enumerate(trades):
                    self.trade(price, at_ms, available_ms, f'{name}-{index}')
                result = self.cycle(0)
                self.assertEqual(result.opening['venue_reason'], reason)
                self.assertEqual(self.commands(result), Counter(PLACE=1) if reason is None else Counter())
        # A resting order with a now-unusable reference is still cancelled and drained.
        self.boot('cancel', venue=True, max_age=300)
        self.trade('100.00', 1150, 80, 'early')
        self.assertEqual(self.commands(self.cycle(0)), Counter(PLACE=1))
        self.cycle(1)
        moved = self.cycle(2, shift=.02)  # reference now stale: no PLACE, native CANCEL of the old quote
        self.assertEqual(moved.opening['venue_reason'], 'VENUE_LAST_TRADE_STALE')
        self.assertEqual(self.commands(moved), Counter(CANCEL=1))

    def test_out_of_order_trade_never_replaces_a_later_one(self):
        tracker = LastTradeTracker()
        tracker.observe(trade_id='late-print', price=Decimal('101'), exchange_timestamp_ms=1190, available=observation(70))
        tracker.observe(trade_id='early-print', price=Decimal('99'), exchange_timestamp_ms=1120, available=observation(75))
        reference = tracker.reference(observation(100))
        self.assertEqual((reference.prices, reference.trade_ids), ((Decimal('101'),), ('late-print',)))
        self.assertIsNone(tracker.reference(observation(60)))

    def test_effective_place_is_checked_against_every_tied_last_price(self):
        self.boot('guard', venue=True)
        self.trade('90.00', 1150, 80, 'far')  # same millisecond, far price first: band fails for the BID
        with patch.object(VenueContract, 'opening_precondition', return_value=None):
            self.trade('100.00', 1150, 81, 'near')
            with self.assertRaisesRegex(fresh.FreshSessionError, 'venue rejects PLACE: VENUE_BID_PERCENT_PRICE'):
                self.cycle(0)
        self.assertEqual(self.quarantine()['reason'], 'CYCLE_FAILED')
        self.assertEqual(self.session.paper.orders_snapshot(), ())

    def test_adapter_feeds_only_driver_accepted_trades_with_original_prices(self):
        tracker = LastTradeTracker()
        self.boot('adapter', venue=True, tracker=tracker)
        adapter = MarketEventAdapter(self.feed.driver, execution_constraints=EXECUTION, start_frontier_ms=1000,
            session_start=observation(89), max_pending_events=64, last_trades=tracker)
        source = self.feed.driver
        source.clock_sampler = lambda: observation(80)
        trade = dict(price='100.01', quantity='0.1', side=1, time=1150, trade_id='a')
        source.handle_message(self.feed.client, wrapper(deal(**trade), send=1150))
        source.handle_message(self.feed.client, wrapper(deal(**trade), send=1160))  # duplicate: dropped by the driver
        adapter.drain(io.BytesIO(), count=source.metrics['consumed'], written_bytes=0, max_frames=100,
                      max_bytes=1 << 20, metrics=defaultdict(list))
        self.assertEqual(tracker.observed, 1)
        reference = tracker.reference(observation(100))
        self.assertEqual((reference.prices, reference.trade_ids, reference.exchange_timestamp_ms),
                         ((Decimal('100.01'),), ('a',), 1150))
        self.assertEqual(self.commands(self.cycle(0)), Counter(PLACE=1))


if __name__ == '__main__':
    unittest.main()
