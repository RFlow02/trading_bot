"""Deterministic tables (Italian) and one SVG for ER05-EXE-01 (presentation only).

    python -B -s -m research.ER05_EXE01_EXECUTION_EDGE_DIAGNOSIS.present <results dir>
"""
import json
from pathlib import Path
import sys

MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
TIMING = ('TIMING_FAST', 'PRIMARY', 'TIMING_SLOW')


def fmt(v, d=2):
    if v is None:
        return 'n/d'
    try:
        return f'{float(v):.{d}f}'
    except (TypeError, ValueError):
        return str(v)


def ci(stats, d=2):
    if not stats or stats.get('mean') is None:
        return 'n/d'
    text = f"{fmt(stats['mean'], d)} (n={stats['n']}, blocchi={stats['blocks']})"
    return text + (f" [{fmt(stats['ci95'][0], d)}; {fmt(stats['ci95'][1], d)}]" if stats.get('ci95') else ' non inferenziale')


def load(results, run, market):
    path = Path(results) / 'runs' / run / market / 'DIAGNOSIS.json'
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else None


def tables(results):
    ev = json.loads((Path(results) / 'EVALUATION.json').read_text(encoding='utf-8'))
    p = {m: load(results, 'PRIMARY', m) for m in MARKETS}
    out = ['# ER05-EXE-01 — Tabelle', '',
           'Generato da `present.py` da `DIAGNOSIS.json` ed `EVALUATION.json`. PRIMARY = T1000, fee maker 0. bps = punti base del notional '
           'dei fill salvo indicazione. Tutto è condizionale al modello di matching e di timing dichiarato; un mercato, una sessione di due ore.', '']

    out += ['## 1. Invarianti e strumento open-loop', '', '| Run | APR | PAID | SMART | ETH |', '|---|---|---|---|---|']
    for run in ('PRIMARY', 'TIMING_FAST', 'TIMING_SLOW', 'FEE_STRESS'):
        out.append(f'| {run} | ' + ' | '.join(ev['invariants'].get(f'{run}/{m}', 'MANCANTE') for m in MARKETS) + ' |')
    out += ['', '| Mercato | Strumento | Ordini con coda nota / sconosciuta all\'arrivo | di cui coda nota vuota | Print al nostro prezzo: fill / coda davanti / coda sconosciuta | Coda davanti ÷ print (mediana) |',
            '|---|---|---|---:|---|---:|']
    for m in MARKETS:
        r = ev['reexecution'][m]
        if r.get('instrument') in (None, 'NOT_RUN'):
            out.append(f'| {m} | non eseguito | | | | |')
            continue
        q, a = r['queue_at_arrival'], r['at_price_prints']
        out.append(f"| {m} | {r['instrument']} | {q.get('KNOWN', 0)} / {q.get('UNKNOWN', 0)} | {r['queue_known_empty_at_arrival']} | "
                   f"{a.get('FILLED', 0)} / {a.get('QUEUE_AHEAD', 0)} / {a.get('UNKNOWN_QUEUE', 0)} | {fmt(r['queue_ahead_over_print_median'])} |")

    out += ['', '## 2. Fill per meccanismo e decomposizione esatta (PRIMARY)', '',
            'A = vantaggio della quota all\'arrivo; B = movimento arrivo→fill (selezione); C = movimento 5 s dopo il fill; D = rivalutazione successiva fino al mark finale. A+B+C+D−fee = P&L (identità esatta).', '',
            '| Mercato | Classe | Fill | Notional | A | B | C | D | Totale (USDT) | Totale bps | Markout 5 s al nostro prezzo (bps) |', '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for m in MARKETS:
        rows = [('tutti', p[m]['totals'])] + [(k, v) for k, v in p[m]['sensitivity']['fill_class'].items()]
        for name, c in rows:
            q = c['quote']
            out.append(f"| {m} | {name} | {c['fills']} | {fmt(c['notional'])} | {fmt(q['A'])} | {fmt(q['B'])} | {fmt(q['C'])} | {fmt(q['D'])} | "
                       f"{fmt(q['total'])} | {fmt(c['bps']['total'])} | {ci(c['markout_5s'])} |")

    out += ['', '## 3. Sensibilità descrittive dei fill (PRIMARY, bps del notional del gruppo)', '']
    labels = dict(side='Lato', level='Livello della scala', age_bucket='Età all\'esecuzione (ms)', distance_bucket='Distanza dal touch all\'arrivo',
                  trend='Trend 300 s rispetto al lato', volatility='Terzile di volatilità 300 s', class_x_side='Classe × lato')
    for key, label in labels.items():
        out += [f'### {label}', '', '| Mercato | Gruppo | Fill | Notional | Totale | A | B | C | D |', '|---|---|---:|---:|---:|---:|---:|---:|---:|']
        for m in MARKETS:
            for g, c in p[m]['sensitivity'][key].items():
                b = c['bps']
                out.append(f"| {m} | {g} | {c['fills']} | {fmt(c['notional'])} | {fmt(b['total'])} | {fmt(b['A'])} | {fmt(b['B'])} | {fmt(b['C'])} | {fmt(b['D'])} |")
        out.append('')

    out += ['## 4. Ogni trade nativo della sessione (PRIMARY)', '',
            '| Mercato | Trade | Fill THROUGH | Fill AT_PRICE | AT_PRICE coda sconosciuta | AT_PRICE coda davanti | Non raggiunti | Nessun ordine attivo | Quota buchi di ciclo di vita |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        o = p[m]['opportunity']
        c = o['by_class']
        out.append(f"| {m} | {o['session_trades']} | {c.get('FILLED_THROUGH', 0)} | {c.get('FILLED_AT_PRICE', 0)} | {c.get('AT_PRICE_UNKNOWN_QUEUE', 0)} | "
                   f"{c.get('AT_PRICE_QUEUE_AHEAD', 0)} | {c.get('NOT_REACHED', 0)} | {c.get('NO_ACTIVE_ORDER', 0)} | {fmt(o['lifecycle_share_of_all_trades'], 3)} |")
    out += ['', '| Mercato | Causa dell\'assenza di ordini sul lato colpito | Trade |', '|---|---|---:|']
    for m in MARKETS:
        for k, n in sorted(p[m]['opportunity']['no_active_causes'].items(), key=lambda x: -x[1]):
            out.append(f'| {m} | {k} | {n} |')

    out += ['', '## 5. Evidenza di selezione: markout a 5 s (bps, pesati per notional)', '',
            'Al nostro prezzo per gli eventi raggiunti; al prezzo del print per tutti i trade. Non è P&L: nessun fill viene inventato.', '',
            '| Mercato | Fill THROUGH | Fill AT_PRICE | AT_PRICE coda sconosciuta | AT_PRICE coda davanti | Tutti gli eventi raggiunti | Solo eventi AT_PRICE |', '|---|---|---|---|---|---|---|']
    for m in MARKETS:
        k = p[m]['opportunity']['markout_order_5s']
        out.append(f"| {m} | {ci(k['FILLED_THROUGH'])} | {ci(k['FILLED_AT_PRICE'])} | {ci(k['AT_PRICE_UNKNOWN_QUEUE'])} | {ci(k['AT_PRICE_QUEUE_AHEAD'])} | "
                   f"{ci(p[m]['reached_all_markout_5s'])} | {ci(p[m]['at_price_all_markout_5s'])} |")
    out += ['', '| Mercato | AT_PRICE omessi − THROUGH (bps) | IC 95% | Appaiato lato×blocco (celle) | Limite statico omessi (USDT) | P&L (USDT) |', '|---|---:|---|---|---:|---:|']
    for m in MARKETS:
        c = p[m]['omitted_at_price_vs_through']
        mt = c['matched_side_block']
        out.append(f"| {m} | {fmt(c['difference'])} | {'n/d' if not c['ci95'] else fmt(c['ci95'][0]) + '; ' + fmt(c['ci95'][1])} | "
                   f"{fmt(mt['difference'])} ({mt['cells']}) | {fmt(c['static_bound_quote'], 3)} | {fmt(p[m]['totals']['quote']['total'])} |")
    out += ['', '| Mercato | Ordini incrociati dal top, mai riempiti dopo | poi riempiti | Mai riempiti ÷ ordini con fill | Markout 5 s mai riempiti | Limite statico mai riempiti (USDT) |', '|---|---:|---:|---:|---|---:|']
    for m in MARKETS:
        x = p[m]['passive_crosses']
        out.append(f"| {m} | {x['by_class'].get('CROSSED_NEVER_FILLED', 0)} | {x['by_class'].get('CROSSED_THEN_FILLED', 0)} | {fmt(x['never_filled_over_filled_orders'])} | "
                   f"{ci(x['never_filled_markout_5s'])} | {fmt(x['never_filled_static_bound_quote'], 3)} |")
    out += ['', '| Mercato | Tutti i trade, al print | Tutti i trade, al touch | Buchi di ciclo di vita, al print | Buchi di ciclo di vita, al touch | Altre assenze, al print |', '|---|---|---|---|---|---|']
    for m in MARKETS:
        r = ev['robustness'][m]
        out.append(f"| {m} | {ci(r['all_trades_print'])} | {ci(r['all_trades_touch'])} | {ci(r['lifecycle_print'])} | {ci(r['lifecycle_touch'])} | {ci(r['no_active_other_causes'])} |")

    out += ['', '## 6. Break-even (PRIMARY, aritmetica statica sulla traccia fissa)', '',
            '| Mercato | Turnover | P&L | Gap (bps) | A | B | C | D | Fee | Mezzo spread mediano (bps) | Gap ÷ mezzo spread |', '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        b = p[m]['breakeven']
        t = b['per_turnover_bps']
        hs = b['median_half_spread_bps']
        out.append(f"| {m} | {fmt(b['turnover'])} | {fmt(b['total_pnl'])} | {fmt(b['gap_bps'])} | {fmt(t['A'])} | {fmt(t['B'])} | {fmt(t['C'])} | {fmt(t['D'])} | "
                   f"{fmt(t['fees'])} | {fmt(hs, 3)} | {fmt(b['gap_bps'] / hs if hs else None, 1)} |")
    out += ['', '| Mercato | FEE_STRESS: fill | Turnover | P&L | Fee (bps) | Gap (bps) |', '|---|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        f = load(results, 'FEE_STRESS', m)
        b = f['breakeven']
        out.append(f"| {m} | {f['totals']['fills']} | {fmt(b['turnover'])} | {fmt(b['total_pnl'])} | {fmt(b['per_turnover_bps']['fees'])} | {fmt(b['gap_bps'])} |")

    out += ['', '## 7. Dipendenza dallo scenario di timing', '',
            '| Mercato | Scenario | Fill | Quota THROUGH | P&L | Totale bps | A | B | C | D | Quota buchi ciclo di vita | AT_PRICE omessi − THROUGH | Tutti raggiunti, 5 s |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|']
    for m in MARKETS:
        for run in TIMING:
            d = load(results, run, m)
            if d is None:
                out.append(f'| {m} | {run} | mancante | | | | | | | | | | |')
                continue
            b = d['totals']['bps']
            out.append(f"| {m} | {run} | {d['totals']['fills']} | {fmt(d['through_share'], 3)} | {fmt(d['totals']['quote']['total'])} | {fmt(b['total'])} | "
                       f"{fmt(b['A'])} | {fmt(b['B'])} | {fmt(b['C'])} | {fmt(b['D'])} | {fmt(d['opportunity']['lifecycle_share_of_all_trades'], 3)} | "
                       f"{fmt(d['omitted_at_price_vs_through']['difference'])} | {ci(d['reached_all_markout_5s'])} |")

    out += ['', '## 8. Ipotesi H1–H6 e decisione preregistrata', '', '| Ipotesi | Esito |', '|---|---|']
    names = dict(H1='H1 accumulo di inventario', H2='H2 asimmetria del portafoglio iniziale', H3='H3 posizionamento delle quote',
                 H4='H4 ciclo di vita degli ordini', H5='H5 selezione del modello di esecuzione', H6='H6 nessun edge sufficiente')
    for k, label in names.items():
        h = ev['hypotheses'][k]
        extra = f" ({', '.join(h['direction'])})" if h.get('direction') else (f" — {h['note']}" if h.get('note') else '')
        out.append(f"| {label} | **{h['verdict']}**{extra} |")
    out += ['', f"**Decisione preregistrata: `{ev['decision']}`.**", ''] + [f'- {t}' for t in ev['decision_trace']] + ['']
    return '\n'.join(out)


def svg(results):
    W, H = 300, 120
    parts = []
    for i, m in enumerate(MARKETS):
        d = load(results, 'PRIMARY', m)
        values = [(k, d['breakeven']['per_turnover_bps'][k]) for k in ('A', 'B', 'C', 'D')] + [('P&L', -d['breakeven']['gap_bps'])]
        scale = max(abs(v) for _, v in values) or 1
        x0, y0 = (i % 2) * (W + 20), 30 + (i // 2) * (H + 40)
        mid = x0 + 40 + (W - 50) / 2
        parts.append(f'<text x="{x0 + 40}" y="{y0 - 6}" class="t">{m}/USDT — bps del turnover (scala propria)</text>')
        parts.append(f'<line x1="{mid:.1f}" y1="{y0}" x2="{mid:.1f}" y2="{y0 + H - 10}" class="z"/>')
        for j, (k, v) in enumerate(values):
            y = y0 + j * 22
            w = (W - 50) / 2 * abs(v) / scale
            x = mid if v >= 0 else mid - w
            cls = 'p' if v >= 0 else 'n'
            parts.append(f'<text x="{x0}" y="{y + 13}" class="a">{k}</text><rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="16" class="{cls}"/>'
                         f'<text x="{mid + (4 if v < 0 else -4):.1f}" y="{y + 12}" class="a" text-anchor="{"start" if v < 0 else "end"}">{v:.2f}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {2 * W + 20} {30 + 2 * (H + 40)}" font-family="sans-serif">\n'
            '<style>.t{font-size:11px;font-weight:bold}.a{font-size:10px;fill:#333}.z{stroke:#999}.p{fill:#2e86c1}.n{fill:#c0392b}</style>\n'
            '<text x="8" y="14" font-size="11">A quota all\'arrivo, B selezione arrivo→fill, C 5 s dopo il fill, D detenzione fino al mark finale. PRIMARY, identità esatta.</text>\n'
            + '\n'.join(parts) + '\n</svg>\n')


if __name__ == '__main__':
    results = Path(sys.argv[1])
    (results / 'TABLES.md').write_text(tables(results), encoding='utf-8', newline='\n')
    (results / 'DECOMPOSITION.svg').write_text(svg(results), encoding='utf-8', newline='\n')
    print('written')
