import tempfile,unittest
from pathlib import Path
from orchestration.orchestration_tests.hyperliquid_fixture import run_fixture


class HyperliquidCampaignTests(unittest.TestCase):
    def test_selector_to_two_disjoint_native_paper_sessions(self):
        with tempfile.TemporaryDirectory() as d:
            report=run_fixture(d)
            # At the receive-causal cutoff @107 has a different replenishment
            # ratio; native quantitative ranking is not alphabetical tie-breaking.
            self.assertEqual(report['selection']['ranking'],['@107','@1'])
            self.assertEqual(len(report['pairs']),2)
            self.assertGreater(report['counts'].get('simulated_fill_events',0),0)
            self.assertEqual(report['portfolio']['budgets']['allocations'],{'@1':'1000.00','@107':'1000.00'})
            self.assertTrue(all(p['reconciliation']['status']=='RECONCILED' for p in report['pairs'].values()))
            self.assertFalse(report['v2_operational'])

    def test_selector_pass_without_authorization_starts_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            report=run_fixture(d,False)
            self.assertTrue(report['selection']['ranking'])
            self.assertEqual(report['pairs'],{})
            self.assertEqual(report['status'],'NO_ADMITTED_PAIRS')
