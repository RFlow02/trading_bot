"""B5 acquisition, cancellation, native selection and continuous local discipline, entirely offline."""
import asyncio
import copy
from dataclasses import replace
import unittest

from integration.integration_files.epoch_clock import EpochQualification, ExchangeEpoch
from integration.integration_files.epoch_renewal import ClockCampaign, EpochRenewalError, EpochRenewalMonitor, RenewalLimits
from recovery.recovery_files.epoch_journal import ClockCursor, campaign_sha256, genesis_clock
from recovery.recovery_tests.epoch_fixture import candidate, campaign, observation, policy, profile, server_at


def limits(**changes):
    return RenewalLimits(**(dict(samples=20, request_timeout_ms=100, campaign_budget_ms=1000,
        verification_budget_ms=10, barrier_budget_ms=50, boundary_closure_ms=100, reaction_ms=100,
        drain_bound_ms=200, halt_bound_ms=100, shutdown_bound_ms=50, final_closure_ms=50, safety_margin_ms=100,
        epoch_lifetime_ms=10_000) | changes))


class Clock:
    def __init__(self):
        self.at = 100

    def sample(self):
        value = observation(self.at)
        self.at += 1
        return value


class CampaignTests(unittest.IsolatedAsyncioTestCase):
    def make(self, fetch=None, **bound_changes):
        clock, view = Clock(), profile().provisional_view()
        calls = []
        async def endpoint():
            calls.append(clock.at)
            await asyncio.sleep(0)
            return server_at(clock.at)
        value = ClockCampaign(fetch_time=fetch or endpoint, clock_sampler=clock.sample, view=view,
                              limits=limits(**bound_changes), qualification_ref="OFFLINE_UNIT_TEST")
        return clock, value, calls

    async def collect(self, clock, value):
        value.start(clock.sample())
        for _ in range(1000):
            if value.poll() == "READY":
                return value.take()
            await asyncio.sleep(0)
        self.fail("bounded synthetic campaign did not finish")

    async def test_fixed_original_attempts_select_once_and_close_independently(self):
        clock, value, calls = self.make()
        q, evidence = await self.collect(clock, value)
        self.assertEqual(len(calls), 21)
        self.assertEqual(len(evidence["rows"]), 20)
        self.assertEqual([r["index"] for r in evidence["rows"]], list(range(20)))
        self.assertEqual(evidence["warmup"]["index"], -1)
        self.assertEqual(q.expires_monotonic_ns, evidence["anchor"]["monotonic_after_ns"] + 10_000_000_000)
        p = profile()
        cursor = ClockCursor("s", dict(genesis_clock("s", p.local, p.q0, policy()), checkpoint_version=4))
        successor = ExchangeEpoch(1, q, campaign_sha256(evidence), cursor.active_id)
        cursor._campaign(evidence, successor)
        with self.assertRaises(EpochRenewalError):
            value.take()
        closure = await value.independent_closure()
        self.assertEqual(len(calls), 22)
        self.assertLessEqual(closure["before"].monotonic_after_ns, closure["after"].monotonic_before_ns)
        with self.assertRaises(EpochRenewalError):
            await value.independent_closure()
        await value.close()

    async def test_rejected_probe_is_retained_without_replacement_or_retry(self):
        clock = Clock()
        count = 0
        async def endpoint():
            nonlocal count
            count += 1
            return None if count == 4 else server_at(clock.at)
        _, value, _ = self.make(fetch=endpoint)
        value.clock = clock.sample
        q, evidence = await self.collect(clock, value)
        self.assertEqual(count, 21)
        self.assertEqual([r["index"] for r in evidence["rows"] if r["status"] == "REJECTED"], [2])
        self.assertNotIn("sample", evidence["rows"][2])
        self.assertIn("positive native serverTime", evidence["rows"][2]["reason"])
        self.assertIsNotNone(q)
        await value.close()

    async def test_cancel_and_join_prevents_late_selection(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def endpoint():
            started.set()
            await release.wait()
            return 1000
        clock, value, _ = self.make(fetch=endpoint)
        value.start(clock.sample())
        value.poll()
        await started.wait()
        await value.close()
        release.set()
        await asyncio.sleep(0)
        self.assertEqual(value.state, "CLOSED")
        self.assertIsNone(value.task)
        self.assertIsNone(value.candidate)
        with self.assertRaises(EpochRenewalError):
            value.take()

    async def test_failed_warmup_is_terminal_and_preserves_rejection(self):
        async def endpoint():
            return False
        clock, value, _ = self.make(fetch=endpoint)
        with self.assertRaisesRegex(EpochRenewalError, "WARMUP_FAILED"):
            await self.collect(clock, value)
        self.assertEqual(value.state, "FAILED")
        self.assertEqual(value.warmup["status"], "REJECTED")
        self.assertEqual(value.rows, [])
        await value.close()

    async def test_deadline_and_regression_fail_without_a_candidate(self):
        for regression in (False, True):
            clock, value, _ = self.make()
            value.start(clock.sample())
            clock.at = 50 if regression else 1200
            with self.assertRaises(EpochRenewalError):
                value.poll()
            self.assertEqual(value.state, "FAILED")
            self.assertIsNone(value.candidate)
            await value.close()

    async def test_campaign_proof_tampering_is_detected_after_rehashing(self):
        clock, value, _ = self.make()
        q, evidence = await self.collect(clock, value)
        p = profile()
        cursor = ClockCursor("s", dict(genesis_clock("s", p.local, p.q0, policy()), checkpoint_version=4))
        for kind in ("count", "order", "sample", "expiry"):
            with self.subTest(kind=kind):
                bad = copy.deepcopy(evidence)
                if kind == "count":
                    bad["procedure"]["samples"] += 1
                elif kind == "order":
                    bad["rows"][0]["index"] = True
                elif kind == "sample":
                    row = bad["rows"][0]
                    row["before"]["wall_ns"] += 1
                    row["before"]["monotonic_before_ns"] += 1
                    row["before"]["monotonic_after_ns"] += 1
                else:
                    bad["procedure"]["expires_monotonic_ns"] += 1
                successor = ExchangeEpoch(1, q, campaign_sha256(bad), cursor.active_id)
                with self.assertRaises(ValueError):
                    cursor._campaign(bad, successor)
        await value.close()


class MonitorTests(unittest.TestCase):
    def test_native_lead_selects_acquisition_and_insufficient_margin_drains_without_reanchor(self):
        value = EpochRenewalMonitor(profile().provisional_view())
        bound = limits()
        actions = []
        for at in (100, 300, 400):
            current = observation(at)
            value.observe(current)
            actions.append(value.assess(current, bound, exchange_width_limit_ms=2_000_000)["action"])
        self.assertEqual(actions, ["CONTINUE", "ACQUIRE_CANDIDATE", "DRAIN"])
        self.assertFalse(value.failed)
        count, regimes, previous, original_local = value.count, tuple(value.regimes), value.previous, value.qualification.local
        q = candidate(campaign(450, 470), 10_000)
        successor = ExchangeEpoch(1, q, "ab" * 32, value.qualification.epoch_id)
        view = EpochQualification(original_local, successor, "cd" * 32)
        value.adopt_view(view)
        self.assertEqual((value.count, tuple(value.regimes), value.previous), (count, regimes, previous))
        self.assertIs(value.qualification.local, original_local)
        value.observe(observation(2100))  # after Q0 expiry, with the same local anchor/regimes
        self.assertEqual(value.count, count + 1)

    def test_foreign_local_clock_or_missing_checked_observation_is_terminal(self):
        value = EpochRenewalMonitor(profile().provisional_view())
        value.observe(observation(100))
        with self.assertRaises(ValueError):
            value.assess(observation(101), limits(), exchange_width_limit_ms=2_000_000)
        self.assertTrue(value.failed)
        with self.assertRaises(EpochRenewalError):
            value.adopt_view(value.qualification)

