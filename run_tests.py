"""Run deterministic function-style and unittest tests; live scripts are opt-in.

Usage from the project root: python -B run_tests.py
Parallel isolated runner over the same collection: python -B -s -m tools.run_suite FULL
Run a live script explicitly with python -B -m <its dotted module name>.
"""

import importlib
import inspect
from pathlib import Path
import unittest

LIVE_TEST_FILES = {
    "test_ccxt_stream.py",
    "test_multi_stream.py",
    "test_live_observer.py",
    "test_live_multi_profile.py",
    "test_live_market_universe.py",
}

TEST_FOLDERS = (
    "market_data/market_tests", "pair_selection/selector_tests", "quote_engine/quote_tests",
    "research/research_tests", "replay/replay_tests", "oms/oms_tests", "paper_execution/paper_tests",
    "accounting/accounting_tests", "integration/integration_tests", "risk/risk_tests",
    "recovery/recovery_tests", "orchestration/orchestration_tests", "tools/tools_tests", "venue/venue_tests",
)


def test_module_names(root=None):
    """Every collected test module, in collection order."""
    root = Path(__file__).resolve().parent if root is None else Path(root)
    for folder in TEST_FOLDERS:
        for path in sorted((root / folder).glob("*test*.py")):
            if path.name in LIVE_TEST_FILES:
                continue
            yield ".".join(path.relative_to(root).with_suffix("").parts)


def module_suite(loader, module_name):
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromName(module_name))
    module = importlib.import_module(module_name)
    # Existing TestCase wrappers already invoke their module's functions.
    if any(
        inspect.isclass(value) and issubclass(value, unittest.TestCase)
        for value in vars(module).values()
    ):
        return suite
    for name, function in vars(module).items():
        if (
            name.startswith("test_")
            and inspect.isfunction(function)
            and function.__module__ == module_name
        ):
            suite.addTest(unittest.FunctionTestCase(function))
    return suite


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for module_name in test_module_names():
        suite.addTests(module_suite(loader, module_name))
    return suite


if __name__ == "__main__":
    unittest.main(verbosity=2)
