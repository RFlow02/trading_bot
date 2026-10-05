"""Version bracketing without inventing intermediate aggregated-push states."""

from collections import Counter
from research.mexc_book_coverage_models import (
    PairedCoverageBook, delta_prices, in_region, ratio, structural_state,
)

KINDS = ('WS_ONLY', 'REST_ONLY', 'QUANTITY_MISMATCH', 'MATERIAL_QUANTITY_MISMATCH')
LABELS = ('EXPLAINED_BY_STRADDLE_PUSH', 'UNEXPLAINED', 'UNALIGNED')


def quantity_agrees(model_quantity, rest_quantity, tolerance):
    if model_quantity is None or rest_quantity is None:
        return False
    if rest_quantity == 0:
        return model_quantity == 0
    return abs(model_quantity-rest_quantity)/abs(rest_quantity) <= tolerance


def find_bracket(seed_nonce, events, reference_nonce, completed_ns, timeout_seconds):
    result = dict(aligned=False, reason=None, pre_version=seed_nonce, pre_event_indices=[], next_event_index=None,
                  straddles=False, alignment_kind='UNALIGNED', deadline_monotonic_ns=completed_ns+int(timeout_seconds*1e9))
    if type(reference_nonce) is not int or reference_nonce < seed_nonce:
        result['reason'] = 'REFERENCE_OLDER_THAN_SEED_OR_UNKNOWN_NONCE'
        return result
    previous = seed_nonce
    for index, event in enumerate(events):
        if event['received_monotonic_ns'] > result['deadline_monotonic_ns']:
            break
        start, tail = event['from_version'], event['to_version']
        if start is None or tail is None or start > tail:
            result['reason'] = 'UNKNOWN_NATIVE_RANGE'
            return result
        if tail <= seed_nonce:
            continue
        if tail <= reference_nonce:
            if start <= previous and previous != seed_nonce:
                result['reason'] = 'OVERLAP_BEFORE_REFERENCE'
                return result
            if start > previous+1:
                result['reason'] = 'GAP_BEFORE_REFERENCE'
                return result
            result['pre_event_indices'].append(index)
            previous = tail
            result['pre_version'] = previous
            continue
        result['next_event_index'] = index
        if start > previous+1:
            result['reason'] = 'GAP_AROUND_REFERENCE'
            return result
        # Overlapping ranges after the seed are not a valid unique bracket.
        if start <= previous and previous != seed_nonce:
            result['reason'] = 'OVERLAP_AROUND_REFERENCE'
            return result
        result['straddles'] = start <= reference_nonce < tail
        result['aligned'] = result['straddles'] or reference_nonce == previous
        result['alignment_kind'] = 'STRADDLE' if result['straddles'] else 'EXACT_BOUNDARY' if result['aligned'] else 'UNALIGNED'
        result['reason'] = None if result['aligned'] else 'NO_SURROUNDING_RANGE'
        return result
    result['reason'] = 'NO_NEXT_PUSH_WITHIN_TIMEOUT'
    return result


def reconstruct_pre(seed, events, bracket, config, processor=None):
    if not bracket['aligned']:
        return None
    pair = PairedCoverageBook(seed, config['shallow_depth'], band_percent=config['depth_band_percent'],
                              thresholds=config['coverage_thresholds'], processor=processor)
    for index in bracket['pre_event_indices']:
        pair.apply(events[index]['delta'])
    if pair.deep.get('nonce') != bracket['pre_version']:
        raise ValueError('PRE_STATE version does not match complete push replay')
    return pair


def _comparison_side(model, rest, side, bands, touched, aligned, straddles, reference_mid, config):
    counts = {label: Counter({kind: 0 for kind in KINDS}) for label in LABELS}
    near = Counter({kind: 0 for kind in KINDS})
    examples = []
    if not rest[side]:
        return dict(counts={label: dict(value) for label, value in counts.items()}, examples=examples,
                    unexplained_near_touch=dict(near), eligible_union_count=0, eligible_shared_positive_quantity_count=0,
                    presence_error_rate=None, material_quantity_error_rate=None, reference_frontier=None)
    frontier = rest[side][-1][0]
    comparable = lambda price: in_region(price, side, 'full', bands) and (price >= frontier if side == 'bids' else price <= frontier)
    w = {level[0]: level[1] for level in model[side] if comparable(level[0])}
    r = {level[0]: level[1] for level in rest[side] if comparable(level[0])}
    excluded = touched if aligned and straddles else set()
    eligible = (w.keys() | r.keys())-excluded if aligned else set()
    shared_positive = {p for p in w.keys() & r.keys() if r[p] > 0}-excluded if aligned else set()
    for price in sorted(w.keys() | r.keys(), reverse=side == 'bids'):
        if w.get(price) == r.get(price):
            continue
        kind = 'WS_ONLY' if price not in r else 'REST_ONLY' if price not in w else 'QUANTITY_MISMATCH'
        label = 'UNALIGNED' if not aligned else 'EXPLAINED_BY_STRADDLE_PUSH' if straddles and price in touched else 'UNEXPLAINED'
        material = kind == 'QUANTITY_MISMATCH' and not quantity_agrees(w[price], r[price], config['quantity_relative_tolerance'])
        counts[label][kind] += 1
        if material:
            counts[label]['MATERIAL_QUANTITY_MISMATCH'] += 1
        distance = (price-reference_mid)/reference_mid*10000 if reference_mid else None
        if label == 'UNEXPLAINED' and distance is not None and abs(distance) <= config['near_touch_band_bps']:
            near[kind] += 1
            if material:
                near['MATERIAL_QUANTITY_MISMATCH'] += 1
        if len(examples) < config['mismatch_example_limit']:
            examples.append(dict(label=label, kind=kind, side=side, price=price, model_quantity=w.get(price),
                                 rest_quantity=r.get(price), material=material, distance_from_rest_mid_bps=distance,
                                 in_frozen_outer=in_region(price, side, 'outer', bands), touched_by_next_push=price in touched))
    unexplained = counts['UNEXPLAINED']
    return dict(counts={label: dict(value) for label, value in counts.items()}, examples=examples, unexplained_near_touch=dict(near),
                eligible_union_count=len(eligible), eligible_shared_positive_quantity_count=len(shared_positive),
                presence_error_rate=ratio(unexplained['WS_ONLY']+unexplained['REST_ONLY'], len(eligible)),
                material_quantity_error_rate=ratio(unexplained['MATERIAL_QUANTITY_MISMATCH'], len(shared_positive)),
                reference_frontier=frontier)


def compare_reference(pair, reference, bracket, events, config):
    reference_valid = structural_state(reference)['valid']
    aligned = bracket['aligned'] and reference_valid
    next_event = events[bracket['next_event_index']] if bracket['next_event_index'] is not None else None
    touched = {side: set(delta_prices(next_event['delta'], side)) if next_event else set() for side in ('bids', 'asks')}
    midpoint = (reference['bids'][0][0]+reference['asks'][0][0])/2 if reference['bids'] and reference['asks'] else None
    near_width = midpoint*config['near_touch_band_bps']/10000 if midpoint else None
    near_comparable = bool(midpoint and pair.bands['full_lower'] <= midpoint-near_width and midpoint+near_width <= pair.bands['full_upper'] and
                           reference['bids'][-1][0] <= midpoint-near_width and reference['asks'][-1][0] >= midpoint+near_width)
    result = dict(aligned=aligned, reference_valid=reference_valid, bracket=bracket,
                  reference_midpoint=midpoint, near_touch_region_fully_inside_frozen_band=near_comparable,
                  next_range=dict(from_version=next_event['from_version'], to_version=next_event['to_version']) if next_event else None,
                  next_touched_prices={side: sorted(values) for side, values in touched.items()}, arms={}, outer_closure={})
    for arm in ('shallow', 'deep'):
        result['arms'][arm] = {side: _comparison_side(getattr(pair, arm), reference, side, pair.bands,
            touched[side], aligned, bracket['straddles'], midpoint, config) for side in ('bids', 'asks')}
    for side in ('bids', 'asks'):
        s, d = dict(pair.shallow[side]), dict(pair.deep[side])
        r = {level[0]: level[1] for level in reference[side] if in_region(level[0], side, 'outer', pair.bands)}
        deficits = {p for p in r if p not in s and not (bracket['straddles'] and p in touched[side])} if aligned else set()
        presence = sum(p in d for p in deficits)
        quantity = sum(quantity_agrees(d.get(p), r[p], config['quantity_relative_tolerance']) for p in deficits)
        result['outer_closure'][side] = dict(shallow_rest_only_unexplained_count=len(deficits),
            presence_closed_count=presence, quantity_closed_count=quantity,
            presence_closure_rate=ratio(presence, len(deficits)), quantity_aware_closure_rate=ratio(quantity, len(deficits)))
    return result
