"""Same-snapshot paired coverage models; reuse validated toVersion maintenance."""

from copy import deepcopy
import math

from research.mexc_book_instrumentation import freeze_snapshot, range_relation
from research.mexc_book_patch import PatchedInstrumentedMexc


def ratio(numerator, denominator):
    return numerator/denominator if denominator else None


def native_relation(start, tail, previous_tail):
    relation, gap = range_relation(start, tail, previous_tail)
    return {'MISSING_VERSION_FIELDS': 'UNKNOWN', 'INVALID_RANGE': 'UNKNOWN',
            'BACKWARDS_OR_STALE': 'BACKWARDS'}.get(relation, relation), gap


def structural_state(book):
    ladders = {side: list(book[side]) for side in ('bids', 'asks')}
    finite_positive = all(len(level) >= 2 and all(type(value) in (int, float) and math.isfinite(value) and value > 0
                         for value in level[:2]) for levels in ladders.values() for level in levels)
    bids_sorted = all(a[0] > b[0] for a, b in zip(ladders['bids'], ladders['bids'][1:]))
    asks_sorted = all(a[0] < b[0] for a, b in zip(ladders['asks'], ladders['asks'][1:]))
    bid = ladders['bids'][0][0] if ladders['bids'] else None
    ask = ladders['asks'][0][0] if ladders['asks'] else None
    return dict(best_bid=bid, best_ask=ask, bids_sorted=bids_sorted, asks_sorted=asks_sorted,
                empty_bid=not ladders['bids'], empty_ask=not ladders['asks'], finite_positive=finite_positive,
                crossed=bid >= ask if bid is not None and ask is not None else None,
                valid=bool(bid is not None and ask is not None and finite_positive and bids_sorted and asks_sorted and bid < ask))


def frozen_bands(snapshot, shallow_depth, percent=.5):
    if type(shallow_depth) is not int or shallow_depth < 1 or not structural_state(snapshot)['valid']:
        raise ValueError('positive shallow depth and structurally valid seed required')
    if not math.isfinite(percent) or not 0 < percent < 100:
        raise ValueError('band percent must be finite and between 0 and 100')
    midpoint = (snapshot['bids'][0][0]+snapshot['asks'][0][0])/2
    low, high = midpoint*(1-percent/100), midpoint*(1+percent/100)
    boundaries = dict(bids=snapshot['bids'][:shallow_depth][-1][0], asks=snapshot['asks'][:shallow_depth][-1][0])
    return dict(midpoint=midpoint, full_lower=low, full_upper=high,
                bids=dict(inner_lower=max(low, boundaries['bids']), inner_upper=midpoint,
                          outer_lower=low, outer_upper=min(midpoint, boundaries['bids']),
                          outer_empty=boundaries['bids'] <= low, shallow_worst_price=boundaries['bids']),
                asks=dict(inner_lower=midpoint, inner_upper=min(high, boundaries['asks']),
                          outer_lower=max(midpoint, boundaries['asks']), outer_upper=high,
                          outer_empty=boundaries['asks'] >= high, shallow_worst_price=boundaries['asks']))


def in_region(price, side, region, bands):
    bound = bands[side]
    if region == 'full':
        return bands['full_lower'] <= price <= bands['full_upper']
    if region == 'inner':
        return bound['inner_lower'] <= price <= bound['inner_upper']
    if region != 'outer':
        raise ValueError('unknown price region')
    if bound['outer_empty']:
        return False
    return (bound['outer_lower'] <= price < bound['outer_upper'] if side == 'bids'
            else bound['outer_lower'] < price <= bound['outer_upper'])


def region_levels(book, side, region, bands):
    return {level[0]: level[1] for level in book[side] if in_region(level[0], side, region, bands)}


def region_metrics(shallow, deep):
    shared = shallow.keys() & deep.keys()
    return dict(shallow_count=len(shallow), deep_count=len(deep),
                level_difference_count=len(shallow.keys() ^ deep.keys()),
                quantity_mismatch_count=sum(shallow[price] != deep[price] for price in shared),
                level_coverage_ratio=ratio(len(shared), len(deep)),
                notional_ratio=ratio(sum(p*q for p, q in shallow.items()), sum(p*q for p, q in deep.items())),
                missing_deep_count=len(deep.keys()-shallow.keys()), extra_shallow_count=len(shallow.keys()-deep.keys()))


COVERAGE_COLUMNS = ('seconds', 'phase', 'local_version',
    'inner_bid_level_difference_count', 'inner_bid_quantity_mismatch_count', 'inner_bid_notional_ratio',
    'inner_ask_level_difference_count', 'inner_ask_quantity_mismatch_count', 'inner_ask_notional_ratio',
    'outer_bid_shallow_count', 'outer_bid_deep_count', 'outer_bid_level_coverage_ratio', 'outer_bid_notional_ratio', 'outer_bid_missing_deep_count',
    'outer_ask_shallow_count', 'outer_ask_deep_count', 'outer_ask_level_coverage_ratio', 'outer_ask_notional_ratio', 'outer_ask_missing_deep_count',
    'shallow_best_bid', 'shallow_best_ask', 'shallow_crossed', 'shallow_structurally_valid',
    'deep_best_bid', 'deep_best_ask', 'deep_crossed', 'deep_structurally_valid',
    'shallow_bids_sorted', 'shallow_asks_sorted', 'shallow_empty_bid', 'shallow_empty_ask', 'shallow_finite_positive',
    'deep_bids_sorted', 'deep_asks_sorted', 'deep_empty_bid', 'deep_empty_ask', 'deep_finite_positive',
    'bid_prices_above_initial_midpoint_count', 'ask_prices_below_initial_midpoint_count')


def delta_prices(delta, side):
    result = {}
    for level in delta.get(side, []):
        if isinstance(level, dict):
            price = level.get('price', level.get('p'))
            quantity = level.get('quantity', level.get('v'))
        else:
            price, quantity = level[:2]
        result[float(price)] = float(quantity)
    return result


def crossing_intervals(observations, arm, ended_seconds):
    first, last, intervals = None, None, []
    for row in observations:
        crossed, stamp = row[arm+'_crossed'], row['seconds']
        if crossed:
            first = stamp if first is None else first
            last = stamp
        elif first is not None:
            intervals.append(dict(first_observed_seconds=first, last_observed_seconds=last,
                                  end_seconds=stamp, observed_span_seconds=stamp-first, right_censored=crossed is None))
            first = last = None
    if first is not None:
        intervals.append(dict(first_observed_seconds=first, last_observed_seconds=last,
                              end_seconds=ended_seconds, observed_span_seconds=max(0, ended_seconds-first), right_censored=True))
    return intervals


class PairedCoverageBook:
    def __init__(self, snapshot, shallow_depth, *, band_percent=.5, thresholds=(.5, .9, .95, .99), processor=None):
        self.seed = freeze_snapshot(snapshot)
        if type(self.seed['nonce']) is not int or self.seed['nonce'] < 0:
            raise ValueError('initial snapshot must have an integer nonce')
        self.bands = frozen_bands(self.seed, shallow_depth, band_percent)
        self.processor = processor or PatchedInstrumentedMexc()
        shallow_seed = deepcopy(self.seed)
        for side in ('bids', 'asks'):
            shallow_seed[side] = shallow_seed[side][:shallow_depth]
        self.shallow = self.processor.order_book(shallow_seed)
        self.deep = self.processor.order_book(deepcopy(self.seed))
        self.thresholds = tuple(thresholds)
        self.observations = []
        self.coverage_changes = []
        self.first_hits = {side: {} for side in ('bids', 'asks')}
        self.initial_missing = {side: set(region_levels(self.deep, side, 'outer', self.bands)) for side in ('bids', 'asks')}
        self.untouched_initial_missing = deepcopy(self.initial_missing)
        self.revealed_initial_missing = {side: set() for side in ('bids', 'asks')}
        self.deleted_initial_missing = {side: set() for side in ('bids', 'asks')}
        self.nonce_divergence = False
        self.observe(0, 'SEED')

    def apply(self, delta):
        a = self.processor._apply_delta_impl(self.shallow, delta)
        b = self.processor._apply_delta_impl(self.deep, delta)
        self.nonce_divergence |= a != b or self.shallow.get('nonce') != self.deep.get('nonce')
        if a and b:
            for side in ('bids', 'asks'):
                for price, quantity in delta_prices(delta, side).items():
                    if price in self.untouched_initial_missing[side]:
                        (self.deleted_initial_missing if quantity == 0 else self.revealed_initial_missing)[side].add(price)
                        self.untouched_initial_missing[side].remove(price)
        return bool(a and b)

    def observe(self, seconds, phase='LIVE'):
        row = dict(seconds=seconds, phase=phase, local_version=self.deep.get('nonce'))
        for side, label in (('bids', 'bid'), ('asks', 'ask')):
            for region in ('inner', 'outer'):
                result = region_metrics(region_levels(self.shallow, side, region, self.bands), region_levels(self.deep, side, region, self.bands))
                keys = ('level_difference_count', 'quantity_mismatch_count', 'notional_ratio') if region == 'inner' else (
                    'shallow_count', 'deep_count', 'level_coverage_ratio', 'notional_ratio', 'missing_deep_count')
                row.update({f'{region}_{label}_{key}': result[key] for key in keys})
                if region == 'outer':
                    previous = self.observations[-1] if self.observations else None
                    signature = tuple(row[f'outer_{label}_{key}'] for key in keys if key != 'notional_ratio')
                    if previous is None or signature != tuple(previous[f'outer_{label}_{key}'] for key in keys if key != 'notional_ratio'):
                        self.coverage_changes.append(dict(seconds=seconds, side=side, shallow_count=result['shallow_count'],
                            deep_count=result['deep_count'], coverage_ratio=result['level_coverage_ratio'], missing_deep_count=result['missing_deep_count']))
                    value = result['level_coverage_ratio']
                    for threshold in self.thresholds:
                        if self.initial_missing[side] and value is not None and value >= threshold:
                            self.first_hits[side].setdefault(str(threshold), seconds)
        for arm in ('shallow', 'deep'):
            state = structural_state(getattr(self, arm))
            row.update({arm+'_'+key: state[key] for key in ('best_bid', 'best_ask', 'crossed', 'bids_sorted', 'asks_sorted', 'empty_bid', 'empty_ask', 'finite_positive')})
            row[arm+'_structurally_valid'] = state['valid']
        row['bid_prices_above_initial_midpoint_count'] = sum(self.bands['midpoint'] < level[0] <= self.bands['full_upper'] for level in self.deep['bids'])
        row['ask_prices_below_initial_midpoint_count'] = sum(self.bands['full_lower'] <= level[0] < self.bands['midpoint'] for level in self.deep['asks'])
        self.observations.append(row)
        return row

    def summary(self, ended_seconds):
        initial, final = self.observations[0], self.observations[-1]
        time_to = {}
        for side in ('bids', 'asks'):
            time_to[side] = {str(threshold): dict(seconds=self.first_hits[side].get(str(threshold)),
                right_censored=str(threshold) not in self.first_hits[side] and bool(self.initial_missing[side]),
                applicable=bool(self.initial_missing[side]), observation_end_seconds=ended_seconds) for threshold in self.thresholds}
        return dict(initial=initial, final=final, observation_count=len(self.observations), nonce_divergence=self.nonce_divergence,
            inner_correctness_divergence=any(row[f'inner_{side}_{key}'] for row in self.observations for side in ('bid', 'ask')
                for key in ('level_difference_count', 'quantity_mismatch_count')),
            structural_error_observations={arm: sum(not row[arm+'_structurally_valid'] for row in self.observations) for arm in ('shallow', 'deep')},
            crossing_intervals={arm: crossing_intervals(self.observations, arm, ended_seconds) for arm in ('shallow', 'deep')},
            initial_missing_outer_count={side: len(values) for side, values in self.initial_missing.items()},
            untouched_initial_missing_count={side: len(values) for side, values in self.untouched_initial_missing.items()},
            revealed_initial_missing_count={side: len(values) for side, values in self.revealed_initial_missing.items()},
            deleted_initial_missing_count={side: len(values) for side, values in self.deleted_initial_missing.items()},
            time_to_level_coverage=time_to)

    def compact_observations(self):
        return [[row[key] for key in COVERAGE_COLUMNS] for row in self.observations]
