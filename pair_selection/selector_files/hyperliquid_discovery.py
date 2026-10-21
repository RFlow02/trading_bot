"""Hyperliquid Spot candidate universe. Listing is NOT Paper authorization.

Only venue identity/context is new; quantitative ranking uses the existing V1
selector downstream. Missing context and unsupported identity remain explicit.
"""
from collections import Counter
from dataclasses import dataclass, asdict
from decimal import Decimal, InvalidOperation
import hashlib
import json

from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta
from oms.oms_files.hyperliquid_order_terms import price_quantum
from pair_selection.selector_files.discovery_features import snapshot_medians
from pair_selection.selector_files.discovery_policy import allocate

USDC_TOKEN_ID = '0x6d1e7cde53ba9467b783cb7c530ce054'


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def positive(value):
    if type(value) not in (str, int, float, Decimal) or type(value) is bool:
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() and result > 0 else None
    except (InvalidOperation, ValueError):
        return None


@dataclass(frozen=True)
class UniversePolicy:
    network: str = 'mainnet'
    quote_token_id: str = USDC_TOKEN_ID
    min_day_notional: str = '20000'
    max_candidates: int = 12

    def __post_init__(self):
        if self.network not in ('mainnet', 'testnet') or positive(self.min_day_notional) is None:
            raise ValueError('explicit network and positive volume floor required')
        if type(self.max_candidates) is not int or not 1 <= self.max_candidates <= 100:
            raise ValueError('max_candidates must be in [1,100]')
        if type(self.quote_token_id) is not str or len(self.quote_token_id) != 34:
            raise ValueError('quote token identity required')


def discover(meta_and_contexts, policy, *, known_at_ms):
    """Complete exclusion report, sparse index/name join, no metadata-derived approval.

    Ambiguous global token/context identities invalidate the universe. A malformed
    individual pair is excluded, not repaired by position or ticker spelling.
    """
    if type(known_at_ms) is not int or known_at_ms <= 0:
        raise ValueError('positive local provenance time required')
    if not isinstance(policy, UniversePolicy):
        raise ValueError('UniversePolicy required')
    if type(meta_and_contexts) is not list or len(meta_and_contexts) != 2:
        raise ValueError('spotMetaAndAssetCtxs shape required')
    meta, contexts = meta_and_contexts
    if type(meta) is not dict or type(meta.get('tokens')) is not list or type(meta.get('universe')) is not list:
        raise ValueError('metadata lists required')
    if type(contexts) is not list:
        raise ValueError('contexts list required')
    tokens, ctx = {}, {}
    for token in meta['tokens']:
        if type(token) is not dict or type(token.get('index')) is not int or token['index'] in tokens:
            raise ValueError('ambiguous token index')
        tokens[token['index']] = token
    ids = [t.get('tokenId') for t in tokens.values()]
    if any(type(x) is not str for x in ids) or len(set(ids)) != len(ids):
        raise ValueError('missing or ambiguous token identity')
    for item in contexts:
        if type(item) is not dict or type(item.get('coin')) is not str or item['coin'] in ctx:
            raise ValueError('ambiguous context coin')
        ctx[item['coin']] = item
    names = Counter(p.get('name') for p in meta['universe'] if type(p) is dict and type(p.get('name')) is str)
    indices = Counter(p.get('index') for p in meta['universe'] if type(p) is dict and type(p.get('index')) is int)
    rows = []
    for pair in meta['universe']:
        row = dict(coin=pair.get('name') if type(pair) is dict else None, reasons=[],
                   admission='NOT_QUALIFIED', listing_status='ANNOUNCEMENTS_UNKNOWN')
        try:
            if type(pair) is not dict:
                raise ValueError('individual pair metadata must be a mapping')
            if names.get(pair.get('name'), 0) != 1 or indices.get(pair.get('index'), 0) != 1:
                raise ValueError('ambiguous pair name/index')
            pair_tokens = [tokens[i] for i in pair['tokens']]
            one = instruments_from_spot_meta(dict(tokens=pair_tokens, universe=[pair]), policy.network)
            instrument = next(iter(one.values()))
            row['instrument'] = instrument.payload()
            context = ctx.get(instrument.coin)
            if instrument.quote_token_id != policy.quote_token_id:
                row['reasons'].append('QUOTE_TOKEN_NOT_SUPPORTED')
            if context is None:
                row['reasons'].append('ASSET_CONTEXT_MISSING')
            else:
                mid, volume = positive(context.get('midPx')), positive(context.get('dayNtlVlm'))
                if mid is None:
                    row['reasons'].append('MID_UNAVAILABLE')
                if volume is None or volume < Decimal(policy.min_day_notional):
                    row['reasons'].append('VOLUME_PREFILTER_FAILED')
                row.update(context=context, mid=None if mid is None else str(mid),
                           day_notional=None if volume is None else str(volume))
                if mid is not None:
                    row['constraints'] = dict(amount_step=str(Decimal(1).scaleb(-instrument.sz_decimals)),
                        price_quantum_at_mid=str(price_quantum(mid, instrument.sz_decimals)),
                        dynamic_price_grid=True, min_quote_notional='10')
            if pair.get('isDelisted') is True or pair.get('active') is False:
                row['reasons'].append('VENUE_REPORTED_INACTIVE')
        except (KeyError, TypeError, ValueError, ArithmeticError) as error:
            row['reasons'].append('IDENTITY_UNSUPPORTED:' + type(error).__name__)
        rows.append(row)
    # Initial volume ordering spends observation budget only, never ranks strategy opportunity.
    candidates = sorted((r for r in rows if not r['reasons']),
                        key=lambda r: (-Decimal(r['day_notional']), r['coin']))
    chosen = [r['coin'] for r in candidates[:policy.max_candidates]]
    for row in candidates:
        row['observation_selected'] = row['coin'] in chosen
        if not row['observation_selected']:
            row['reasons'].append('OBSERVATION_BUDGET_CUTOFF')
    report = dict(schema='STARK_HL_UNIVERSE_V1', policy=asdict(policy), known_at_ms=known_at_ms,
                  metadata_sha256=digest(meta_and_contexts), universe=rows, candidates=chosen,
                  universe_count=len(rows), qualification='NO_METADATA_IMPLIED_APPROVAL',
                  initial_priority='VOLUME_FOR_OBSERVATION_ONLY_NOT_FINAL_RANKING')
    report['sha256'] = digest(report)
    return report


def frozen_observation_coins(universe, coins=None):
    if coins is None:return universe['candidates']
    if (type(coins) is not list or not 1<=len(coins)<=100 or len(set(coins))!=len(coins)
            or any(c not in universe['candidates'] for c in coins)):
        raise ValueError('FROZEN_OBSERVATION_UNIVERSE_NOT_CURRENTLY_ADMITTED')
    return list(coins)


def balanced_observation_order(universe, bbo_by_coin, budget):
    """Reuse native spread/volume features and balanced discovery once BBO exists."""
    rows = []
    for row in universe['universe']:
        if row['coin'] not in universe['candidates'] or row['coin'] not in bbo_by_coin:
            continue
        bid, ask = bbo_by_coin[row['coin']]
        ticker = dict(bid=bid, ask=ask, quoteVolume=float(row['day_notional']))
        metrics = snapshot_medians(row['coin'], [{row['coin']: ticker}])
        if metrics is not None:
            rows.append(dict(symbol=row['coin'], market_id=row['coin'],
                             spread_bps=metrics['spread_bps_median'], quote_volume=metrics['quote_volume_median']))
    return allocate(rows, budget)
