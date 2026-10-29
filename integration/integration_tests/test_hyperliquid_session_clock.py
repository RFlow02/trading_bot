"""Hyperliquid multi-epoch session Clock on a deterministic fake local clock and exchangeStatus source."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from common.receive_clock import ReceiveClock
from integration.integration_files.epoch_renewal import RenewalLimits
from integration.integration_files.hyperliquid_session_clock import (
    WALL_SLEW_MAX_PPM, ExchangeAnchoredSampler, HyperliquidClockProfile, HyperliquidSessionClock, campaign_sha256,
    exchange_anchor_offset_ns, exchange_anchored_sampler,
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


class DriftingTime(FakeTime):
    """exchangeStatus runs `ppm` against the local monotonic clock (live 2026-10-25: about -22 ppm)."""
    def __init__(self, ppm):
        super().__init__()
        self.ppm, self.start = ppm, self.monotonic

    def exchange_ns(self):
        return self.monotonic + (self.monotonic - self.start)*self.ppm//1_000_000 + self.offset

    async def fetch(self):
        self.server_calls += 1
        self.monotonic += 3_000_000
        return self.exchange_ns()//1_000_000 - LAG_MS


class LaggingTime(FakeTime):
    """exchangeStatus falls `extra_ms` further behind while start_s <= elapsed < end_s: Hyperliquid's lag episodes
    (live 2026-10-29 20:01 UTC: 3 s, which stopped the 80 h run; 20:41 UTC: up to 11.8 s for minutes)."""
    def __init__(self, start_s, end_s, extra_ms=3000):
        super().__init__()
        self.window = (self.monotonic + start_s*10**9, self.monotonic + end_s*10**9)
        self.extra_ms = extra_ms

    async def fetch(self):
        server = await super().fetch()
        return server - (self.extra_ms if self.window[0] <= self.monotonic < self.window[1] else 0)


async def drive(c, fake, seconds):
    end, records = fake.monotonic + seconds*10**9, []
    while fake.monotonic < end:
        fake.advance(250 if c.collecting else 1000)
        record = await c.tick()
        await asyncio.sleep(0)
        if record is not None:
            records.append(record)
    return records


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

    def test_anchored_sampler_slews_toward_a_new_offset_without_a_step(self):
        fake = FakeTime()
        sampler = ExchangeAnchoredSampler(0, fake.read_monotonic)
        offset = lambda: (lambda o: o.wall_ns - o.monotonic_before_ns)(sampler())
        self.assertEqual(offset(), 0)
        self.assertEqual(sampler.retarget(20_000_000, fake.monotonic), 20_000_000)
        fake.advance(100_000)                                         # 100 s at 50 ppm: 5 ms of the 20 ms
        self.assertAlmostEqual(offset(), 5_000_000, delta=1)
        self.assertEqual(sampler.retarget(-10_000_000, fake.monotonic), -10_000_000 - offset())   # from where it is
        fake.advance(10_000)
        self.assertAlmostEqual(offset(), 5_000_000 - 500_000, delta=1)
        fake.advance(10**6)                                           # long after: held at the target, no overshoot
        self.assertEqual(offset(), -10_000_000)
        previous = sampler()
        for _ in range(1000):                                         # never faster than the declared slew
            fake.advance(7)
            current = sampler()
            elapsed = current.monotonic_before_ns - previous.monotonic_before_ns
            self.assertLessEqual(abs(current.wall_ns - previous.wall_ns - elapsed), elapsed*WALL_SLEW_MAX_PPM//10**6 + 1)
            previous = current
        with self.assertRaises(ValueError):
            sampler.retarget(0, sampler.since_ns - 1)                 # a slew never starts before the last one

    def test_a_drifting_local_clock_stops_after_hours_without_the_slew_and_runs_with_it(self):
        """Live 2026-10-25 (24 h run v4): the monotonic clock drifted ~80 ms/h from exchangeStatus and the fixed
        offset failed the renewal skew margin after 9.85 h. Here -40 ppm: re-aimed at each renewal, it runs 12 h."""
        async def run(folder, slewing, hours=12):
            fake = DriftingTime(-40)
            offset = await exchange_anchor_offset_ns(fake.fetch, monotonic=fake.read_monotonic)
            anchored = ExchangeAnchoredSampler(offset, fake.read_monotonic)
            c = HyperliquidSessionClock(profile(), fetch_time=fake.fetch, session_id='hl-test', evidence_dir=folder,
                                        sampler=anchored if slewing else (lambda: anchored()))
            await c.start(hours*3600 + 3600)
            end, records = fake.monotonic + hours*3600*10**9, []
            while fake.monotonic < end:
                remaining = c.view.expires_monotonic_ns - fake.monotonic
                fake.advance(250 if c.collecting else 1_000 if remaining < 120*10**9 else 30_000)
                record = await c.tick()
                await asyncio.sleep(0)
                if record is not None:
                    records.append(record)
            now = anchored()
            return records, abs(now.wall_ns - fake.exchange_ns())

        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(ValueError, 'INSUFFICIENT_SAFE_MARGIN'):
            asyncio.run(run(folder, slewing=False))
        with tempfile.TemporaryDirectory() as folder:
            records, error_ns = asyncio.run(run(folder, slewing=True))
            self.assertGreaterEqual(len(records), 12*4 - 1)                # one renewal per 15 min epoch
            self.assertTrue(all(abs(r['wall_slew']['correction_ns']) < 60_000_000 for r in records))
            self.assertLess(error_ns, 300_000_000)                         # within the 200 ms exchangeStatus lag + 100
            rows = [json.loads(line) for line in (Path(folder)/'clock_epochs.ndjson').read_text().splitlines()]
            self.assertEqual(rows[-1]['wall_slew']['max_ppm'], WALL_SLEW_MAX_PPM)

    def test_an_exchange_lag_during_a_renewal_rejects_the_candidate_and_a_retry_renews(self):
        """The first campaigns fall inside a 3 s exchangeStatus lag: their candidates are recorded and discarded,
        the current epoch stays, and a campaign after the lag is adopted. The run never stops."""
        fake = LaggingTime(590, 700)     # profile(): 15 min epochs, renewal from 10 min of age

        async def scenario(folder):
            c = clock(folder, fake)
            await c.start(7200)
            return c, await drive(c, fake, 1200)

        with tempfile.TemporaryDirectory() as folder:
            c, records = asyncio.run(scenario(folder))
            rows = [json.loads(line) for line in (Path(folder)/'clock_epochs.ndjson').read_text().splitlines()]
            rejected = [r['rejected_renewal'] for r in rows if 'rejected_renewal' in r]
            self.assertGreaterEqual(len(rejected), 2)
            self.assertEqual(c.rejections, [r['reason'] for r in rejected])
            self.assertTrue(set(c.rejections) <= {'CLOCK_BOUNDARY_CLOSURE_OUTSIDE_INTERVAL',
                                                  'CLOCK_CAMPAIGN_NATIVE_INTERVALS_DISAGREE'})
            self.assertTrue(all(r['epoch_index'] == 0 for r in rejected))           # epoch 0 kept during the lag
            closure = next(r['closure'] for r in rejected if r['reason'] == 'CLOCK_BOUNDARY_CLOSURE_OUTSIDE_INTERVAL')
            self.assertLess(closure['server_time_ms'], closure['allowed_ms']['current'][0])   # the stale server time
            self.assertGreaterEqual(len(records), 1)
            self.assertEqual([r['epoch']['index'] for r in records], list(range(1, len(records) + 1)))
            self.assertEqual(records[0]['epoch']['previous_epoch_id'], rows[0]['epoch_id'])
            self.assertEqual(c.rejected_in_epoch, 0)
            now = fake.sample()
            low, high = c.interval(now.monotonic_after_ns)
            self.assertLessEqual(low, now.wall_ns // 1_000_000 - LAG_MS)
            self.assertGreaterEqual(high, now.wall_ns // 1_000_000 - LAG_MS)

    def test_the_paper_config_survives_a_30_min_lag_of_12_s(self):
        """The live config's 60 min epochs, renewed from 10 min of age, outlast the longest lag seen (11.8 s for
        minutes, 2026-10-29 20:41 UTC) with margin: the run keeps epoch 0 and renews after the lag."""
        config = json.loads((Path(__file__).resolve().parents[2]/'config'/'hyperliquid_continuous_paper_g2_v1.json')
                            .read_bytes())
        fake = LaggingTime(590, 590 + 1800, extra_ms=11_800)

        async def scenario(folder):
            c = HyperliquidSessionClock(HyperliquidClockProfile.from_payload(config['clock']), fetch_time=fake.fetch,
                                        session_id='hl-test', evidence_dir=folder, sampler=fake.sample)
            await c.start(4*3600)
            return c, await drive(c, fake, 3600)

        with tempfile.TemporaryDirectory() as folder:
            c, records = asyncio.run(scenario(folder))
            self.assertGreaterEqual(len(c.rejections), 20)
            self.assertGreaterEqual(len(records), 1)
            self.assertEqual(records[0]['epoch']['index'], 1)
            now = fake.sample()
            low, high = c.interval(now.monotonic_after_ns)
            self.assertLessEqual(low, now.wall_ns // 1_000_000 - LAG_MS)
            self.assertGreaterEqual(high, now.wall_ns // 1_000_000 - LAG_MS)

    def test_a_lag_that_never_ends_stops_when_the_current_epoch_margin_runs_out(self):
        fake = LaggingTime(590, 10**6)

        async def scenario(folder):
            c = clock(folder, fake)
            await c.start(7200)
            await drive(c, fake, 1200)

        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(
                ValueError, r'INSUFFICIENT_SAFE_MARGIN after \d+ rejected renewals'):
            asyncio.run(scenario(folder))

    def test_a_local_wall_step_during_a_campaign_is_still_terminal(self):
        fake = FakeTime()

        async def scenario(folder):
            c = clock(folder, fake)
            await c.start(3600)
            while not c.collecting:
                fake.advance(1000)
                await c.tick()
            fake.offset += 50_000_000
            await drive(c, fake, 60)

        with tempfile.TemporaryDirectory() as folder, self.assertRaises(ValueError):
            asyncio.run(scenario(folder))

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
