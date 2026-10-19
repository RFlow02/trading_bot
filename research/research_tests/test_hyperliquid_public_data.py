"""Hyperliquid public collector: allowlist, pacing, pagination and manifest, with a fake transport (no network)."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from research.research_files import hyperliquid_public_data as hl

META = [dict(tokens=[dict(name='USDC', szDecimals=8, weiDecimals=8, index=0, tokenId='0x' + '0'*32),
                     dict(name='HYPE', szDecimals=2, weiDecimals=8, index=150, tokenId='0x' + '1'*32),
                     dict(name='USDT0', szDecimals=2, weiDecimals=8, index=268, tokenId='0x' + '2'*32),
                     dict(name='DUST', szDecimals=0, weiDecimals=5, index=7, tokenId='0x' + '3'*32)],
             universe=[dict(name='@107', tokens=[150, 0], index=107, isCanonical=False),
                       dict(name='@166', tokens=[268, 0], index=166, isCanonical=False),
                       dict(name='@9', tokens=[7, 0], index=9, isCanonical=False)]),
        # contexts are indexed by pair index and far longer than the sparse universe: join by coin, not position
        [dict(coin='@0', dayNtlVlm='1e12', midPx='999'), dict(coin='@9', dayNtlVlm='10.0', midPx='0.01'),
         dict(coin='@107', dayNtlVlm='9000000.0', midPx='40.1'), dict(coin='@166', dayNtlVlm='5000000.0', midPx='1.0')]]


class FakeTransport:
    def __init__(self, end_ms):
        self.end_ms, self.bodies = end_ms, []

    def post(self, url, payload, timeout=30):
        assert url == hl.INFO_URL
        body = json.loads(payload)
        self.bodies.append(body)
        if body['type'] == 'spotMetaAndAssetCtxs':
            return 200, json.dumps(META).encode()
        if body['type'] == 'l2Book':
            return 200, json.dumps(dict(coin=body['coin'], time=1, levels=[[dict(px='40', sz='1', n=1)],
                                                                         [dict(px='40.2', sz='1', n=1)]])).encode()
        req = body['req']
        step = hl.INTERVAL_MS[req['interval']]
        start = -(-req['startTime']//step)*step
        times = list(range(start, req['endTime'], step))[:hl.PAGE_ITEMS]
        return 200, json.dumps([dict(t=t, T=t+step-1, s=req['coin'], i=req['interval'], o='1', c='1', h='1', l='1',
                                     v='1', n=1) for t in times]).encode()


class Clock:
    def __init__(self):
        self.now, self.sleeps = 0., []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class CollectorTests(unittest.TestCase):
    def test_only_the_three_public_query_types_are_possible(self):
        client = hl.PublicInfoClient(FakeTransport(0), hl.Pacer(clock=lambda: 0, sleep=lambda s: None), [])
        for kind in ('order', 'cancel', 'userFills', 'clearinghouseState', 'approveAgent'):
            with self.assertRaisesRegex(ValueError, 'not an allowed public'):
                client.query(dict(type=kind))
        with self.assertRaisesRegex(ValueError, 'only the public'):
            hl.HttpTransport().post('https://api.hyperliquid.xyz/exchange', b'{}')

    def test_pacer_keeps_the_rolling_minute_under_budget(self):
        clock = Clock()
        pacer = hl.Pacer(budget=100, clock=clock.clock, sleep=clock.sleep)
        for _ in range(10):
            pacer.wait(29)
            pacer.record(29)
        windows = []
        for t, _ in pacer.spent:
            windows.append(sum(w for s, w in pacer.spent if t <= s < t + 60))
        self.assertLessEqual(max(windows), 100)
        self.assertGreater(clock.now, 60)
        self.assertEqual(hl.request_weight(dict(type='candleSnapshot'), 5000), 104)
        self.assertEqual(hl.request_weight(dict(type='l2Book')), 2)

    def test_pages_merge_without_duplicates_and_conflicts_are_reported_not_resolved(self):
        a = [dict(t=0, c='1'), dict(t=60_000, c='2')]
        b = [dict(t=60_000, c='2'), dict(t=120_000, c='3')]
        merged, conflicts = hl.merge_pages([a, b], 60_000)
        self.assertEqual([c['t'] for c in merged], [0, 60_000, 120_000])
        self.assertEqual(conflicts, [])
        merged, conflicts = hl.merge_pages([a, [dict(t=60_000, c='9')]], 60_000)
        self.assertEqual(merged[1]['c'], '2')
        self.assertEqual(len(conflicts), 1)
        with self.assertRaisesRegex(ValueError, 'aligned'):
            hl.merge_pages([[dict(t=61_000)]], 60_000)

    def test_universe_is_usdc_volume_ranked_without_stables_or_dead_pairs(self):
        rows = hl.select_universe(META)
        self.assertEqual([r['coin'] for r in rows], ['@107'])
        self.assertEqual((rows[0]['sz_decimals'], rows[0]['base'], rows[0]['mid']), (2, 'HYPE', '40.1'))
        broken = [META[0], META[1] + [dict(coin='@107', dayNtlVlm='1', midPx='1')]]
        with self.assertRaisesRegex(ValueError, 'unique coin'):
            hl.select_universe(broken)

    def test_collect_writes_a_hashed_dataset_of_exactly_5000_candles(self):
        end = 1_800_000_000_000 - 1_800_000_000_000 % 60_000
        transport, clock = FakeTransport(end), Clock()
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)/'hl'
            manifest = hl.collect(out, transport=transport, intervals=('1m',), now_ms=end,
                                  pacer=hl.Pacer(clock=clock.clock, sleep=clock.sleep))
            series = json.loads((out/'candles'/'107_1m.json').read_bytes())
            self.assertEqual(len(series), 5000)
            self.assertEqual(series[-1]['t'], end - 60_000)
            for name, digest in manifest['files'].items():
                self.assertEqual(hashlib.sha256((out/name).read_bytes()).hexdigest(), digest)
            self.assertEqual((manifest['account'], manifest['signing'], manifest['orders']), (None, False, 0))
            self.assertEqual({b['type'] for b in transport.bodies}, {'spotMetaAndAssetCtxs', 'l2Book', 'candleSnapshot'})
            with self.assertRaises(FileExistsError):
                hl.collect(out, transport=transport, intervals=('1m',), now_ms=end)


if __name__ == '__main__':
    unittest.main()
