"""Pine-compatible KAMA anchor from closed candles (the user's TradingView indicator), for the anchored grid.

KAMA: ER = |src - src[n]| / sum |src - src[1]| over n; sc = (ER*(2/3 - 2/31) + 2/31)^2; value += sc*(src - value),
seeded at src once n bars exist. The anchor is min(KAMA fast, KAMA slow) with periods expressed on a reference
timeframe (Pine: FV * refTf / chartTf). Only closed candles may be passed: the last value is the anchor for the
next decision, never for the bar it was computed on.
"""


def kama(src, period, fast=2, slow=30):
    fa, sa = 2/(fast + 1), 2/(slow + 1)
    out, value = [None]*len(src), None
    for i in range(period, len(src)):
        change = abs(src[i] - src[i - period])
        noise = sum(abs(src[j] - src[j - 1]) for j in range(i - period + 1, i + 1))
        er = change/noise if noise else 0.
        sc = (er*(fa - sa) + sa)**2
        value = src[i] if value is None else value + sc*(src[i] - value)
        out[i] = value
    return out


def pine_anchor(closes, chart_minutes, *, fast_period=20, slow_period=75, reference_minutes=15, general_offset=0.):
    """Anchor for the next decision from closed candle closes, or None while the slow KAMA is warming up."""
    if chart_minutes <= 0 or reference_minutes <= 0:
        raise ValueError('timeframes must be positive')
    scale = reference_minutes/chart_minutes
    fast, slow = kama(closes, round(fast_period*scale)), kama(closes, round(slow_period*scale))
    if not closes or slow[-1] is None:
        return None
    return min(fast[-1], slow[-1])*(100 + general_offset)/100
