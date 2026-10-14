"""Deterministic SVG of P&L at mid and base inventory value through the session (presentation only).

    python -B -s -m research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.charts <results dir> <scenario> <out.svg>
"""
import json
from pathlib import Path
import sys

from .tables import ANCHOR_LOCAL_NS, MARKETS

W, H, PAD = 340, 170, 36


def panel(series, x0, y0, title):
    times = [(row[0] - ANCHOR_LOCAL_NS) / 1e9 for row in series]
    pnl = [float(row[1]) - 1000 for row in series]
    inventory = [float(row[1]) - float(row[3]) for row in series]   # equity - quote = base value at mid
    t_max = max(times) if times else 1
    lo, hi = min(pnl + [0]), max(pnl + [0])
    span = (hi - lo) or 1
    inv_max = max(inventory + [1])
    sx = lambda t: x0 + PAD + (W - PAD - 8) * t / t_max
    sy = lambda v: y0 + 22 + (H - 50) * (hi - v) / span
    si = lambda v: y0 + 22 + (H - 50) * (1 - v / inv_max)
    parts = [f'<g><text x="{x0 + PAD}" y="{y0 + 14}" class="t">{title}</text>',
             f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(t_max):.1f}" y2="{sy(0):.1f}" class="zero"/>',
             f'<text x="{x0 + 2}" y="{sy(hi) + 4:.1f}" class="a">{hi:.1f}</text>',
             f'<text x="{x0 + 2}" y="{sy(lo) + 4:.1f}" class="a">{lo:.1f}</text>',
             f'<text x="{sx(t_max) - 40:.1f}" y="{y0 + H - 12}" class="a">{t_max / 60:.0f} min</text>']
    if times:
        parts.append('<polyline class="inv" points="' + ' '.join(f'{sx(t):.1f},{si(v):.1f}' for t, v in zip(times, inventory)) + '"/>')
        parts.append('<polyline class="pnl" points="' + ' '.join(f'{sx(t):.1f},{sy(v):.1f}' for t, v in zip(times, pnl)) + '"/>')
    parts.append('</g>')
    return '\n'.join(parts)


def render(results, scenario):
    panels = []
    for i, market in enumerate(MARKETS):
        path = Path(results) / 'runs' / scenario / market / 'EQUITY_SERIES.json'
        if not path.exists():
            continue
        series = json.loads(path.read_text(encoding='utf-8'))['equity']
        panels.append(panel(series, (i % 2) * W, (i // 2) * H + 24, f'{market}/USDT'))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {2 * W} {2 * H + 44}" font-family="sans-serif">\n'
            '<style>.t{font-size:12px;font-weight:bold}.a{font-size:9px;fill:#555}.zero{stroke:#999;stroke-dasharray:3 3}'
            '.pnl{fill:none;stroke:#c0392b;stroke-width:1.4}.inv{fill:none;stroke:#2e86c1;stroke-width:1;opacity:.7}</style>\n'
            f'<text x="8" y="16" font-size="12">{scenario}: P&amp;L a mark-to-market in USDT (rosso, scala a sinistra); '
            'valore della base a mid (blu, scala relativa)</text>\n' + '\n'.join(panels) + '\n</svg>\n')


if __name__ == '__main__':
    Path(sys.argv[3]).write_text(render(sys.argv[1], sys.argv[2]), encoding='utf-8', newline='\n')
