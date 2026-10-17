"""The live research source's wiring, offline: the pair-selection run feeds the activity recorder and the
selection keeps the selector's results; skipped observer samples count as unquotable. No network."""
from collections import Counter
import json
import unittest
from unittest.mock import patch

from orchestration.activity import ActivityLimits
from orchestration.evaluation import LiveResearchSource, synthetic_profile
from orchestration.orchestration_tests import test_e2e as e2e
from pair_selection.selector_files.pair_selector import select_pairs


class FakeExchange:
    def __init__(self, config):
        pass

    async def load_markets(self):
        return {"ETH/USDT": e2e.ETH_MARKET}

    async def close(self):
        pass


class LiveSourceTests(unittest.TestCase):
    def test_hook_skips_and_results(self):
        spec = e2e.spec(e2e.ETH_USDT, spread=3.0, depth=5000.0)
        results = select_pairs([synthetic_profile(spec)], e2e.SELECTOR)

        async def fake_run(args, config, evidence, cli, *, on_market_state=None):
            for state in spec["activity_states"]:
                on_market_state(state)
            from dataclasses import asdict
            return dict(live_observation_symbols=["ETH/USDT"], metadata=dict(status="COMPLETE"),
                        observation_diagnostics={"ETH/USDT": dict(sample_attempts=len(spec["activity_states"]) + 4)},
                        selector_results=[asdict(r) for r in results])
        source = LiveResearchSource(args=None, selector_config=e2e.SELECTOR, config_evidence={}, limits=e2e.LIMITS,
                                    ttl_ms=1000)
        with patch("research.run_pair_selection.run_selection", fake_run), \
                patch("market_data.market_files.validated_mexc.ValidatedMexc", FakeExchange):
            observed = source.observe(5000, 1000)
        self.assertEqual(observed["activity"]["ETH/USDT"]["samples"], len(spec["activity_states"]) + 4)
        self.assertEqual(observed["activity"]["ETH/USDT"]["skipped"], 4)
        self.assertEqual(observed["selection"]["results"][0]["rank"], 1)
        self.assertEqual(observed["selection"]["quality_status"], "COMPLETE")
        self.assertEqual(observed["metadata"]["ETH/USDT"]["id"], "ETHUSDT")


class DiscoveryTests(unittest.TestCase):
    def test_standard_runner_collects_orchestration_tests_once(self):
        import run_tests
        loader = unittest.TestLoader()

        def ids(suite):
            for item in suite:
                if isinstance(item, unittest.TestSuite):
                    yield from ids(item)
                else:
                    yield item.id()
        collected = Counter(i for i in ids(run_tests.load_tests(loader, None, None))
                            if i.startswith("orchestration.orchestration_tests."))
        self.assertTrue(collected)
        self.assertTrue(all(count == 1 for count in collected.values()), [k for k, v in collected.items() if v > 1])


if __name__ == "__main__":
    unittest.main()
