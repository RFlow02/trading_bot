import asyncio
from copy import deepcopy

import pytest

from research.compare_mexc_book_bootstrap_ab import compare_campaigns
from research.mexc_book_ab_analysis import aggregate_campaign
from research.research_tests.test_mexc_book_bootstrap_campaign import FakeStock, FakePatched, tiny_config
from research.run_mexc_book_bootstrap_ab import run_campaign


def campaigns(count=3):
    config = tiny_config()
    config['bootstraps'] = count
    stock = asyncio.run(run_campaign('stock', config, factory=lambda *_: FakeStock()))
    patched = asyncio.run(run_campaign('patched', config, factory=lambda *_: FakePatched()))
    return stock, patched


def test_comparison_supports_repeated_contiguous_same_input_splice_reduction():
    stock, patched = campaigns()
    originals = deepcopy((stock, patched))
    result = compare_campaigns(stock, patched)
    assert result['final_statement'].endswith('HYPOTHESIS SUPPORTED')
    assert all(result['causal_assessment']['frozen_checks'].values())
    assert result['causal_assessment']['relative_attributed_defect_reduction'] == 1
    assert result['causal_assessment']['midstream_gap'].startswith('NO MIDSTREAM GAP')
    assert stock == originals[0] and patched == originals[1]


def test_comparison_does_not_upgrade_temporal_ws_only_to_phantom():
    result = compare_campaigns(*campaigns())
    examples = result['strongest_retained_cancellation_examples']
    assert examples and all(row['label'] == 'BOOTSTRAP_RETAINED_CANCELLED_LEVEL' for row in examples)
    assert all(row['price'] == 99.99 and row['left_quantity'] == 5 and row['right_quantity'] is None for row in examples)
    assert all(row['omitted_range'] == dict(from_version='1010', to_version='1016') for row in examples)
    assert result['arms']['stock']['time_to_clean_book_seconds'] is None
    assert result['arms']['patched']['time_to_clean_book_seconds'] is None


def test_comparison_requires_predeclared_minimum_causal_opportunities():
    result = compare_campaigns(*campaigns(2))
    assert result['final_statement'].endswith('INCONCLUSIVE')
    assert not result['causal_assessment']['frozen_checks']['repeated_contiguous_stock_defects']
    assert not result['causal_assessment']['frozen_checks']['analogous_contiguous_patched_opportunities']


def test_comparison_preserves_incomplete_campaign_as_inconclusive():
    stock, patched = campaigns()
    patched['status'] = 'INTERRUPTED'
    patched['trials'].pop()
    patched['summary'] = aggregate_campaign(patched['trials'])
    result = compare_campaigns(stock, patched)
    assert result['final_statement'].endswith('INCONCLUSIVE')
    assert not result['causal_assessment']['frozen_checks']['campaigns_complete']


def test_comparison_rejects_configuration_and_environment_mismatch():
    stock, patched = campaigns()
    changed = deepcopy(patched)
    changed['configuration']['rest_limit'] = 500
    with pytest.raises(ValueError, match='different configuration'):
        compare_campaigns(stock, changed)
    changed = deepcopy(patched)
    changed['environment']['ccxt_version'] = 'different'
    with pytest.raises(ValueError, match='different configuration/environment'):
        compare_campaigns(stock, changed)


def test_comparison_rejects_changed_configuration_hash_and_forged_summary():
    stock, patched = campaigns()
    changed = deepcopy(stock)
    changed['configuration_sha256'] = '0'*64
    with pytest.raises(ValueError, match='configuration hash'):
        compare_campaigns(changed, patched)
    changed = deepcopy(stock)
    changed['summary']['attributable_bootstrap_defect_trial_count'] = 0
    with pytest.raises(ValueError, match='campaign summary'):
        compare_campaigns(changed, patched)


def test_comparison_rejects_trial_metrics_not_backed_by_bootstrap_replay():
    stock, patched = campaigns()
    stock['trials'][0]['metrics']['attributable_bootstrap_defect'] = False
    with pytest.raises(ValueError, match='trial metrics'):
        compare_campaigns(stock, patched)


def test_comparison_rejects_fabricated_native_continuity_and_wrong_nonce():
    stock, patched = campaigns()
    changed = deepcopy(stock)
    changed['trials'][0]['version_frames'][1][4] = 9999
    with pytest.raises(ValueError, match='native version evidence'):
        compare_campaigns(changed, patched)
    changed = deepcopy(patched)
    changed['trials'][0]['version_applications'][0][2] = 1017
    with pytest.raises(ValueError, match='local nonce'):
        compare_campaigns(stock, changed)


def test_comparison_rejects_missing_success_sample_or_changed_rest_limit():
    stock, patched = campaigns()
    changed = deepcopy(stock)
    changed['trials'][0]['samples'].pop()
    with pytest.raises(ValueError, match='missing/changed samples'):
        compare_campaigns(changed, patched)
    changed = deepcopy(patched)
    changed['trials'][0]['samples'][0]['requested_rest_limit'] = 500
    with pytest.raises(ValueError, match='REST limit'):
        compare_campaigns(stock, changed)


def test_supported_splice_does_not_resolve_residual_depth_divergence():
    class ResidualPatched(FakePatched):
        async def fetch_order_book(self, symbol, limit):
            result = await super().fetch_order_book(symbol, limit)
            for side in ('bids', 'asks'):
                result[side] = [[price, quantity/2] for price, quantity in result[side]]
            return result
    stock, original_patched = campaigns()
    patched = asyncio.run(run_campaign('patched', original_patched['configuration'], factory=lambda *_: ResidualPatched()))
    result = compare_campaigns(stock, patched)
    assert result['final_statement'].endswith('HYPOTHESIS SUPPORTED')
    assert result['arms']['patched']['persistent_divergence_trial_count'] == 3
    assert result['causal_assessment']['residual_depth_cause'] == 'CAUSE REMAINS UNRESOLVED'
    assert 'Initial same-input splice behavior' in result['causal_assessment']['scope']
