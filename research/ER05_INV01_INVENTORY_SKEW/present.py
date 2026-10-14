"""Deterministic paired tables and SVG for ER05-INV-01 (presentation only).

    python -B -s -m research.ER05_INV01_INVENTORY_SKEW.present <results dir>
"""
import json
from pathlib import Path
import sys

ANCHOR = 6728911208900
MARKETS = ('APR', 'PAID', 'SMART')


def fmt(v, d=2):
    if v is None:
        return 'n/d'
    try:
        return f'{float(v):.{d}f}'
    except (TypeError, ValueError):
        return str(v)


def load(results, name, market):
    path = Path(results) / 'runs' / name / market / 'ANALYSIS.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def tables(results):
    paired = json.loads((Path(results) / 'PAIRED.json').read_text(encoding='utf-8'))
    rows = [('P&L totale', lambda a: fmt(a['economics']['total_pnl'])),
            ('Realizzato / non realizzato', lambda a: f"{fmt(a['economics']['realized_pnl'])} / {fmt(a['economics']['unrealized_pnl'])}"),
            ('Max drawdown', lambda a: fmt(a['economics']['max_drawdown'])),
            ('Equity finale a mid', lambda a: fmt(a['economics']['final_equity_at_mid'])),
            ('Esposizione residua a mid', lambda a: fmt(a['economics']['residual_exposure_at_mid'])),
            ('Esposizione media a mid', lambda a: fmt(a['behaviour']['mean_exposure_at_mid'])),
            ('Rapporto base medio / max', lambda a: f"{fmt(a['behaviour']['mean_ratio'], 3)} / {fmt(a['behaviour']['max_ratio'], 3)}"),
            ('Decisioni con rapporto ≥ 0,85', lambda a: a['behaviour']['near_max_decisions']),
            ('Decisioni per fascia (ENTRY/BALANCED/EXCESS)', lambda a: '/'.join(str(a['behaviour']['decisions_by_bucket'].get(k, 0)) for k in ('ENTRY', 'BALANCED', 'EXCESS'))),
            ('Fill BUY / SELL', lambda a: f"{a['execution']['fills_by_side'].get('BID', 0)} / {a['execution']['fills_by_side'].get('ASK', 0)}"),
            ('Primo fill dopo (s)', lambda a: a['behaviour']['first_fill_after_s']),
            ('Notional scambiato', lambda a: fmt(a['economics']['turnover_quote'])),
            ('P&L per notional (bps)', lambda a: 'n/d' if float(a['economics']['turnover_quote']) == 0 else fmt(float(a['economics']['total_pnl']) / float(a['economics']['turnover_quote']) * 10000)),
            ('Spread catturato (bps, media)', lambda a: fmt((a['adverse_selection']['spread_capture_bps'] or {}).get('mean'))),
            ('Markout 1 / 5 / 30 s (bps, media)', lambda a: ' / '.join(fmt((a['adverse_selection'][h]['execution_bps'] or {}).get('mean')) for h in ('1', '5', '30'))),
            ('Movimento mid 5 s (bps)', lambda a: fmt((a['adverse_selection']['5']['movement_bps'] or {}).get('mean'))),
            ('Distanza mediana BID dal touch (bps)', lambda a: fmt((a['execution']['quote_distance_behind_touch_bps']['BID'] or {}).get('median'))),
            ('Distanza mediana ASK dal touch (bps)', lambda a: fmt((a['execution']['quote_distance_behind_touch_bps']['ASK'] or {}).get('median'))),
            ('Copertura BID / ASK attiva', lambda a: f"{fmt(a['execution']['active_order_time_share']['BID'], 3)} / {fmt(a['execution']['active_order_time_share']['ASK'], 3)}"),
            ('Cicli BUY→SELL→BUY / round trip FIFO', lambda a: f"{a['inventory']['recycle_cycles']} / {a['inventory']['fifo_round_trips']}"),
            ('Permanenza mediana lotto (s)', lambda a: 'n/d' if not a['inventory']['fifo_holding_ms'] else fmt(a['inventory']['fifo_holding_ms']['median'] / 1000, 0)),
            ('PLACE / CANCEL inviati', lambda a: f"{sum(v for k, v in a['execution']['commands'].items() if k.startswith('PLACE'))} / {sum(v for k, v in a['execution']['commands'].items() if k.startswith('CANCEL'))}"),
            ('Rifiuti maker', lambda a: a['execution']['maker_arrivals'].get('CROSSED', 0)),
            ('Risk (azioni)', lambda a: a['inventory']['risk_actions']),
            ('Riserva media / disponibile minimo', lambda a: f"{fmt(a['inventory']['mean_reserved_quote'])} / {fmt(a['inventory']['min_available_quote'])}"),
            ('Classificazione fill', lambda a: a['execution']['fills_by_matching']),
            ('Audit indipendente', lambda a: a['audit']['status'])]
    out = ['# ER05-INV-01 — Tabelle appaiate', '', 'Baseline = E3B-4 PRIMARY (skew 0); Skew = SKEW_030. Stessi dati, timing T1000, fee maker 0. '
           'Valori in USDT salvo indicazione; esplorativo, in-sample, una sola acquisizione.', '']
    for market in MARKETS:
        b, s = load(results, 'baseline', market), load(results, 'skew', market)
        if not b or not s:
            out += [f'## {market}/USDT', '', 'Non valutabile: run mancante.', '']
            continue
        role = paired['markets'][market]['role']
        out += [f'## {market}/USDT ({"primario" if role == "primary" else "secondario"})', '', '| Misura | Baseline (skew 0) | Skew 0,30 |', '|---|---|---|']
        out += [f'| {label} | {fn(b)} | {fn(s)} |' for label, fn in rows]
        c = paired['markets'][market]['comparison']
        cut = lambda v: 'mai' if v is None else fmt((v - ANCHOR) / 1e9, 0)
        out += ['', f"Prima divergenza: comandi a {cut(c['first_divergent_command_cutoff'])} s, contabilità a {cut(c['first_divergent_accounting_cutoff'])} s; "
                f"fill comuni (stesso trade, prezzo, quantità) {c['common_fills_by_trade_price_quantity']} su {c['fills'][0]} / {c['fills'][1]}.", '']
        out += ['| Fascia di inventario prima del fill | Fill baseline | Fill skew | Markout 5 s baseline (bps) | Markout 5 s skew (bps) |', '|---|---:|---:|---:|---:|']
        for k in ('ENTRY', 'BALANCED', 'EXCESS'):
            x, y = b['behaviour']['fills_by_inventory_bucket'][k], s['behaviour']['fills_by_inventory_bucket'][k]
            out.append(f"| {k} | {x['fills']} | {y['fills']} | {fmt((x['markout_5s_bps'] or {}).get('mean'))} | {fmt((y['markout_5s_bps'] or {}).get('mean'))} |")
        out += ['', '| Fascia di inventario alla decisione | Distanza mediana BID dal touch, baseline / skew (bps) | Distanza mediana ASK, baseline / skew (bps) |', '|---|---|---|']
        for k in ('ENTRY', 'BALANCED', 'EXCESS'):
            db, ds = b['behaviour']['quote_distance_from_touch_bps'].get(k, {}), s['behaviour']['quote_distance_from_touch_bps'].get(k, {})
            out.append(f"| {k} | {fmt((db.get('BID') or {}).get('median'))} / {fmt((ds.get('BID') or {}).get('median'))} | "
                       f"{fmt((db.get('ASK') or {}).get('median'))} / {fmt((ds.get('ASK') or {}).get('median'))} |")
        out += ['', '| Quarto di sessione | Δ equity baseline | Δ equity skew |', '|---|---:|---:|']
        for i, (x, y) in enumerate(zip(b['behaviour']['equity_change_by_quarter'], s['behaviour']['equity_change_by_quarter'])):
            out.append(f'| Q{i + 1} | {fmt(x)} | {fmt(y)} |')
        e = paired['markets'][market]['evaluation']
        out += ['', f"Criteri preregistrati: accumulo migliorato {e['A_accumulation_improved']}, drawdown migliorato {e['R_drawdown_improved']}, "
                f"P&L non peggiore {e['E_pnl_not_worse']}, nessun nuovo fallimento {e['F_no_new_failure']}.", '']
    out += [f"**Esito preregistrato: {paired['decision']}.**", '']
    return '\n'.join(out)


def svg(results):
    W, H = 330, 150
    panels = []
    for i, market in enumerate(MARKETS):
        series = {}
        for name in ('baseline', 'skew'):
            path = Path(results) / 'runs' / name / market / 'SERIES.json'
            if path.exists():
                series[name] = json.loads(path.read_text(encoding='utf-8'))['series']
        if len(series) < 2:
            continue
        y0 = 30 + i * (H + 30)
        t_max = max((r[0] - ANCHOR) / 1e9 for s in series.values() for r in s)
        pnl = [float(r[2]) - 1000 for s in series.values() for r in s]
        lo, hi = min(pnl + [0]), max(pnl + [0])
        for j, (title, key, scale) in enumerate((('rapporto base', 1, (0.0, 1.0)), ('P&L a mid (USDT)', 2, (lo, hi)))):
            x0 = j * (W + 20)
            a, b = scale
            sx = lambda t: x0 + 40 + (W - 50) * t / t_max
            sy = lambda v: y0 + 18 + (H - 36) * (b - v) / ((b - a) or 1)
            parts = [f'<text x="{x0 + 40}" y="{y0 + 10}" class="t">{market}/USDT — {title}</text>',
                     f'<text x="{x0 + 2}" y="{sy(b) + 4:.1f}" class="a">{b:.2f}</text><text x="{x0 + 2}" y="{sy(a) + 4:.1f}" class="a">{a:.2f}</text>']
            if key == 1:
                parts.append(f'<line x1="{sx(0):.1f}" y1="{sy(0.9):.1f}" x2="{sx(t_max):.1f}" y2="{sy(0.9):.1f}" class="lim"/>')
            else:
                parts.append(f'<line x1="{sx(0):.1f}" y1="{sy(0):.1f}" x2="{sx(t_max):.1f}" y2="{sy(0):.1f}" class="lim"/>')
            for name, cls in (('baseline', 'b0'), ('skew', 'b1')):
                pts = ' '.join(f'{sx((r[0] - ANCHOR) / 1e9):.1f},{sy(float(r[key]) - (1000 if key == 2 else 0)):.1f}' for r in series[name])
                parts.append(f'<polyline class="{cls}" points="{pts}"/>')
            panels.append('\n'.join(parts))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {2 * W + 20} {30 + 3 * (H + 30)}" font-family="sans-serif">\n'
            '<style>.t{font-size:11px;font-weight:bold}.a{font-size:9px;fill:#555}.lim{stroke:#999;stroke-dasharray:3 3}'
            '.b0{fill:none;stroke:#7f8c8d;stroke-width:1.3}.b1{fill:none;stroke:#c0392b;stroke-width:1.3}</style>\n'
            '<text x="8" y="16" font-size="11">Grigio: baseline skew 0 (E3B-4 PRIMARY). Rosso: skew 0,30. Tratteggio: rapporto massimo 0,9 / P&amp;L zero.</text>\n'
            + '\n'.join(panels) + '\n</svg>\n')


if __name__ == '__main__':
    results = Path(sys.argv[1])
    (results / 'PAIRED_TABLES.md').write_text(tables(results), encoding='utf-8', newline='\n')
    (results / 'INVENTORY_EQUITY.svg').write_text(svg(results), encoding='utf-8', newline='\n')
    print('written')
