"""G4-L1 listing data: every perp collected (delisted too), funding of the first days only, audit without returns."""
import json
from pathlib import Path
import tempfile
import unittest

from research.research_files import g4_listing_data as g4
from research.research_files import hyperliquid_public_data as hl

DAY, HOUR = g4.DAY, g4.HOUR
END = 1_800_000_000_000 - 1_800_000_000_000 % DAY
LISTED = {'BTC': END - 900*DAY, 'NEW': END - 10*DAY}
TRADED = {'BTC': END - 200*DAY + 7, 'NEW': END - 10*DAY}            # BTC candles start before its trading
META = [dict(universe=[dict(name='BTC', szDecimals=5), dict(name='OLD', szDecimals=0, isDelisted=True),
                       dict(name='NEW', szDecimals=0)]), [dict(), dict(), dict()]]


class Transport:
    def post(self, url, payload, timeout=30):
        body = json.loads(payload)
        if body['type'] == 'metaAndAssetCtxs':
            return 200, json.dumps(META).encode()
        if body['type'] == 'fundingHistory':
            start = max(body['startTime'], TRADED.get(body['coin'], END))
            times = list(range(-(-start//HOUR)*HOUR, body['endTime'], HOUR))[:500]
            return 200, json.dumps([dict(coin=body['coin'], fundingRate='0', premium='0', time=t) for t in times]).encode()
        req = body['req']
        if req['coin'] == 'OLD':
            return 200, b'[]'
        first = max(LISTED[req['coin']], req['startTime'])
        times = [t for t in range(first, req['endTime'], DAY) if t != LISTED['BTC'] + 3*DAY]
        return 200, json.dumps([dict(t=t, T=t + DAY - 1, s=req['coin'], i='1d', o='1', c='1', h='1', l='1', v='1', n=1)
                                for t in times]).encode()


class G4DataTests(unittest.TestCase):
    def test_collect_and_audit_every_perp(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = [0.]
            pacer = hl.Pacer(clock=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
            manifest = g4.collect(Path(tmp)/'out', transport=Transport(), now_ms=END, pacer=pacer)
            self.assertEqual(sorted(manifest['summary']['perps']), ['BTC', 'NEW', 'OLD'])
            self.assertEqual(manifest['summary']['perps']['BTC']['funding'], 0)
            self.assertEqual(manifest['summary']['perps']['NEW']['funding'], 10*24)
            report = g4.audit(Path(tmp)/'out')
            self.assertEqual((report['perps'], report['delisted'], report['delisted_with_candles']), (3, 1, 0))
            self.assertEqual(report['without_candles'], ['OLD'])
            self.assertEqual(report['with_gaps'], {'BTC': 1})
            self.assertEqual(report['missing_funding_hours'], {'BTC': g4.FUNDING_DAYS*24})
            self.assertNotIn('return', json.dumps(report))
            self.assertEqual(report['funding_not_starting_with_candles'], ['BTC'])
            listing = g4.collect_listing_funding(Path(tmp)/'listing', Path(tmp)/'out', transport=Transport(),
                                                 pacer=pacer)['summary']['perps']
            self.assertEqual(listing['BTC'], dict(first_funding=END - 200*DAY + HOUR, funding=g4.FUNDING_DAYS*24,
                                                  funding_conflicts=0))
            self.assertEqual((listing['NEW']['funding'], listing['OLD']['first_funding']), (240, None))
            hedge = g4.collect_hedge_funding(Path(tmp)/'hedge', Path(tmp)/'out', transport=Transport(), pacer=pacer)
            self.assertEqual(hedge['summary']['perps'], dict(BTC=dict(funding=200*24 - 1, funding_conflicts=0)))
            rates = json.loads((Path(tmp)/'hedge'/'funding'/'BTC.json').read_bytes())
            self.assertEqual((rates[0]['time'], rates[-1]['time']), (END - 200*DAY + HOUR, END - HOUR))


if __name__ == '__main__':
    unittest.main()
