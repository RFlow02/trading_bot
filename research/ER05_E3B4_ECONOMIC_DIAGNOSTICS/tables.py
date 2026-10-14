"""Deterministic Markdown tables from the ER05-E3B-4 analyses (presentation only)."""

MARKETS = ('APR', 'PAID', 'SMART', 'ETH')
ANCHOR_LOCAL_NS = 6728911208900


def fmt(value, digits=2):
    if value is None:
        return 'n/d'
    try:
        return f'{float(value):.{digits}f}'
    except (TypeError, ValueError):
        return str(value)


def stat(dist, key='mean', digits=2):
    return 'n/d' if not dist else fmt(dist[key], digits)


def seconds(cutoff):
    return 'mai' if cutoff is None else fmt((cutoff - ANCHOR_LOCAL_NS) / 1e9, 0)


def tables(analyses, comparisons, statuses):
    out = ['# ER05-E3B-4 — Tabelle dei risultati', '',
           'Generato da `analyze.py`. Valori in USDT salvo indicazione; bps = punti base del prezzo di esecuzione. '
           'Ogni risultato è condizionale a clock, latenze, coda e matching dichiarati nel protocollo.', '',
           '## 1. Esito economico per scenario e mercato', '',
           '| Scenario | Mercato | Run/Audit | Fill (B/A) | Trade nativi | Turnover | Realizzato | Non realizzato | P&L totale | Rendimento % | Fee | Lordo pre-fee | Max DD | Esposizione residua | P&L se liquidato |',
           '|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for (scenario, market), status in sorted(statuses.items()):
        a = analyses.get((scenario, market))
        if a is None:
            out.append(f'| {scenario} | {market} | {status.get("status")} | — | — | — | — | — | — | — | — | — | — | — | — |')
            continue
        e, x = a['economics'], a['execution']
        sides = x['fills_by_side']
        out.append(f"| {scenario} | {market} | {a['status']}/{a['audit']['status']} | {x['fills']} ({sides.get('BID', 0)}/{sides.get('ASK', 0)}) | "
                   f"{x['distinct_native_trades']} | {fmt(e['turnover_quote'])} | {fmt(e['realized_pnl'])} | {fmt(e['unrealized_pnl'])} | "
                   f"{fmt(e['total_pnl'])} | {fmt(e['return_pct'], 3)} | {fmt(e['fees_paid'])} | {fmt(e['gross_before_fees'])} | "
                   f"{fmt(e['max_drawdown'])} | {fmt(e['residual_exposure_at_mid'])} | {fmt(e['liquidation_pnl'])} |")
    out += ['', '## 2. Decomposizione del P&L (identità esatta)', '',
            '| Scenario | Mercato | Variazione equity | Spread catturato | Movimento inventario | Fee | Residuo | Ledger = Accounting |',
            '|---|---|---:|---:|---:|---:|---:|---|']
    for (scenario, market), a in sorted(analyses.items()):
        d, r = a['reconciliation']['decomposition'], a['reconciliation']
        if d is None:
            out.append(f"| {scenario} | {market} | {fmt(a['economics']['total_pnl'], 4)} | — | — | — | — | {r['ledger_equals_accounting']} |")
        else:
            out.append(f"| {scenario} | {market} | {fmt(d['equity_change'], 4)} | {fmt(d['spread_capture'], 4)} | "
                       f"{fmt(d['inventory_movement'], 4)} | {fmt(d['fees'], 4)} | {d['residual']} | {r['ledger_equals_accounting']} |")
    out += ['', '## 3. Markout e selezione avversa (pesati per notional)', '',
            '| Scenario | Mercato | Fill | Spread catturato bps (media / mediana) | Esecuzione 1 s | Esecuzione 5 s (media / mediana / quota sfav.) | Esecuzione 30 s | Movimento 5 s | Netto 5 s | Cluster per trade 5 s | Bootstrap 5 s (2,5–97,5%) | Non disponibili 30 s |',
            '|---|---|---:|---|---:|---|---:|---:|---:|---:|---|---:|']
    for (scenario, market), a in sorted(analyses.items()):
        m = a['adverse_selection']
        h1, h5, h30 = m['1'], m['5'], m['30']
        boot = h5['block_bootstrap_execution_bps']
        boot_text = 'n/d' if not boot else f"{fmt(boot['p025'])} – {fmt(boot['p975'])} ({boot['blocks']} blocchi)"
        out.append(f"| {scenario} | {market} | {a['execution']['fills']} | {stat(m['spread_capture_bps'])} / {stat(m['spread_capture_bps'], 'median')} | "
                   f"{stat(h1['execution_bps'])} | {stat(h5['execution_bps'])} / {stat(h5['execution_bps'], 'median')} / "
                   f"{stat(h5['execution_bps'], 'unfavourable_share')} | {stat(h30['execution_bps'])} | {stat(h5['movement_bps'])} | "
                   f"{stat(h5['net_bps'])} | {h5['native_trade_clusters']} | {boot_text} | {h30['unavailable']} |")
    out += ['', '## 4. Esecuzione e cause di mancata esecuzione', '',
            '| Scenario | Mercato | Ordini piazzati | Rifiuti maker | Opportunità UNKNOWN | Trade nella sessione | Raggiunti THROUGH/AT_PRICE | Non raggiunti | Nessun ordine attivo sul lato | Distanza mediana non raggiunti bps | Distanza mediana BID dal touch bps | Veti STALE_DEPTH | CANCEL | Parziali / ordini con fill |',
            '|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---|']
    for (scenario, market), a in sorted(analyses.items()):
        x, inv = a['execution'], a['inventory']
        reach = x['session_trade_reach']
        through = sum(v for k, v in reach.items() if k.endswith('THROUGH'))
        at = sum(v for k, v in reach.items() if k.endswith('AT_PRICE'))
        nr = sum(v for k, v in reach.items() if k.endswith('NOT_REACHED'))
        na = sum(v for k, v in reach.items() if k.endswith('NO_ACTIVE_ORDER'))
        cancels = sum(v for k, v in x['commands'].items() if k.startswith('CANCEL'))
        out.append(f"| {scenario} | {market} | {x['orders_placed']} | {x['maker_arrivals'].get('CROSSED', 0)} | {x['unknown_queue_opportunities']} | "
                   f"{x['session_native_trades']} | {through}/{at} | {nr} | {na} | {stat(x['not_reached_distance_bps'], 'median', 1)} | "
                   f"{stat(x['quote_distance_behind_touch_bps']['BID'], 'median', 2)} | {inv['risk_reasons'].get('STALE_DEPTH', 0)} | {cancels} | "
                   f"{x['orders_partially_filled']}/{x['orders_with_fills']} |")
    out += ['', '## 5. Inventario e capitale', '',
            '| Scenario | Mercato | Cicli BUY→SELL→BUY | Round trip FIFO | P&L FIFO | Quantità non chiusa | Decisioni con base | Rapporto base max / medio | Riserva media / max | Disponibile minimo | Decisioni senza ASK (causa) | Guardia proiettata |',
            '|---|---|---:|---:|---:|---:|---:|---|---|---:|---|---|']
    for (scenario, market), a in sorted(analyses.items()):
        i = a['inventory']
        out.append(f"| {scenario} | {market} | {i['recycle_cycles']} | {i['fifo_round_trips']} | {fmt(i['fifo_round_trip_pnl'])} | "
                   f"{fmt(i['unfinished_quantity'], 5)} | {i['decisions_holding_base']}/{i['decisions']} | "
                   f"{fmt(i['max_inventory_ratio'], 3)} / {fmt(i['mean_inventory_ratio'], 3)} | {fmt(i['mean_reserved_quote'])} / "
                   f"{fmt(i['max_reserved_quote'])} | {fmt(i['min_available_quote'])} | {i['decisions_without_ask_quotes']} | {i['projected_inventory']} |")
    out += ['', '## 6. Confronti appaiati (B − A)', '',
            '| Confronto | Mercato | Fill A/B | Fill comuni | Primo comando divergente (s) | Prima contabilità divergente (s) | Δ variazione equity | Δ spread | Δ movimento | Δ fee |',
            '|---|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for key, c in sorted(comparisons.items()):
        name, market = key.split(':')
        delta = c['decomposition']['b_minus_a']
        out.append(f"| {name} | {market} | {c['fills'][0]}/{c['fills'][1]} | {c['common_fills_by_trade_price_quantity']} | "
                   f"{seconds(c['first_divergent_command_cutoff'])} | {seconds(c['first_divergent_accounting_cutoff'])} | "
                   f"{fmt(delta.get('equity_change'), 4)} | {fmt(delta.get('spread_capture'), 4)} | "
                   f"{fmt(delta.get('inventory_movement'), 4)} | {fmt(delta.get('fees'), 4)} |")
    return '\n'.join(out) + '\n'
