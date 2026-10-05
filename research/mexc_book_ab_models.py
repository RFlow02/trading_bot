"""Same-input diagnostic replay of a single bootstrap; no historical execution."""

from copy import deepcopy

from research.mexc_book_instrumentation import StockInstrumentedMexc, freeze_snapshot
from research.mexc_book_patch import PatchedInstrumentedMexc


def level_differences(left, right):
    differences = []
    for side in ('bids', 'asks'):
        a, b = dict(left[side]), dict(right[side])
        for price in sorted(a.keys() | b.keys(), reverse=side == 'bids'):
            if a.get(price) != b.get(price):
                differences.append(dict(side=side, price=price, left_quantity=a.get(price), right_quantity=b.get(price)))
    return differences


def replay_bootstrap(snapshot, cached_deltas, arm):
    if arm not in ('stock', 'patched'):
        raise ValueError('unknown arm')
    cls = StockInstrumentedMexc if arm == 'stock' else PatchedInstrumentedMexc
    exchange = cls()
    maintained = exchange.order_book(deepcopy(snapshot))
    index = exchange.get_cache_index(maintained, cached_deltas)
    if index < 0:
        return dict(available=False, selected_index=index, book=None)
    exchange.handle_deltas(maintained, cached_deltas[index:])
    return dict(available=True, selected_index=index, book=freeze_snapshot(maintained))


def analyze_bootstrap(attempt, arm):
    stock = replay_bootstrap(attempt['snapshot'], attempt['buffered_deltas'], 'stock')
    patched = replay_bootstrap(attempt['snapshot'], attempt['buffered_deltas'], 'patched')
    actual = attempt.get('actual_post_splice')
    if not stock['available'] or not patched['available']:
        return dict(model_available=False, stock_selected_index=stock['selected_index'],
                    patched_selected_index=patched['selected_index'], causal_opportunity=False,
                    actual_matches_own_arm=None, actual_differs_from_patched=None, stock_vs_patched_differences=[])
    differences = level_differences(stock['book'], patched['book'])
    for difference in differences:
        initial = dict(attempt['snapshot'][difference['side']])
        difference['initial_quantity'] = initial.get(difference['price'])
        difference['existed_in_initial_snapshot'] = difference['price'] in initial
    own = stock if arm == 'stock' else patched
    actual_matches = (not level_differences(actual, own['book']) and actual['nonce'] == own['book']['nonce']) if actual else None
    straddles = sum(row['snapshot_relation'] == 'STRADDLES_SNAPSHOT' for row in attempt['buffered_ranges'])
    return dict(model_available=True, stock_selected_index=stock['selected_index'],
                patched_selected_index=patched['selected_index'], straddling_push_count=straddles,
                stock_result_nonce=stock['book']['nonce'], patched_result_nonce=patched['book']['nonce'],
                stock_vs_patched_difference_count=len(differences), stock_vs_patched_differences=differences,
                causal_opportunity=bool(straddles and differences), actual_matches_own_arm=actual_matches,
                actual_differs_from_patched=bool(level_differences(actual, patched['book'])) if actual else None)
