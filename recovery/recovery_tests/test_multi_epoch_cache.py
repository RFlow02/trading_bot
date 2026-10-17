"""The live/replay cursor retains bounded descriptors and resolves cold epochs from the journal."""
from unittest.mock import patch

from recovery.recovery_files.epoch_journal import ClockCursor, EPOCH_CACHE_LIMIT, WINDOW_CACHE_LIMIT
from recovery.recovery_files.streaming_replay import replay_journal
from recovery.recovery_tests.epoch_fixture import cycle_samples, observation
from recovery.recovery_tests.test_multi_epoch_carry import _Carry, decision, barrier_at
from risk.risk_files.risk_models import ControlInputs


class DescriptorCacheTests(_Carry):
    def test_twenty_epochs_keep_a_fixed_cache_and_resolve_old_observations(self):
        session = self.boot("twenty-epochs", q0_expires_ms=50_000, policy=dict(max_epochs=32))
        old_id = None
        for index in range(20):
            market = self.market(index, 0.)
            self.clock.set(*cycle_samples(decision(index)))
            self.owner.run_timed_cycle(market_state=market, risk_control=ControlInputs(False))
            if index < 19:
                self.renew(index, 50_000)
                if index == 2:
                    old_id = session._cursor().active_id
            self.assertLessEqual(len(session._cursor().catalog), EPOCH_CACHE_LIMIT)
            self.assertLessEqual(len(session._cursor().timeline), EPOCH_CACHE_LIMIT)
        cursor = session._cursor()
        self.assertNotIn(old_id, cursor.catalog)
        receipt = observation(barrier_at(2) + 10)
        self.assertEqual(cursor.epoch_at(receipt), (3, old_id))
        old = cursor.descriptor(3, old_id)
        self.assertEqual(old.index, 3)
        self.assertGreaterEqual(old.exchange_interval(receipt.monotonic_after_ns)[1], 0)
        self.assertLessEqual(len(cursor.catalog), EPOCH_CACHE_LIMIT)
        self.assertEqual(cursor.epoch_at(observation(decision(19))), (19, cursor.active_id))
        # Cold lookups of old epochs evict recent descriptors whose windows the timeline still holds:
        # a later descriptor request for such an epoch must reload it, not report it absent.
        recent = {window[0]: window[1] for window in cursor.timeline}
        for index in range(1, 11):
            cursor.descriptor(*cursor.epoch_at(observation(barrier_at(index - 1) + 10)))
        evicted = [index for index, identifier in recent.items() if identifier not in cursor.catalog]
        self.assertTrue(evicted)
        for index in evicted:
            self.assertEqual(cursor.descriptor(index, recent[index]).index, index)
        self.assertLessEqual(len(cursor.catalog), EPOCH_CACHE_LIMIT)
        self.assertLessEqual(len(cursor._windows), WINDOW_CACHE_LIMIT)
        state = cursor.state()
        max_cache = []
        native = ClockCursor._cache_epoch
        def observe_cache(this, identifier, epoch):
            native(this, identifier, epoch)
            max_cache.append(len(this.catalog))
        with patch.object(ClockCursor, "_cache_epoch", observe_cache):
            replayed = replay_journal(session.path, session.risk.risk_config, verified_genesis=session.genesis)
        self.assertEqual(replayed.clock, state)
        self.assertTrue(max_cache)
        self.assertLessEqual(max(max_cache), EPOCH_CACHE_LIMIT)

