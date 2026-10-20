import copy
import unittest
from market_data.market_tests.test_hyperliquid_spot import META
from pair_selection.selector_files.hyperliquid_discovery import UniversePolicy, discover


def universe():
    return [copy.deepcopy(META), [dict(coin=p['name'], midPx='10', dayNtlVlm='100000') for p in META['universe']]]


class HyperliquidDiscoveryTests(unittest.TestCase):
    def test_sparse_identity_and_no_implicit_qualification(self):
        report = discover(universe(), UniversePolicy(), known_at_ms=1000)
        self.assertEqual(len(report['candidates']), 3)
        hype = next(r for r in report['universe'] if r['coin'] == '@107')
        self.assertEqual(hype['instrument']['pair_index'], 107)
        self.assertEqual(hype['admission'], 'NOT_QUALIFIED')

    def test_empty_incomplete_inactive_and_budget(self):
        self.assertEqual(discover([dict(tokens=[], universe=[]), []], UniversePolicy(), known_at_ms=1)['candidates'], [])
        data = universe();data[0]['universe'][0]['active'] = False
        data[1] = data[1][1:]
        r = discover(data, UniversePolicy(max_candidates=1), known_at_ms=1)
        self.assertEqual(len(r['candidates']), 1)
        self.assertIn('ASSET_CONTEXT_MISSING', r['universe'][0]['reasons'])

    def test_ambiguous_global_identity_is_refused(self):
        for kind in ('context', 'token'):
            data = universe()
            if kind == 'context':data[1].append(data[1][0])
            else:data[0]['tokens'].append(data[0]['tokens'][0])
            with self.assertRaises(ValueError):discover(data, UniversePolicy(), known_at_ms=1)

    def test_duplicate_pair_is_excluded_not_repaired(self):
        data = universe();data[0]['universe'].append(data[0]['universe'][0])
        r = discover(data, UniversePolicy(), known_at_ms=1)
        self.assertNotIn('PURR/USDC', r['candidates'])

    def test_context_order_does_not_change_selection(self):
        data = universe();a = discover(data, UniversePolicy(), known_at_ms=1)
        data[1].reverse();b = discover(data, UniversePolicy(), known_at_ms=1)
        self.assertEqual(a['candidates'], b['candidates'])
