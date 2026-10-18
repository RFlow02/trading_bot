"""Opt-in discovery enrichment: features, snapshots, declared vetoes and announcements (offline)."""
import copy
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from pair_selection.selector_files import discovery_features as features
from pair_selection.selector_files.discovery_policy import BALANCED, LEGACY, PROBED
from research import run_pair_selection as runner
from research.research_files import listing_announcements
from research.research_tests.test_pair_selection_runner import OfflineValidatedMexc, EXAMPLE, profile

DAY_MS = 86_400_000


class FeatureTests(unittest.TestCase):
    def test_ticks_tags_and_age_are_read_as_published_or_unknown(self):
        market = dict(precision=dict(price=0.01), info=dict(conceptPlates=["Tokenized Stocks", "Innovation"],
                                                            firstOpenTime=10 * DAY_MS))
        self.assertEqual(features.tick_size(market), 0.01)
        self.assertAlmostEqual(features.spread_ticks(dict(bid=100.0, ask=100.05), 0.01), 5.0)
        self.assertEqual(features.concept_plates(market), ["Innovation", "Tokenized Stocks"])
        self.assertEqual(features.venue_listing_age_days(market, 40 * DAY_MS), 30.0)
        for broken in (dict(), dict(precision=dict(price=True)), dict(precision=dict(price=float("inf"))),
                       dict(info=dict(conceptPlates="Tokenized Stocks", firstOpenTime="1"))):
            self.assertIsNone(features.tick_size(broken))
            self.assertIsNone(features.concept_plates(broken))
            self.assertIsNone(features.venue_listing_age_days(broken, 40 * DAY_MS))
        self.assertIsNone(features.venue_listing_age_days(market, 5 * DAY_MS))  # opens in the future: unknown
        self.assertIsNone(features.spread_ticks(dict(bid=2.0, ask=1.0), 0.01))
        self.assertEqual(features.describe(dict(), None, 0)["concept_plates"], "UNKNOWN")

    def test_poisson_tail_is_exact(self):
        self.assertEqual(features.poisson_at_least(0, 0.0), 1.0)
        self.assertEqual(features.poisson_at_least(3, 0.0), 0.0)
        mean = 2.5
        expected = 1 - sum(math.exp(-mean) * mean ** n / math.factorial(n) for n in range(3))
        self.assertAlmostEqual(features.poisson_at_least(3, mean), expected, places=15)
        self.assertGreater(features.poisson_at_least(3, 30.0), 0.999)

    def test_trade_rates_and_feasibility_are_upper_bounds_per_side(self):
        trades = [dict(timestamp=1000 * i, side="sell" if i % 4 == 0 else "buy") for i in range(101)]
        rates = features.trade_rates(trades)
        self.assertEqual(rates["span_seconds"], 100.0)
        self.assertAlmostEqual(rates["bid_rate"], 26 / 100)
        self.assertAlmostEqual(rates["ask_rate"], 75 / 100)
        result = features.post_fill_feasibility(rates, 600, 3)
        self.assertAlmostEqual(result["both"], result["per_side"]["bid"] * result["per_side"]["ask"])
        one_sided = features.trade_rates([dict(timestamp=t, side="buy") for t in (0, 1000, 2000)])
        self.assertEqual(features.post_fill_feasibility(one_sided, 600, 3)["both"], 0.0)
        for broken in ([], [dict(timestamp=1, side="buy")], [dict(timestamp=1, side="buy"), dict(timestamp=1, side="buy")],
                       [dict(timestamp=1, side="x"), dict(timestamp=2, side="buy")], None):
            self.assertIsNone(features.trade_rates(broken))
        self.assertIsNone(features.post_fill_feasibility(None, 600, 3))

    def test_snapshot_medians_need_every_snapshot(self):
        a = dict(X=dict(bid=99.95, ask=100.05, quoteVolume=10.0))
        b = dict(X=dict(bid=99.9, ask=100.1, quoteVolume=30.0))
        c = dict(X=dict(bid=99.97, ask=100.03, quoteVolume=20.0))
        medians = features.snapshot_medians("X", [a, b, c])
        self.assertAlmostEqual(medians["spread_bps_median"], 10.0)
        self.assertEqual(medians["quote_volume_median"], 20.0)
        self.assertIsNone(features.snapshot_medians("X", [a, {}]))


class AnnouncementTests(unittest.TestCase):
    def snapshot(self, entries):
        return json.dumps(dict(schema=listing_announcements.SCHEMA, source="operator review",
                               retrieved_utc="2026-10-18T00:00:00Z", entries=entries)).encode()

    def test_strict_schema(self):
        good = dict(market_id="AUSDT", kind="DELISTING", announced_utc="2026-10-01T00:00:00Z",
                    effective_utc=None, reference="notice")
        listing_announcements.load(self.snapshot([good]))
        for bad in (dict(good, kind="MAYBE"), dict(good, extra=1), dict(good, announced_utc="yesterday"),
                    dict(good, market_id=""), {k: v for k, v in good.items() if k != "reference"}):
            with self.assertRaises(ValueError):
                listing_announcements.load(self.snapshot([bad]))
        with self.assertRaises(ValueError):
            listing_announcements.load(b'{"schema": "OTHER", "source": "x", "retrieved_utc": "2026-10-18T00:00:00Z", "entries": []}')

    def test_veto_only_and_unknown_never_becomes_safe(self):
        audit = [dict(symbol="A/USDT", market_id="AUSDT", reason=None, stage="PRESCREEN_ELIGIBLE",
                      listing_risk=dict(status="UNKNOWN")),
                 dict(symbol="B/USDT", market_id="BUSDT", reason=None, stage="PRESCREEN_ELIGIBLE",
                      listing_risk=dict(status="UNKNOWN"))]
        snapshot, digest = listing_announcements.load(self.snapshot([dict(
            market_id="AUSDT", kind="ST", announced_utc="2026-10-01T00:00:00Z", effective_utc=None, reference="r")]))
        remaining, evidence = listing_announcements.apply({"A/USDT": {}, "B/USDT": {}}, audit, snapshot, digest)
        self.assertEqual(set(remaining), {"B/USDT"})
        self.assertEqual(audit[0]["reason"], "ANNOUNCED_ST")
        self.assertEqual(audit[1]["listing_risk"]["status"], "UNKNOWN")  # no announcement is not safety
        self.assertEqual((evidence["effect"], evidence["announcement_coverage"]), ("VETO_ONLY", "UNKNOWN"))


class EnrichmentRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.exchange = OfflineValidatedMexc()
        for market, base in zip(self.exchange.fixture_markets.values(), ("A", "B", "C", "D")):
            market["base"] = base
            market["info"].update(conceptPlates=["Main"], firstOpenTime=1)
        self.config, self.evidence = runner.load_selector_config(EXAMPLE)

    def args(self, *extra, policy=BALANCED):
        return runner.parser().parse_args(["--selector-config", str(EXAMPLE), "--discovery-policy", policy,
                                           "--live-candidate-count", "2", "--duration-seconds", "4", *extra])

    async def run_case(self, args):
        async def observe(exchange, symbols, diagnostics, **kwargs):
            for s in symbols:
                diagnostics[s] = dict(warmup_status="READY", sample_attempts=kwargs["sample_attempts"],
                                      recorded_samples=kwargs["sample_attempts"])
            return [profile(s) for s in symbols]
        with patch.object(runner, "observe_pair_profiles", AsyncMock(side_effect=observe)):
            return await runner.run_selection(args, self.config, self.evidence, [], exchange=self.exchange)

    async def test_balanced_without_options_is_untouched(self):
        result = await self.run_case(self.args())
        self.assertNotIn("enrichment", result["discovery"])
        self.assertNotIn("listing_announcements", result["discovery"])
        self.assertFalse(any("discovery_features" in r for r in result["prescreen_candidates"]))
        self.assertEqual(self.exchange.calls, ["load_markets", "public_default_symbols", "fetch_tickers", "close"])

    async def test_options_are_refused_outside_discovery_policies(self):
        for extra in (["--prescreen-snapshots", "2"], ["--exclude-concept-plates", "Main"],
                      ["--min-venue-listing-age-days", "3"]):
            with self.assertRaises(ValueError):
                runner.validate_arguments(self.args(*extra, policy=LEGACY))
        for extra in (["--prescreen-snapshots", "6"], ["--snapshot-interval-seconds", "0"],
                      ["--exclude-concept-plates", " Main"], ["--min-venue-listing-age-days", "nan"]):
            with self.assertRaises(ValueError):
                runner.validate_arguments(self.args(*extra))

    async def test_snapshots_set_median_coordinates_and_exclude_unstable(self):
        base = copy.deepcopy(self.exchange.fixture_tickers)
        second, third = copy.deepcopy(base), copy.deepcopy(base)
        second["A/USDT"]["quoteVolume"] = 10.0          # leaves the declared volume filter once: unstable
        for snapshot in (second, third):                # the median spread of C moves, membership kept
            snapshot["C/USDT"].update(bid=99.9, ask=100.1)
        sequence = iter([base, second, third])
        self.exchange.fetch_tickers = AsyncMock(side_effect=lambda: next(sequence))
        with patch("research.research_files.discovery_enrichment.asyncio.sleep", AsyncMock()) as sleep:
            result = await self.run_case(self.args("--prescreen-snapshots", "3", "--snapshot-interval-seconds", "30"))
        self.assertEqual([c.args for c in sleep.await_args_list], [(30.0,), (30.0,)])
        enrichment = result["discovery"]["enrichment"]
        self.assertEqual(enrichment["snapshots"], 3)
        self.assertEqual([r["symbol"] for r in enrichment["excluded"]], ["A/USDT"])
        self.assertEqual(enrichment["excluded"][0]["reason"], "UNSTABLE_ACROSS_SNAPSHOTS")
        allocated = {r["symbol"]: r for r in result["discovery"]["allocation"]["candidates"]}
        self.assertNotIn("A/USDT", allocated)
        self.assertAlmostEqual(allocated["C/USDT"]["spread_bps"], 20.0)  # median of 6, 20, 20 bps
        self.assertAlmostEqual(allocated["D/USDT"]["spread_bps"], 5.0)
        self.assertEqual(result["metadata"]["status"], "COMPLETE", result["metadata"]["errors"])

    async def test_declared_vetoes_and_unknown_tags(self):
        self.exchange.fixture_markets["A/USDT"]["info"]["conceptPlates"] = ["Tokenized Stocks"]
        del self.exchange.fixture_markets["B/USDT"]["info"]["conceptPlates"]
        self.exchange.fixture_markets["C/USDT"]["info"]["firstOpenTime"] = 2**62  # opens after the snapshot
        result = await self.run_case(self.args("--exclude-concept-plates", "Tokenized Stocks",
                                               "--min-venue-listing-age-days", "1"))
        reasons = {r["symbol"]: r["reason"] for r in result["discovery"]["enrichment"]["excluded"]}
        self.assertEqual(reasons, {"A/USDT": "EXCLUDED_CONCEPT_PLATE", "B/USDT": "CONCEPT_PLATES_UNKNOWN",
                                   "C/USDT": "VENUE_LISTING_AGE_UNKNOWN"})
        self.assertEqual(result["live_observation_symbols"], ["D/USDT"])

    async def test_announcement_snapshot_vetoes_through_the_audit(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "announcements.json"
            path.write_text(json.dumps(dict(schema=listing_announcements.SCHEMA, source="operator review",
                retrieved_utc="2026-10-18T00:00:00Z", entries=[dict(market_id="DUSDT", kind="DELISTING",
                announced_utc="2026-10-01T00:00:00Z", effective_utc="2026-11-01T00:00:00Z", reference="n")])))
            result = await self.run_case(self.args("--listing-announcements", str(path)))
        audit = {r["symbol"]: r for r in result["discovery"]["universe_audit"]}
        self.assertEqual(audit["D/USDT"]["reason"], "ANNOUNCED_DELISTING")
        self.assertNotIn("D/USDT", [r["symbol"] for r in result["prescreen_candidates"]])
        self.assertEqual(result["discovery"]["listing_announcements"]["vetoed"], ["D/USDT"])

    async def test_probed_always_records_features(self):
        result = await self.run_case(self.args(policy=PROBED))
        self.assertEqual(result["discovery"]["enrichment"]["snapshots"], 1)
        self.assertTrue(all("discovery_features" in r for r in result["prescreen_candidates"]))


if __name__ == "__main__":
    unittest.main()
