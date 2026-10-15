"""Deterministic tables (Italian) and two SVG charts for ER05-RCA-01 (presentation only).

    python -B -s -m research.ER05_RCA01_COMMON_CAUSE.present <results dir>
"""
import json
from pathlib import Path
import sys

MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
TIMING = ('TIMING_FAST', 'PRIMARY', 'TIMING_SLOW')
OFFSET = dict(TIMING_FAST='T500', PRIMARY='T1000', TIMING_SLOW='T2000')
OUTCOMES = ('REJECTED', 'UNFILLED_CANCELLED', 'PARTIAL_CANCELLED', 'FILLED')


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
    text = f"{fmt(stats['mean'], d)} (n={stats['n']}, b={stats['blocks']})"
    return text + (f" [{fmt(stats['ci95'][0], d)}; {fmt(stats['ci95'][1], d)}]" if stats.get('ci95') else ' n.i.')


def diff(c, d=3):
    if not c or c.get('difference') is None:
        return 'n/d'
    return fmt(c['difference'], d) + (f" [{fmt(c['ci95'][0], d)}; {fmt(c['ci95'][1], d)}]" if c.get('ci95') else ' n.i.')


def rho(x):
    return 'n/d' if not x else f"{x['rho']:.2f} (n={x['n']})"


def load(results, run, market):
    return json.loads((Path(results) / 'runs' / run / market / 'RCA.json').read_text(encoding='utf-8'))


def tables(results):
    ev = json.loads((Path(results) / 'EVALUATION.json').read_text(encoding='utf-8'))
    p = {m: load(results, 'PRIMARY', m) for m in MARKETS}
    out = ['# ER05-RCA-01 — Tabelle', '',
           'Generato da `present.py`. bps sul prezzo dell\'ordine; segni come in PROTOCOL.json (deterioramento > 0 = la quota è diventata '
           'meno conveniente per Stark). IC 95% da bootstrap a blocchi di 300 s; "n.i." = gruppo non inferenziale; b = blocchi. '
           'Una sola acquisizione: descrittivo, retrospettivo, non fuori campione.', '']
    out += ['## 1. Invarianti', '', '| Run | ' + ' | '.join(MARKETS) + ' |', '|---|---|---|---|---|']
    for run in TIMING:
        out.append(f'| {run} | ' + ' | '.join('PASS' if all(v == 0 for v in ev['invariants'][f'{run}/{m}'].values()) else 'FAIL' for m in MARKETS) + ' |')

    out += ['', '## 2. Tempi (PRIMARY, ms)', '',
            '| Mercato | Età informazione locale (mediana / p90) | Età ticker (mediana) | Variazione R−S (p10 / p90) | Età venue all\'arrivo (mediana) | Decisione→arrivo | Età in book (mediana) | Ritardo feedback | Feedback→decisione successiva (mediana) |',
            '|---|---|---:|---|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        t = p[m]['timing']
        out.append(f"| {m} | {t['information_age_ms']['median']} / {t['information_age_ms']['p90']} | {t['ticker_age_ms']} | "
                   f"{t['rs_variation_ms']['p10']} / {t['rs_variation_ms']['p90']} | {t['venue_information_age_at_arrival_ms']} | "
                   f"{t['decision_to_arrival_ms']} | {t['resting_age_ms']} | {fmt(t['feedback_delay_ms'], 0)} | {fmt(t['feedback_to_next_decision_ms'], 0)} |")
    out += ['', 'Identificato (solo clock locale): età dell\'informazione. Variazione R−S: identificata solo come variazione, non separabile '
            'in ritardo, offset e deriva. Dipendente dallo scenario: tutto ciò che mescola clock locale e venue.', '']

    out += ['## 3. Ordini per esito (PRIMARY, medie)', '',
            '| Mercato | Esito | Ordini | Edge alla decisione | Edge all\'arrivo | Deterioramento | |Spostamento| | Variazione competitività | Distanza dal touch alla decisione | Deterioramento in book | Età in book (ms) | Età informazione (ms) |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        for o in OUTCOMES:
            b = p[m]['by_outcome'][o]
            out.append(f"| {m} | {o} | {b['n']} | {fmt(b['edge_dec_bps'])} | {fmt(b['edge_arr_bps'])} | {fmt(b['deterioration_bps'], 3)} | "
                       f"{fmt(b['abs_displacement_bps'], 3)} | {fmt(b['competitiveness_change_bps'], 3)} | {fmt(b['touch_gap_dec_bps'])} | "
                       f"{fmt(b['resting_deterioration_bps'], 3)} | {fmt(b['resting_age_ms'], 0)} | {fmt(b['information_age_ms'], 0)} |")

    out += ['', '## 4. Sensibilità allo scenario temporale (sensibilità, non campioni indipendenti)', '',
            '| Mercato | Scenario | Età venue all\'arrivo (mediana ms) | Età informazione locale (mediana ms) | Ordini | Tasso di reject | |Spostamento| medio | Deterioramento medio | Quota buchi ciclo di vita | Quota buchi replace | Fill | B (bps turnover) | P&L |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        for run in TIMING:
            s = ev['scenario_sensitivity'][m][run]
            out.append(f"| {m} | {OFFSET[run]} | {s['median_venue_information_age_at_arrival_ms']} | {s['median_information_age_ms']} | {s['orders']} | "
                       f"{fmt(s['reject_rate'], 3)} | {fmt(s['mean_abs_displacement_bps'], 3)} | {fmt(s['mean_deterioration_bps'], 3)} | "
                       f"{fmt(s['lifecycle_share'], 3)} | {fmt(s['replace_gap_share'], 3)} | {s['fills']} | {fmt(s['B_bps'])} | {fmt(s['pnl'])} |")

    out += ['', '## 5. Ipotesi: test per mercato (PRIMARY)', '',
            '### H1 freschezza — terzile alto meno basso dell\'età dell\'informazione', '',
            '| Mercato | Bordi terzili (ms) | Δ tasso di reject | Δ deterioramento (bps) |', '|---|---|---|---|']
    for m in MARKETS:
        h = p[m]['H1']
        out.append(f"| {m} | {h['age_tercile_edges_ms']} | {diff(h['reject_rate'], 4)} | {diff(h['deterioration'])} |")
    out += ['', '### H2 esposizione — fill con informazione fresca (terzile basso)', '',
            '| Mercato | Fill freschi | Deterioramento in book (= −B per unità) | Markout 5 s | Tutti i fill, deterioramento in book |', '|---|---:|---|---|---|']
    for m in MARKETS:
        h = p[m]['H2']
        out.append(f"| {m} | {h['fresh_fills']} | {ci(h['resting_deterioration'])} | {ci(h['markout_5s'])} | {ci(h['all_fills_resting_deterioration'])} |")
    out += ['', '### H3 ciclo di vita', '',
            '| Mercato | Quota buchi | Buchi − coperti, markout maker 5 s al print | Appaiato lato×blocco (celle) | T500 / T2000 punto | Rifiutati − accettati, deterioramento | Primo-dopo-buco − continui, deterioramento in book dei fill |',
            '|---|---:|---|---|---|---|---|']
    for m in MARKETS:
        h = ev['hypotheses']['H3']['markets'][m]
        mt = h['matched']
        o = h['other_timing_point_estimates']
        out.append(f"| {m} | {fmt(h['share'], 3)} | {diff(dict(difference=h['difference'], ci95=h['ci95']), 2)} | {fmt(mt['difference'])} ({mt['cells']}) | "
                   f"{fmt(o['TIMING_FAST'])} / {fmt(o['TIMING_SLOW'])} | {diff(h['reject_vs_accepted_deterioration'], 2)} | {diff(h['first_after_gap_vs_continuous'], 2)} |")
    out += ['', '### H4 feedback d\'inventario (APR, PAID)', '',
            '| Mercato | Quota D dei termini negativi | Edge BID esposto − piatto (bps, mediane) | Ordini BID esposti / piatti | Quota notional BID "cieca" | Canale |', '|---|---:|---:|---|---:|---|']
    for m, h in ev['hypotheses']['H4']['markets'].items():
        out.append(f"| {m} | {fmt(h['D_share_of_negative'])} | {fmt(h['bid_edge_exposed_minus_flat_bps'])} | {h['bid_orders_exposed']} / {h['bid_orders_flat']} | "
                   f"{fmt(h['blind_bid_notional_share'])} | {h['channel']} |")
    out += ['', '### H5 regime e H6 condizioni migliori — markout 5 s dei fill', '',
            '| Mercato | Volatilità LOW | MID | HIGH | ρ deriva–Δ esposizione per blocco | Condizioni migliori (fresco, continuo, vol LOW/MID) |', '|---|---|---|---|---|---|']
    for m in MARKETS:
        v = p[m]['H5']['markout_5s_by_volatility']
        out.append(f"| {m} | {ci(v['LOW'])} | {ci(v['MID'])} | {ci(v['HIGH'])} | {rho(p[m]['H5']['drift_vs_exposure_change'])} | {ci(p[m]['H6']['markout_5s'])} |")
    out += ['', '### H7 componente dominante (EXE-01, PRIMARY)', '', '| Mercato | B | C | D | Dominante |', '|---|---:|---:|---:|---|']
    for m in MARKETS:
        c = p[m]['pnl_components_quote']
        out.append(f"| {m} | {fmt(c['B'])} | {fmt(c['C'])} | {fmt(c['D'])} | {ev['hypotheses']['H7']['dominant_component'][m]} |")

    out += ['', '## 6. Relazioni tra meccanismi (Stage D, descrittive; ρ di Spearman, blocchi da 300 s salvo indicazione)', '',
            '| Relazione | ' + ' | '.join(MARKETS) + ' |', '|---|---|---|---|---|']
    labels = [('age_vs_reject', 'Età informazione ↔ reject (ordini)'), ('age_vs_deterioration', 'Età informazione ↔ deterioramento (ordini)'),
              ('realized_variation_vs_reject_rate', 'Variazione realizzata ↔ tasso di reject'), ('realized_variation_vs_cancels', 'Variazione realizzata ↔ cancellazioni'),
              ('reject_rate_vs_lifecycle_share', 'Tasso di reject ↔ quota buchi ciclo di vita'), ('ask_base_gap_vs_exposure_change', 'ASK assente per base ↔ Δ esposizione'),
              ('ratio_vs_next60s_bid_fill_share', 'Rapporto d\'inventario → quota BID dei fill nei 60 s successivi'),
              ('realized_variation_vs_B', 'Variazione realizzata ↔ B (blocchi con fill)'), ('drift_vs_B', 'Deriva ↔ B (blocchi con fill)')]
    for key, label in labels:
        out.append(f'| {label} | ' + ' | '.join(rho(p[m]['stage_d'][key]) for m in MARKETS) + ' |')
    out += ['', '| Mercato | Terzile di deterioramento all\'arrivo | Ordini accettati | Tasso di fill | Quota THROUGH dei fill |', '|---|---|---:|---:|---:|']
    for m in MARKETS:
        for t, g in p[m]['stage_d']['deterioration_tercile_vs_fill'].items():
            out.append(f"| {m} | {t} | {g['n']} | {fmt(g['fill_rate'], 4)} | {fmt(g['through_share'], 3)} |")
    out += ['', '| Mercato | Età della quota al fill: LOW | MID | HIGH (markout 5 s) |', '|---|---|---|---|']
    for m in MARKETS:
        q = p[m]['stage_d']['markout_by_quote_age'] or {}
        out.append(f"| {m} | {ci(q.get('LOW'))} | {ci(q.get('MID'))} | {ci(q.get('HIGH'))} |")

    out += ['', '## 7. Verdetti, classificazione e prossimo esperimento', '', '| Ipotesi | Verdetto |', '|---|---|']
    for k, h in ev['hypotheses'].items():
        out.append(f"| {k} | **{h['verdict']}** |")
    out += ['', f"Classificazione: **`{ev['classification']}`** ({ev['classification_trace']}).",
            f"Prossimo esperimento: **`{ev['next_experiment']}`** ({ev['next_experiment_trace']}).", '',
            '## 8. Mappa dei meccanismi', '', '| Collegamento | Etichette | Evidenza |', '|---|---|---|']
    for link in ev['mechanism_map']:
        out.append(f"| {link['link']} | {', '.join(link['labels'])} | {link['evidence']} |")
    return '\n'.join(out) + '\n'


def scenario_svg(results):
    ev = json.loads((Path(results) / 'EVALUATION.json').read_text(encoding='utf-8'))
    panels = [('reject_rate', 'Tasso di reject', 1.0), ('lifecycle_share', 'Quota buchi di ciclo di vita', 1.0), ('B_bps', 'B (bps del turnover)', 1.0)]
    colours = dict(APR='#c0392b', PAID='#8e44ad', SMART='#16a085', ETH='#2c3e50')
    W, H = 250, 170
    parts = []
    for i, (key, title, _) in enumerate(panels):
        x0 = 10 + i * (W + 25)
        series = {m: [ev['scenario_sensitivity'][m][run][key] for run in TIMING] for m in MARKETS}
        if key == 'B_bps':
            series = {'ETH': series['ETH'], 'SMART': series['SMART']}
        values = [v for s in series.values() for v in s if v is not None]
        lo_, hi_ = min(values + [0]), max(values + [0])
        sx = lambda j: x0 + 40 + j * (W - 60) / 2
        sy = lambda v: 40 + (H - 70) * (hi_ - v) / ((hi_ - lo_) or 1)
        parts.append(f'<text x="{x0 + 40}" y="24" class="t">{title}</text>')
        parts.append(f'<line x1="{sx(0)}" y1="{sy(0):.1f}" x2="{sx(2)}" y2="{sy(0):.1f}" class="z"/>')
        parts.append(f'<text x="{x0}" y="{sy(hi_) + 4:.1f}" class="a">{hi_:.2f}</text><text x="{x0}" y="{sy(lo_) + 4:.1f}" class="a">{lo_:.2f}</text>')
        for j, run in enumerate(TIMING):
            parts.append(f'<text x="{sx(j) - 14:.1f}" y="{H - 10}" class="a">{OFFSET[run]}</text>')
        for m, s in series.items():
            pts = ' '.join(f'{sx(j):.1f},{sy(v):.1f}' for j, v in enumerate(s) if v is not None)
            parts.append(f'<polyline points="{pts}" fill="none" stroke="{colours[m]}" stroke-width="1.6"/>')
            parts.append(f'<text x="{sx(2) + 4:.1f}" y="{sy(s[-1]) + 3:.1f}" class="a" fill="{colours[m]}">{m}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {3 * (W + 25) + 10} {H + 30}" font-family="sans-serif">\n'
            '<style>.t{font-size:11px;font-weight:bold}.a{font-size:9px}.z{stroke:#bbb;stroke-dasharray:3 3}</style>\n'
            f'<text x="10" y="{H + 22}" font-size="10">Scenari temporali dichiarati (ancoraggio 500/1000/2000 ms): sensibilità, non campioni indipendenti. '
            'Reject e buchi crescono con l\'ancoraggio; B di ETH no.</text>\n' + '\n'.join(parts) + '\n</svg>\n')


def map_svg(results):
    ev = json.loads((Path(results) / 'EVALUATION.json').read_text(encoding='utf-8'))
    colour = dict(SOFTWARE_CAUSAL_MECHANISM='#2e86c1', TEMPORALLY_ORDERED_ASSOCIATION='#27ae60', SCENARIO_DEPENDENT='#e67e22',
                  CONTRADICTED='#c0392b', REAL_WORLD_EVIDENCE_REQUIRED='#7f8c8d', COUNTERFACTUAL_REPLAY_REQUIRED='#7f8c8d', NOT_EVALUABLE='#7f8c8d')
    rows = []
    for i, link in enumerate(ev['mechanism_map']):
        y = 40 + i * 30
        rows.append(f'<text x="10" y="{y}" class="l">{link["link"].replace("->", "→")}</text>')
        x = 420
        for label in link['labels']:
            w = 7 * len(label) + 10
            rows.append(f'<rect x="{x}" y="{y - 12}" width="{w}" height="16" rx="3" fill="{colour[label]}"/>'
                        f'<text x="{x + 5}" y="{y}" class="b">{label}</text>')
            x += w + 6
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1180 {60 + 30 * len(ev["mechanism_map"])}" font-family="sans-serif">\n'
            '<style>.l{font-size:11px}.b{font-size:10px;fill:#fff}</style>\n'
            f'<text x="10" y="18" font-size="12" font-weight="bold">ER05-RCA-01 — mappa dei meccanismi ({ev["classification"]})</text>\n'
            + '\n'.join(rows) + '\n</svg>\n')


if __name__ == '__main__':
    results = Path(sys.argv[1])
    (results / 'TABLES.md').write_text(tables(results), encoding='utf-8', newline='\n')
    (results / 'SCENARIO_SENSITIVITY.svg').write_text(scenario_svg(results), encoding='utf-8', newline='\n')
    (results / 'MECHANISM_MAP.svg').write_text(map_svg(results), encoding='utf-8', newline='\n')
    print('written')
