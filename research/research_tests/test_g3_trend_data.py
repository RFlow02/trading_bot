"""G3 perp collector: volume ranking, whole-window listing filter, files and allow-list (fake transport, no network)."""
import json
from pathlib import Path
import tempfile
import unittest

from research.research_files import g3_trend_data as g3
from research.research_files import hyperliquid_public_data as hl

STEP = hl.INTERVAL_MS['4h']
END = 1_800_000_000_000
META = [dict(universe=[dict(name='BTC', szDecimals=5), dict(name='NEW', szDecimals=0),
                       dict(name='OLD', szDecimals=0, isDelisted=True), dict(name='ETH', szDecimals=4)]),
        [dict(dayNtlVlm='9e9'), dict(dayNtlVlm='8e9'), dict(dayNtlVlm='99e9'), dict(dayNtlVlm='1e9')]]


class Transport:
    def __init__(self):
        self.bodies = []

    def post(self, url, payload, timeout=30):
        body = json.loads(payload)
        self.bodies.append(body)
        if body['type'] == 'metaAndAssetCtxs':
            return 200, json.dumps(META).encode()
        if body['type'] == 'fundingHistory':
            start = -(-body['startTime']//3_600_000)*3_600_000
            times = list(range(start, body['endTime'], 3_600_000))[:500]
            return 200, json.dumps([dict(coin=body['coin'], fundingRate='0.00001', premium='0', time=t)
                                    for t in times]).encode()
        req = body['req']
        step = hl.INTERVAL_MS[req['interval']]
        first = END - 30*86_400_000 if req['coin'] == 'NEW' else req['startTime']
        times = list(range(-(-first//step)*step, req['endTime'], step))[:hl.PAGE_ITEMS]
        return 200, json.dumps([dict(t=t, T=t + step - 1, s=req['coin'], i=req['interval'], o='1', c='1', h='1',
                                     l='1', v='1', n=1) for t in times]).encode()


class G3DataTests(unittest.TestCase):
    def test_ranking_skips_delisted_and_needs_aligned_contexts(self):
        self.assertEqual(g3.ranked_perps(META), ['BTC', 'NEW', 'ETH'])
        with self.assertRaisesRegex(ValueError, 'align'):
            g3.ranked_perps([META[0], META[1][:2]])

    def test_collect_keeps_perps_listed_for_the_whole_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            transport, now = Transport(), [0.]
            pacer = hl.Pacer(clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
            manifest = g3.collect(Path(tmp)/'out', transport=transport, now_ms=END, size=2, pacer=pacer)
            summary = manifest['summary']
            self.assertEqual(summary['universe'], ['BTC', 'ETH'])
            self.assertEqual(summary['rejected'], {'NEW': 'not listed for the whole window'})
            self.assertEqual(summary['window_start_ms'], END - END % STEP - 4999*STEP)
            self.assertEqual(summary['perps']['BTC']['candles_4h'], 5000)
            self.assertEqual(summary['perps']['BTC']['missing_4h'], 0)
            self.assertIn('funding/ETH.json', manifest['files'])
            self.assertNotIn('candles_1d/NEW.json', manifest['files'])
            self.assertEqual({b['type'] for b in transport.bodies},
                             {'metaAndAssetCtxs', 'candleSnapshot', 'fundingHistory'})
            self.assertEqual(manifest['orders'], 0)
        with self.assertRaisesRegex(ValueError, 'not an allowed public'):
            hl.PublicInfoClient(Transport(), hl.Pacer(), [], g3.G3_TYPES).query(dict(type='clearinghouseState'))


if __name__ == '__main__':
    unittest.main()
