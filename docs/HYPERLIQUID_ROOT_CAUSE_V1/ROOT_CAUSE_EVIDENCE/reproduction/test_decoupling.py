"""Same import contract against an arbitrary checkout; no installed exchanges needed."""
import importlib.abc
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(sys.argv.pop(1)).resolve()))

class DenyVenue(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if (fullname == 'ccxt' or fullname.startswith('ccxt.') or
            fullname in ('market_data.market_files.validated_mexc',
                         'market_data.market_files.mexc_client',
                         'market_data.market_files.market_observer',
                         'research.research_files.research_recording')):
            raise ImportError('UNNECESSARY_VENUE_IMPORT: ' + fullname)

class ResearchImportContract(unittest.TestCase):
    def test_pure_hl_path_has_no_mexc_or_ccxt_dependency(self):
        blocker = DenyVenue()
        sys.meta_path.insert(0, blocker)
        try:
            from research.research_files.hyperliquid_v2_evidence import replay_symbol
            from research.research_files.hyperliquid_v2_plan import ResearchLimits
            from pair_selection.selector_files.research_selector_v2 import median_interval
            from research.research_files.hyperliquid_v2_channels import ResearchChannels
            from pair_selection.selector_files.hyperliquid_v2_selection import qualification_profile
            from research.run_hyperliquid_v2 import evaluate
            from research.run_hyperliquid_v2_diagnostics import diagnose
            self.assertEqual(replay_symbol([], '@1', 0, 1000000000, [0])['proxy_count'], 0)
            self.assertEqual(ResearchLimits().depth_band_bps, 10.)
            self.assertEqual(median_interval(list(range(30)))['status'], 'CONDITIONAL_IID_BLOCK_MEDIAN_INTERVAL')
        finally:
            sys.meta_path.remove(blocker)

if __name__ == '__main__':
    unittest.main(verbosity=2)
