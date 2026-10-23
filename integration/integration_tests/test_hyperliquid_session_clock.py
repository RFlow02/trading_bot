"""Hyperliquid multi-epoch session Clock on a deterministic fake local clock and exchangeStatus source."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from common.receive_clock import ReceiveClock
from integration.integration_files.epoch_renewal import RenewalLimits
from integration.integration_files.hyperliquid_session_clock import (
    HyperliquidClockProfile, HyperliquidSessionClock, campaign_sha256, exchange_anchor_offset_ns,
    exchange_anchored_sampler,
)
from recovery.recovery_files.epoch_journal import campaign_sha256 as recovery_campaign_sha256

LAG_MS = 200  # exchangeStatus trails the true instant (measured 160-310 ms)


class FakeTime:
    def __init__(self):
        self.monotonic = 10**12
        self.offset = 1_792_000_000_000 * 10**6 - self.monotonic  # true time = monotonic + offset
        self.os_error = 0                                            # OS wall clock = true time + os_error
        self.server_calls = 0

    def sample(self):
        self.monotonic += 1_000
        before = self.monotonic
        self.monotonic += 1_000
        return ReceiveClock(before + self.offset + self.os_error + 500, before, self.monotonic)

    def read_monotonic(self):
        self.monotonic += 1_000
        return self.monotonic

    def advance(self, ms):
        self.monotonic += ms * 1_000_000

    async def fetch(self):
        self.server_calls += 1
        self.monotonic += 3_000_000  # 3 ms network
        return (self.monotonic + self.offset) // 1_000_000 - LAG_MS


def profile(lifetime_ms=900_000):
    return HyperliquidClockProfile(renewal=RenewalLimits(samples=20, request_timeout_ms=2000, campaign_budget_ms=30_000,
        verification_budget_ms=30, barrier_budget_ms=65, boundary_closure_ms=2000, reaction_ms=1250, drain_bound_ms=1,
        halt_bound_ms=1, shutdown_bound_ms=1, final_closure_ms=1, safety_margin_ms=1, epoch_lifetime_ms=lifetime_ms))


def clock(folder, fake, lifetime_ms=900_000):
    return HyperliquidSessionClock(profile(lifetime_ms), fetch_time=fake.fetch, session_id='hl-test',
                                   evidence_dir=folder, sampler=fake.sample)


class HyperliquidSessionClockTests(unittest.TestCase):
    def test_q0_bounds_contain_the_exchange_time_and_evidence_is_written(self):
        fake = FakeTime()
        with tempfile.TemporaryDirectory() as folder:
            c = clock(folder, fake)
            row = asyncio.run(c.start(3600))
            self.assertEqual(row['epoch']['index'], 0)
            self.assertIsNone(row['epoch']['previous_epoch_id'])
            now = fake.sample()
            low, high = c.interval(now.monotonic_after_ns)
            true_exchange = now.wall_ns // 1_000_000 - LAG_MS
            self.assertLessEqual(low, true_exchange)
            self.assertGreaterEqual(high, true_exchange)
            self.assertLessEqual(high - low, 2 * 1001 + 20)
            self.assertEqual(fake.server_calls, 21)                 # one warm-up and 20 fixed attempts
            self.assertTrue((Path(folder)/'clock_q0.ndjson').is_file())
            self.assertEqual(len((Path(folder)/'clock_epochs.ndjson').read_text().splitlines()), 1)

    def test_renewal_adopts_a_chained_successor_before_expiry(self):
        fake = FakeTime()

        async def scenario(folder):
            c = clock(folder, fake, lifetime_ms=60_000)
            first = await c.start(3600)
            for _ in range(400):
                fake.advance(250)
                record = await c.tick()
                await asyncio.sleep(0)
                if record is not None:
                    return c, first, record
            self.fail('no renewal')

        with tempfile.TemporaryDirectory() as folder:
            c, first, record = asyncio.run(scenario(folder))
            self.assertEqual(record['epoch']['index'], 1)
            self.assertEqual(record['epoch']['previous_epoch_id'], first['epoch_id'])
            self.assertEqual(len(record['campaign']['rows']), 20)
            self.assertEqual(record['continuity']['status'], 'CONTINUITY_CHECK_PASSED')
            self.assertEqual(c.view.epoch.campaign_sha256, campaign_sha256(record['campaign']))
            self.assertFalse(c.collecting)
            rows = [json.loads(line) for line in (Path(folder)/'clock_epochs.ndjson').read_text().splitlines()]
            self.assertEqual([r['epoch']['index'] for r in rows], [0, 1])

    def test_local_wall_step_is_terminal(self):
        fake = FakeTime()

        async def scenario(folder):
            c = clock(folder, fake)
            await c.start(3600)
            fake.offset += 50_000_000  # the wall clock jumps 50 ms against monotonic time
            await c.tick()

        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            asyncio.run(scenario(folder))

    def test_local_clock_far_ahead_of_the_exchange_stops_at_the_first_check(self):
        """Live 2026-10-23 after a crash: Windows lost NTP sync and ran ~800 ms ahead; the interval's lower bound
        fell more than half the width limit below the wall clock. The margin check must stop, never widen."""
        fake = FakeTime()
        lagging = fake.fetch

        async def far_behind():
            return await lagging() - 1000          # exchange stamp 1.2 s behind the local wall clock in total

        async def scenario(folder):
            c = HyperliquidSessionClock(profile(), fetch_time=far_behind, session_id='hl-test', evidence_dir=folder,
                                        sampler=fake.sample)
            await c.start(3600)
            await c.tick()

        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(ValueError, 'INSUFFICIENT_SAFE_MARGIN'):
            asyncio.run(scenario(folder))

    def test_exchange_anchored_local_time_ignores_the_os_wall_clock(self):
        """An OS clock 800 ms ahead (the case that stopped the live smoke) and a later 50 ms OS step change nothing:
        session local time is monotonic anchored to exchangeStatus; epochs and renewals still run."""
        fake = FakeTime()
        fake.os_error = 800_000_000

        async def scenario(folder):
            offset = await exchange_anchor_offset_ns(fake.fetch, monotonic=fake.read_monotonic)
            c = HyperliquidSessionClock(profile(60_000), fetch_time=fake.fetch, session_id='hl-test',
                                        evidence_dir=folder, sampler=exchange_anchored_sampler(offset, fake.read_monotonic))
            await c.start(3600)
            await c.tick()
            fake.os_error += 50_000_000
            for _ in range(400):
                fake.advance(250)
                record = await c.tick()
                await asyncio.sleep(0)
                if record is not None:
                    return record
            self.fail('no renewal')

        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(asyncio.run(scenario(folder))['epoch']['index'], 1)

    def test_anchor_offset_uses_the_minimum_round_trip_probe(self):
        fake, delays = FakeTime(), iter([40, 3, 25])

        async def fetch():
            fake.monotonic += next(delays)*1_000_000
            return (fake.monotonic + fake.offset)//1_000_000

        offset = asyncio.run(exchange_anchor_offset_ns(fetch, probes=3, monotonic=fake.read_monotonic))
        self.assertLess(abs(offset - fake.offset), 3_000_000)    # within half the 3 ms round trip

    def test_campaign_digest_is_the_recovery_domain(self):
        value = dict(rows=[dict(index=0, status='VALID')], selected_index=0)
        self.assertEqual(campaign_sha256(value), recovery_campaign_sha256(value))

    def test_profile_payload_round_trip(self):
        p = profile()
        self.assertEqual(HyperliquidClockProfile.from_payload(json.loads(json.dumps(p.payload()))), p)
        with self.assertRaises(ValueError):
            HyperliquidClockProfile(samples=21)  # renewal campaigns must use the Q0 sample count


if __name__ == '__main__':
    unittest.main()
