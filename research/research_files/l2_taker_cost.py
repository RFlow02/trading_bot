"""Descriptive: what a market sell (search M3's stop) or buy (its switch) of a given notional costs on recorded L2
books, against the mid, in all snapshots and in stop-like moments (mid down >= 2% over the trailing hour).

python -E -s -B -m research.research_files.l2_taker_cost STEP CAPTURE_DIR [CAPTURE_DIR ...] > OUT.json
(STEP: use every STEP-th l2Book snapshot per coin. Only the recorded levels are visible, so a size beyond them is
priced at the last visible level - a lower bound, counted in beyond_visible_share.)
"""
from collections import defaultdict, deque
import json
from pathlib import Path
from statistics import median
import sys

from replay.replay_files.hyperliquid_recording import recording_info, iter_recording

SIZES = (100., 250., 500., 750., 1500., 3000.)
HOUR = 3_600_000


def walk(levels, notional, mid):
    """Cost in bp vs mid of taking `notional` USDC from `levels` [(price, size)], and whether the visible book ran
    out (the rest is then priced at the last visible level)."""
    left, qty, last = notional, 0., None
    for px, sz in levels:
        take = min(left, px*sz)
        qty += take/px
        left -= take
        last = px
        if left <= 1e-9:
            break
    beyond = left > 1e-9
    if beyond:
        qty += left/last
    return abs(notional/qty/mid - 1)*1e4, beyond


def run(capture, step):
    header, manifest = recording_info(capture, allow_incomplete=True)
    mids = defaultdict(deque)
    out = defaultdict(lambda: dict(n=0, stress=0, levels=[], sell={s: [] for s in SIZES}, buy={s: [] for s in SIZES},
                                   sell_stress={s: [] for s in SIZES}, beyond={s: 0 for s in SIZES}, spread=[]))
    count = defaultdict(int)
    for kind, p in iter_recording(capture, manifest):
        if kind != 'frame' or p.get('channel') != 'l2Book':
            continue
        d = p['data']
        coin, t = d['coin'], d['time']
        bids = [(float(l['px']), float(l['sz'])) for l in d['levels'][0]]
        asks = [(float(l['px']), float(l['sz'])) for l in d['levels'][1]]
        if not bids or not asks:
            continue
        mid = (bids[0][0] + asks[0][0])/2
        q = mids[coin]
        q.append((t, mid))
        while q and q[0][0] < t - HOUR:
            q.popleft()
        count[coin] += 1
        if count[coin] % step:
            continue
        o = out[coin]
        o['n'] += 1
        o['levels'].append(len(bids))
        o['spread'].append((asks[0][0] - bids[0][0])/mid*1e4)
        stress = q[0][0] <= t - HOUR + 60_000 and mid <= q[0][1]*.98
        o['stress'] += stress
        for s in SIZES:
            bp, beyond = walk(bids, s, mid)
            o['sell'][s].append(bp)
            o['beyond'][s] += beyond
            o['buy'][s].append(walk(asks, s, mid)[0])
            if stress:
                o['sell_stress'][s].append(bp)
    return out


def summary(values):
    if not values:
        return None
    v = sorted(values)
    return dict(median=median(v), p90=v[int(.9*(len(v) - 1))], p99=v[int(.99*(len(v) - 1))], max=v[-1])


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    report = {}
    for capture in argv[1:]:
        for coin, o in run(capture, int(argv[0])).items():
            report[f'{Path(capture).parent.name}|{coin}'] = dict(
                snapshots=o['n'], stress_snapshots=o['stress'], median_levels=median(o['levels']),
                spread_bp=summary(o['spread']),
                sell={s: summary(o['sell'][s]) for s in SIZES}, buy={s: summary(o['buy'][s]) for s in SIZES},
                sell_stress={s: summary(o['sell_stress'][s]) for s in SIZES},
                beyond_visible_share={s: o['beyond'][s]/o['n'] for s in SIZES})
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
