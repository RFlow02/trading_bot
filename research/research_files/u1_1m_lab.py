"""U1-1m: the operator's band practice on a 1m chart against the U1 bot's 15m version (docs/U1_1M/PREREGISTRATION.md).
Research only: no order.

python -B -s -m research.research_files.u1_1m_lab --dataset HL_PUBLIC_1M_DATASET --output OUT.json
"""
import argparse
import json
from pathlib import Path
from statistics import median

from market_data.market_files.pine_kama import kama
from research.research_files.grid_strategy_analysis import sign_test
from research.research_files.grid_strategy_lab import CAPITAL, MAKER_FEE, MIN_NOTIONAL, Book, load_bars, summarize

BUCKET = 900_000                            # 15 minutes
WARMUP = 1125                               # 1m bars: the slow KAMA of the 1m chart and 75 x 15m
SPACING = .01
NOISY, SWING = 7, .01
THROUGH_BPS = (0., 5.)
POLICIES = dict(U1_1M=4, U1_BOT=10)         # levels per side


def swings(closes, pct=SWING):
    """Reversals of at least `pct` between successive extremes of the closes."""
    count, extreme, rising = 0, closes[0] if closes else None, None
    for c in closes:
        if rising is None:
            if abs(c/extreme - 1) >= pct:
                rising, extreme = c > extreme, c
        elif rising:
            if c > extreme:
                extreme = c
            elif c <= extreme*(1 - pct):
                count, rising, extreme = count + 1, False, c
        else:
            if c < extreme:
                extreme = c
            elif c >= extreme*(1 + pct):
                count, rising, extreme = count + 1, True, c
    return count


def anchors_1m(bars):
    """Per bar i: (anchor, spacing reference) from the 1m closes up to bar i-1 (Pine on a 1m chart), or None."""
    closes = [b.c for b in bars]
    fast, slow = kama(closes, 300), kama(closes, 1125)
    return [None] + [None if slow[j] is None else (min(fast[j], slow[j]), closes[j]) for j in range(len(bars) - 1)]


def anchors_15m(bars):
    """Per bar i: (anchor, spacing reference) from the 15m buckets closed before bar i opens (the U1 bot), or None."""
    buckets, closes = [], []
    for b in bars:
        if buckets and buckets[-1] == b.t//BUCKET:
            closes[-1] = b.c
        else:
            buckets.append(b.t//BUCKET)
            closes.append(b.c)
    fast, slow = kama(closes, 20), kama(closes, 75)
    out, k = [], -1
    for b in bars:
        while k + 1 < len(buckets) and (buckets[k + 1] + 1)*BUCKET <= b.t:
            k += 1
        out.append(None if k < 0 or slow[k] is None else (min(fast[k], slow[k]), closes[k]))
    return out


def run_bands(bars, anchors, levels, *, capital=CAPITAL, fee=MAKER_FEE, through_bps=0., trade_from=0):
    """U1 mechanics: every band always resting, quote/levels per bid band and base/levels per ask band, decided at
    the bar open from the anchor and spacing reference known then (the lab's run_user_bands)."""
    through, book = through_bps/10000, Book(capital)
    curve, bases, resting = [], [None]*len(bars), [None]*len(bars)
    for i, bar in enumerate(bars):
        if anchors[i] is None or i < trade_from:
            curve.append(None)
            continue
        anchor, reference = anchors[i]
        step = reference*SPACING
        bids = [anchor - j*step for j in range(1, levels + 1)]
        asks = [anchor + j*step for j in range(1, levels + 1)]
        quote_share, base_share = book.quote/levels, book.base/levels
        resting[i] = quote_share*sum(0 < p < reference for p in bids) if quote_share >= MIN_NOTIONAL else 0.
        for price in asks:
            if price > reference and base_share*price >= MIN_NOTIONAL and bar.h > price*(1 + through):
                book.sell(base_share, price, fee)
        for price in bids:
            if 0 < price < reference and quote_share >= MIN_NOTIONAL and bar.l < price*(1 - through):
                book.buy(quote_share, price, fee)
        curve.append(book.equity(bar.c))
        bases[i] = book.base
    return dict(curve=curve, bases=bases, resting=resting, fills=book.fills, fees=book.fees)


def analyze_pair(bars):
    out = dict(swings_per_day=swings([b.c for b in bars[:WARMUP]])/(WARMUP/1440), bars=len(bars))
    if len(bars) <= WARMUP + 1:
        return out
    anchors = dict(U1_1M=anchors_1m(bars), U1_BOT=anchors_15m(bars))
    for name, levels in POLICIES.items():
        for through in THROUGH_BPS:
            result = run_bands(bars, anchors[name], levels, through_bps=through, trade_from=WARMUP + 1)
            summary = summarize(bars, result, WARMUP + 1, len(bars), 0.)
            if summary:
                summary.update(fills=result['fills'], fees=result['fees'],
                               coin_return_pct=100*(bars[-1].c/bars[WARMUP + 1].c - 1))
            out[f'{name}@{through:g}'] = summary
    return out


def group(pairs, key, field='alpha_vs_average_exposure_pct'):
    values = [p[key][field] for p in pairs if p.get(key)]
    return dict(pairs=len(values), median=median(values) if values else None,
                positive=sum(v > 0 for v in values))


def verdict(noisy):
    results = [group(noisy, f'U1_1M@{t:g}')['median'] for t in THROUGH_BPS]
    return all(m is not None and m > 0 for m in results)


def analyze(dataset):
    dataset = Path(dataset)
    universe = json.loads((dataset/'universe.json').read_bytes())
    pairs = []
    for row in universe:
        entry = analyze_pair(load_bars(dataset, row['pair_index'], '1m'))
        entry.update(coin=row['coin'], pair_index=row['pair_index'])
        pairs.append(entry)
    noisy = sorted(pairs, key=lambda p: (-p['swings_per_day'], p['pair_index']))[:NOISY]
    report = dict(dataset=dataset.name, noisy=[p['coin'] for p in noisy], pairs=pairs, groups={})
    for label, members in (('NOISY', noisy), ('ALL', pairs)):
        report['groups'][label] = {
            key: dict(alpha=group(members, key), net=group(members, key, 'return_pct'),
                      coin=group(members, key, 'coin_return_pct'),
                      drawdown=group(members, key, 'max_drawdown_pct'), fills=group(members, key, 'fills'),
                      exposure=group(members, key, 'average_exposure'))
            for key in (f'{n}@{t:g}' for n in POLICIES for t in THROUGH_BPS)}
    diffs = [p['U1_1M@0']['alpha_vs_average_exposure_pct'] - p['U1_BOT@0']['alpha_vs_average_exposure_pct']
             for p in noisy if p.get('U1_1M@0') and p.get('U1_BOT@0')]
    report['noisy_1m_minus_bot_alpha'] = dict(values=diffs, median=median(diffs) if diffs else None,
                                              positive=sum(d > 0 for d in diffs),
                                              sign_test_p=sign_test(sum(d > 0 for d in diffs), len(diffs))
                                              if diffs else None)
    report['u1_1m_passes'] = verdict(noisy)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    report = analyze(args.dataset)
    args.output.write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(f"{report['dataset']}: NOISY = {', '.join(report['noisy'])}")
    for label, rows in report['groups'].items():
        for key, g in rows.items():
            print(f"{label:5} {key:10} alpha median {g['alpha']['median']:+.2f}% (pos {g['alpha']['positive']}/"
                  f"{g['alpha']['pairs']}) net {g['net']['median']:+.2f}% coin {g['coin']['median']:+.2f}% "
                  f"DD {g['drawdown']['median']:.1f}% fills {g['fills']['median']:.0f} exp {g['exposure']['median']:.2f}")
    d = report['noisy_1m_minus_bot_alpha']
    print(f"NOISY U1_1M - U1_BOT alpha: median {d['median']:+.2f} points, {d['positive']}/{len(d['values'])} "
          f"positive, sign p {d['sign_test_p']:.3f}")
    print('U1_1M PASSES on this dataset' if report['u1_1m_passes'] else 'U1_1M FAILS on this dataset')


if __name__ == '__main__':
    main()
