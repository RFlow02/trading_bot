"""Deterministic Italian tables for ER05-SIM-01 (presentation only).

    python -B -s -m research.ER05_SIM01_SIMULATOR_CONSISTENCY.present <results dir>
"""
import json
from pathlib import Path
import sys

MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
POSITIONS = ('AT_TOUCH', 'BEYOND_TOUCH', 'INSIDE_SPREAD', 'OPPOSITE_SIDE')


def fmt(v, d=2):
    if v is None:
        return 'n/d'
    try:
        return f'{float(v):.{d}f}'
    except (TypeError, ValueError):
        return str(v)


def pct(v):
    return 'n/d' if v is None else f'{100 * float(v):.1f}%'


def tables(results):
    ev = json.loads((Path(results) / 'EVALUATION.json').read_text(encoding='utf-8'))
    s = {m: json.loads((Path(results) / 'runs' / m / 'SIM.json').read_text(encoding='utf-8')) for m in MARKETS}
    out = ['# ER05-SIM-01 — Tabelle', '', 'Generato da `present.py`. PRIMARY E3B-4, catalogo E2A. Tempi in ms, tutti nel dominio exchange '
           '(identificati senza scenario). Una sola acquisizione di due ore; descrittivo.', '']
    out += ['## A. Allineamento book–trade', '', '### A1 Posizione di ogni print rispetto al top che Paper possiede in quell\'istante', '',
            '| Mercato | Print | Al touch | Oltre il touch | Dentro lo spread | Oltre il touch opposto | Dentro + opposto | Top di Paper più vecchio di 1000 ms |',
            '|---|---:|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        a = s[m]['A']
        p = a['positions']['paper']
        out.append(f"| {m} | {a['trades']} | " + ' | '.join(f"{p.get(k, 0)} ({pct(p.get(k, 0) / a['trades'])})" for k in POSITIONS)
                   + f" | {pct(a['inside_or_opposite_vs_paper_top'])} | {pct(a['paper_top_stale_share'])} |")
    out += ['', 'Owned top e ticker top danno conteggi identici (TABLES non li ripete): le due sorgenti non sono indipendenti.', '',
            '### A2 Riflesso del trade nella depth al suo livello (finestra 2000 ms)', '',
            '| Mercato | Riflesso | Non diminuito | Nessun aggiornamento | Livello assente prima del trade | Ritardo del riflesso p10 / mediana / p90 / max | Nessun aggiornamento ÷ print su livello esistente |',
            '|---|---:|---:|---:|---:|---|---:|']
    for m in MARKETS:
        a = s[m]['A']
        r, l = a['reflection'], a['reflection_lag_ms']
        out.append(f"| {m} | {r.get('REFLECTED', 0)} | {r.get('NOT_DECREASED', 0)} | {r.get('NO_UPDATE', 0)} | {r.get('LEVEL_ABSENT', 0)} | "
                   f"{l['p10']} / {l['median']} / {l['p90']} / {l['max']} | {pct(a['no_update_share_of_existing_level'])} |")
    out += ['', '### A3 Pubblicazione', '', '| Mercato | Ritardo di pubblicazione dei trade (mediana / p90) | Intervallo tra pubblicazioni della depth (mediana / p90) |', '|---|---|---|']
    for m in MARKETS:
        a = s[m]['A']
        out.append(f"| {m} | {a['trade_publication_delay_ms']['median']} / {a['trade_publication_delay_ms']['p90']} | "
                   f"{a['depth_publication_interval_ms']['median']} / {a['depth_publication_interval_ms']['p90']} |")
    out += ['', '## B. Impatto dei nostri ordini', '',
            '| Mercato | Fill | Fill ÷ print (mediana) | Fill che assorbono l\'intero print | Ordine ÷ quantità al touch (mediana) | Ordine ÷ livello al nostro prezzo all\'arrivo (mediana) | Arrivi su livello vuoto | Notional in sweep accorciati | Spostamento medio della fine sweep (bps) | C dei fill accorciati (USDT) | Limite statico della distorsione di C (USDT) |',
            '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        b = s[m]['B']
        out.append(f"| {m} | {b['fills']} | {fmt(b['fill_over_print_median'])} | {pct(b['whole_print_absorbed_share'])} | {fmt(b['order_over_touch_median'])} | "
                   f"{fmt(b['order_over_level_at_arrival_median'])} | {pct(b['arrivals_at_empty_level_share'])} | {pct(b['sweep_shortened_notional_share'])} | "
                   f"{fmt(b['shift_bps_weighted_mean'])} | {fmt(b['C_of_shortened_fills_quote'])} | {fmt(b['static_C_bias_bound_quote'])} |")
    c = ev['C']
    out += ['', '## C. Completezza', '', '| Controllo | Esito |', '|---|---|',
            f"| Trasporto e recorder della cattura (stato {c['capture']['status']}, recuperi {c['capture']['recovery_attempts']}, "
            f"breaker {c['capture']['breaker_trips']}, eventi persi {c['capture']['dropped']}, rifiutati {c['capture']['rejected']}) | **{c['transport']}** |",
            f"| Coerenza trade–depth (A2, nessun aggiornamento ≥ 10% dei print su livello esistente) | **{c['content']}** |",
            f"| Completezza del feed dichiarata dalla cattura | {c['capture']['feed_completeness']} |", '',
            '## D. Coerenza dei reject maker', '',
            '| Mercato | Arrivi | Rifiutati | Top usato da Paper (owned / ticker / ?) | Entrambe le sorgenti fresche | Disaccordo | Owned e ticker in disaccordo sull\'incrocio | Fill entro 100 ms dall\'arrivo | Loro P&L (USDT) | Quota del |P&L| |',
            '|---|---:|---:|---|---:|---:|---:|---:|---:|---:|']
    for m in MARKETS:
        d = s[m]['D']
        src = d['paper_top_source']
        out.append(f"| {m} | {d['arrivals']} | {d['status'].get('CROSSED', 0)} | {src.get('OWNED', 0)} / {src.get('TICKER', 0)} / {src.get('UNKNOWN', 0)} | "
                   f"{d['both_sources_fresh']} | {d['disagree']} | {pct(d['owned_vs_ticker_cross_mismatch'])} | {d['pickoff_fills']} | "
                   f"{fmt(d['pickoff_pnl_quote'])} | {pct(d['pickoff_share_of_abs_pnl'])} |")
    out += ['', '## Verdetti preregistrati', '', '| Audit | Verdetto | Mercati oltre soglia |', '|---|---|---|']
    for key, label in (('A', 'A allineamento book–trade'), ('B', 'B impatto'), ('D', 'D reject maker')):
        hits = [m for m, x in ev[key]['markets'].items() if x['material']]
        out.append(f"| {label} | **{ev[key]['verdict']}** | {', '.join(hits) or '—'} |")
    out.append(f"| C completezza | trasporto **{c['transport']}**, contenuto **{c['content']}** | "
               f"{', '.join(m for m in MARKETS if (s[m]['A']['no_update_share_of_existing_level'] or 0) >= 0.10) or '—'} |")
    out += ['', f"**Esito complessivo: `{ev['overall']}`.**", '']
    return '\n'.join(out)


if __name__ == '__main__':
    results = Path(sys.argv[1])
    (results / 'TABLES.md').write_text(tables(results), encoding='utf-8', newline='\n')
    print('written')
