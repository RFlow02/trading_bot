"""Clean-process import proof and exact legacy re-exports."""
from pathlib import Path
import subprocess
import sys
import unittest

PROBE = '"""Same import contract against an arbitrary checkout; no installed exchanges needed."""\nimport importlib.abc\nimport sys\nfrom pathlib import Path\nimport unittest\n\n\n\nclass DenyVenue(importlib.abc.MetaPathFinder):\n    def find_spec(self, fullname, path=None, target=None):\n        if (fullname == \'ccxt\' or fullname.startswith(\'ccxt.\') or\n            fullname in (\'market_data.market_files.validated_mexc\',\n                         \'market_data.market_files.mexc_client\',\n                         \'market_data.market_files.market_observer\',\n                         \'research.research_files.research_recording\')):\n            raise ImportError(\'UNNECESSARY_VENUE_IMPORT: \' + fullname)\n\nclass ResearchImportContract(unittest.TestCase):\n    def test_pure_hl_path_has_no_mexc_or_ccxt_dependency(self):\n        blocker = DenyVenue()\n        sys.meta_path.insert(0, blocker)\n        try:\n            from research.research_files.hyperliquid_v2_evidence import replay_symbol\n            from research.research_files.hyperliquid_v2_plan import ResearchLimits\n            from pair_selection.selector_files.research_selector_v2 import median_interval\n            from research.research_files.hyperliquid_v2_channels import ResearchChannels\n            from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile\n            from research.run_hyperliquid_v2 import evaluate\n            from research.run_hyperliquid_v2_diagnostics import diagnose\n            self.assertEqual(replay_symbol([], \'@1\', 0, 1000000000, [0])[\'proxy_count\'], 0)\n            self.assertEqual(ResearchLimits().depth_band_bps, 10.)\n            self.assertEqual(median_interval(list(range(30)))[\'status\'], \'CONDITIONAL_IID_BLOCK_MEDIAN_INTERVAL\')\n        finally:\n            sys.meta_path.remove(blocker)\n\n'

class DecouplingTests(unittest.TestCase):
    def test_hyperliquid_pure_path_without_ccxt_or_mexc(self):
        result=subprocess.run([sys.executable,'-B','-s','-c',PROBE+'\nunittest.main(verbosity=2)'],
            cwd=Path(__file__).resolve().parents[2],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_legacy_public_functions_are_exact_reexports(self):
        from common import market_primitives as pure
        from common import observation_samples as samples
        from common.research_encoding import encoded,digest
        from common.canonical_digest import canonical_sha256
        from market_data.market_files import mexc_client,market_observer
        from research.research_files import research_recording
        from recovery.recovery_files import supervised_trial
        for name in ('calculate_depth','find_pre_trade_mid','is_state_fresh','is_state_ready'):
            self.assertIs(getattr(pure,name),getattr(mexc_client,name))
        for name in ('create_observation_buffer','consume_trade_events','record_market_state','build_markout_samples','build_post_fill_move_samples'):
            self.assertIs(getattr(samples,name),getattr(market_observer,name))
        self.assertIs(encoded,research_recording.encoded)
        self.assertIs(digest,research_recording.digest)
        self.assertIs(canonical_sha256,supervised_trial.canonical_sha256)
        self.assertNotEqual(digest({'x':1}),canonical_sha256({'x':1}))
