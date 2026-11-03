"""Grid on equities E1 (docs/GRID_EQUITY_E1/PREREGISTRATION.md): the Yahoo bars, the windows, the rule and the run."""
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import tempfile
import unittest

from research.research_files import grid_equity_e1 as e1


def utc_ms(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp()*1000)


def session(day, hours=7, start_utc_hour=14):
    """Hourly bar opens of one regular session; 14:30 UTC is 09:30 New York in winter, 13:30 in summer."""
    return [utc_ms(day.year, day.month, day.day, start_utc_hour + h, 30) for h in range(hours)]


def chart(times, closes):
    rows = [dict(open=c, high=c*1.004, low=c*.996, close=c, volume=1000.) for c in closes]
    quote = {key: [r[key] for r in rows] for key in ('open', 'high', 'low', 'close', 'volume')}
    return {'chart': {'result': [{'timestamp': [t//1000 for t in times], 'indicators': {'quote': [quote]}}]}}


def weekdays(first, count):
    out, day = [], first
    while len(out) < count:
        if day.weekday() < 5:
            out.append(day)
        day = date.fromordinal(day.toordinal() + 1)
    return out


class BarTests(unittest.TestCase):
    def test_new_york_time_follows_daylight_saving_on_both_sides(self):
        self.assertEqual(e1.new_york(utc_ms(2026, 7, 1, 13, 30)).strftime('%H:%M'), '09:30')
        self.assertEqual(e1.new_york(utc_ms(2026, 12, 1, 14, 30)).strftime('%H:%M'), '09:30')
        self.assertEqual(e1.new_york(utc_ms(2026, 11, 2, 14, 30)).strftime('%H:%M'), '09:30')   # day after the switch

    def test_a_bar_with_a_missing_field_is_dropped_and_times_are_milliseconds(self):
        payload = chart([utc_ms(2026, 12, 1, 14, 30), utc_ms(2026, 12, 1, 15, 30)], [100., 101.])
        payload['chart']['result'][0]['indicators']['quote'][0]['low'][1] = None
        bars = e1.parse_chart(payload)
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].t, utc_ms(2026, 12, 1, 14, 30))
        self.assertEqual(bars[0].c, 100.)

    def test_collect_writes_a_manifest_and_load_drops_the_download_day(self):
        times = session(date(2026, 12, 1)) + session(date(2026, 12, 2))
        raw = json.dumps(chart(times, [100. + i for i in range(len(times))])).encode()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/'data'
            manifest = e1.collect(out, symbols=('SPY',), transport=lambda url: raw,
                                  now_ms=utc_ms(2026, 12, 2, 20, 0))
            self.assertEqual(manifest['download_date_new_york'], '2026-12-02')
            self.assertEqual(len(manifest['files']['SPY']['sha256']), 64)
            bars = e1.load(out, 'SPY')
            self.assertEqual(len(bars), 7)                           # 2026-12-02 is the download day
            with self.assertRaises(FileExistsError):
                e1.collect(out, symbols=('SPY',), transport=lambda url: raw)


class WindowTests(unittest.TestCase):
    def test_windows_are_ten_whole_trading_days_after_the_warmup(self):
        days = weekdays(date(2026, 12, 1), 37)
        times = [t for d in days for t in session(d)]
        bars = e1.parse_chart(chart(times, [100.]*len(times)))
        spans = e1.windows(bars)
        # warmup 27 bars: day index 4 starts at bar 28; windows of 70 bars from there, the 3-day tail dropped
        self.assertEqual([s[1] for s in spans], [28, 98, 168])
        self.assertTrue(all(end - start == 70 for _, start, end in spans))
        self.assertEqual(spans[0][0], days[4].isoformat())

    def test_a_window_under_sixty_bars_does_not_count(self):
        days = weekdays(date(2026, 12, 1), 14)
        times = [t for k, d in enumerate(days) for t in session(d, hours=7 if k < 4 else 5)]
        bars = e1.parse_chart(chart(times, [100.]*len(times)))
        self.assertEqual(e1.windows(bars), [])                     # 10 days of 5 bars = 50


class RuleTests(unittest.TestCase):
    @staticmethod
    def row(period, alpha0, alpha5):
        cell = lambda a: dict(alpha=a, net=a, drawdown=1., round_trips_per_day=2.)
        return {'period': period, f'{e1.G2}@0': cell(alpha0), f'{e1.G2}@5': cell(alpha5)}

    def test_q1_needs_a_positive_mean_at_both_fills_and_most_windows_positive(self):
        good = [self.row('a', .2, .1), self.row('b', .1, .05), self.row('c', -.1, -.1)]
        self.assertTrue(e1.harvests(good)['passes'])
        stress = [self.row('a', .2, -.1), self.row('b', .1, -.1)]
        self.assertFalse(e1.harvests(stress)['passes'])             # negative at 5 bp
        one_big = [self.row('a', 3., 2.), self.row('b', -.1, -.1), self.row('c', -.1, -.1)]
        self.assertFalse(e1.harvests(one_big)['passes'])            # one window of three
        self.assertFalse(e1.harvests([])['passes'])


class RunTests(unittest.TestCase):
    def test_an_oscillating_series_runs_through_every_policy_and_the_report(self):
        days = weekdays(date(2026, 12, 1), 25)
        times = [t for d in days for t in session(d)]
        closes = [100.*(1 + .02*math.sin(i/3)) for i in range(len(times))]
        bars = e1.parse_chart(chart(times, closes))
        rows = e1.symbol_rows('SPY', bars)
        self.assertEqual(len(rows), 2)
        self.assertEqual({key for key in rows[0] if '@' in key},
                         {f'{p}@{t:g}' for p in (e1.G2, e1.PASSIVE, e1.HOLD) for t in e1.THROUGHS})
        self.assertGreater(rows[0][f'{e1.G2}@0']['round_trips_per_day'], 0)
        run = e1.continuous(bars)
        self.assertEqual(set(run), {'first_day', 'trading_days', 'market', e1.G2, e1.HOLD, 'HOLD100'})
        self.assertAlmostEqual(run['HOLD100']['exposure'], 1., delta=.05)


if __name__ == '__main__':
    unittest.main()
