import tempfile,unittest
from pathlib import Path
from orchestration.orchestration_tests.hyperliquid_fixture import run_fixture
from replay.replay_files.hyperliquid_campaign_replay import replay_campaign


class HyperliquidCampaignReplayTests(unittest.TestCase):
    def test_same_inputs_replay_selection_orders_risk_fills_and_pnl_exactly(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);original=run_fixture(root/'original')
            replay=replay_campaign(root/'original/capture',root/'replay')
            self.assertEqual(replay['status'],'EXACT_REPLAY')
            self.assertEqual(replay['report'],original)
            with self.assertRaises(ValueError):replay_campaign(root/'original/capture',root/'replay')

    def test_fill_queue_sensitivity_is_explicit_counterfactual(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);run_fixture(root/'original')
            replay=replay_campaign(root/'original/capture',root/'stress',queue_multiplier=2)
            self.assertEqual(replay['status'],'COUNTERFACTUAL')
            self.assertTrue(replay['configuration_changed'])
            self.assertTrue(all(p['fill_model']['queue_multiplier']==2 for p in replay['report']['pairs'].values()))
