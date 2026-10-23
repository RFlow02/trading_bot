"""Hyperliquid public Clock source and gap-proof candles through a recorded fake transport (no network)."""
import json
import unittest

from market_data.market_files.hyperliquid_public import PublicMarketClient


class FakeTransport:
    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []

    def post(self, url, payload):
        self.requests.append(json.loads(payload))
        return 200, json.dumps(self.responses.pop(0)).encode()


class HyperliquidPublicTimeTests(unittest.TestCase):
    def test_exchange_time_reads_exchange_status(self):
        transport = FakeTransport(dict(specialStatuses=None, time=1792778927582))
        self.assertEqual(PublicMarketClient(transport=transport).exchange_time(), 1792778927582)
        self.assertEqual(transport.requests, [dict(type='exchangeStatus')])

    def test_exchange_time_refuses_missing_or_non_integer_time(self):
        for body in (dict(specialStatuses=None), dict(time='1792778927582'), dict(time=0), [1]):
            with self.subTest(body=body), self.assertRaises(ValueError):
                PublicMarketClient(transport=FakeTransport(body)).exchange_time()

    def test_minute_candles_cover_whole_minutes_of_the_interval(self):
        rows = [dict(t=t, T=t + 59999, l='1', h='2') for t in range(0, 300_000, 60_000)]
        transport = FakeTransport(rows)
        values = PublicMarketClient(transport=transport).minute_candles('@107', 61_000, 179_000)
        self.assertEqual([c['t'] for c in values], [60_000, 120_000])
        self.assertEqual(transport.requests[0]['req'], dict(coin='@107', interval='1m', startTime=60_000, endTime=179_999))
        with self.assertRaises(ValueError):
            PublicMarketClient(transport=FakeTransport()).minute_candles('@107', 1, 120 * 60_000)


if __name__ == '__main__':
    unittest.main()
