"""Offline CLI integration: real sealed capture and real replay, no venue calls."""
import contextlib,io,json,tempfile,unittest,asyncio
from pathlib import Path
from orchestration.orchestration_tests.hyperliquid_fixture import run_fixture,header
from research.run_hyperliquid_paper import main,run_public
from market_data.market_files.hyperliquid_public import PublicMarketClient


class HyperliquidPaperCLITests(unittest.TestCase):
    def test_cli_inspect_and_exact_replay(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);run_fixture(root/'original')
            with contextlib.redirect_stdout(io.StringIO()) as output:
                main(['inspect','--capture',str(root/'original/capture')])
            self.assertGreater(json.loads(output.getvalue())['verified_records'],100)
            with contextlib.redirect_stdout(io.StringIO()) as output:
                main(['replay','--capture',str(root/'original/capture'),'--output',str(root/'replay')])
            self.assertEqual(json.loads(output.getvalue())['status'],'EXACT_REPLAY')

    def test_insufficient_duration_fails_before_network_or_output(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);config=root/'config.json';config.write_text(json.dumps(header()['config']))
            with self.assertRaises(ValueError):asyncio.run(run_public(config,root/'unused',2))
            self.assertFalse((root/'unused').exists())

    def test_testnet_is_not_a_fallback(self):
        with self.assertRaises(ValueError):PublicMarketClient('testnet')
