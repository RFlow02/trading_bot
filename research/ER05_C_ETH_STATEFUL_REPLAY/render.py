"""Readable chronological trace of an ER05-C replay (presentation of TRACE.json only)."""
from datetime import datetime, timezone
from decimal import Decimal

D = Decimal


def utc(ms):
    if ms is None:
        return "—"
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%H:%M:%S.%f")[:-3]


def short(cid):
    return cid.split(":")[-1] if cid else "—"


def q(value, places=6):
    if value is None:
        return "—"
    return f"{D(str(value)).quantize(D(1).scaleb(-places)).normalize():f}"


def interesting(c):
    return (c.get("skipped") or c.get("error") or c.get("commands") or c.get("responses")
            or c.get("unmodeled_opportunities") or (c.get("paper") or {}).get("own_events")
            or (c.get("risk") or {}).get("action") not in (None, "ALLOW"))


def cycle_lines(c, verbose):
    head = f"### t+{c['t_session_s']:07.1f}s · ciclo {c['cycle']} · decisione locale {utc(c['decision_local_ms'])} UTC"
    lines = [head]
    if c.get("skipped"):
        lines.append(f"- Ciclo saltato: `{c['skipped']}` (frontiera {c.get('frontier_previous_ms')} → {c.get('frontier_target_ms')})")
        return lines
    if "market" in c:
        m, a = c["market"], c["admitted"]
        lines.append(f"- Frontiera Paper exchange {utc(c['frontier_previous_ms'])} → {utc(c['frontier_target_ms'])}; "
                     f"compensazione {c['compensation_ms']} ms; ammessi {a['trades']} trade, {a['book_levels']} livelli, {a['tops']} top; "
                     f"differiti {c['deferred']}; non ancora disponibili {c['not_yet_available']}")
        lines.append(f"- Mercato visto a D: bid {m['best_bid']} ({q(m['bid_qty'], 5)}) / ask {m['best_ask']} ({q(m['ask_qty'], 5)}), "
                     f"pubblicato {utc(m['publication_ms'])}, età {m['top_age_ms']} ms" + (" · **MANUAL KILL (drain finale)**" if c["manual_kill"] else ""))
    if c.get("error"):
        lines.append(f"- **STOP: {c['error']}**")
        return lines
    quote = c.get("quote")
    if quote is not None and verbose:
        bids = ", ".join(f"{p}" for p, _ in quote["bids"]) or "nessuno"
        asks = ", ".join(f"{p}" for p, _ in quote["asks"]) or "nessuno"
        lines.append(f"- Quote Engine ({quote['reason']}): BID {bids} | ASK {asks}")
    risk = c["risk"]
    lines.append(f"- Risk: {risk['action']}" + (f" ({', '.join(risk['reasons'])})" if risk["reasons"] else "") + f", latch {risk['latch']}")
    counts = {}
    for action, _, _, _ in c["planned"]:
        counts[action] = counts.get(action, 0) + 1
    if counts:
        lines.append("- OMS: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for kind, cid, side, price, qty in c["commands"]:
        lines.append(f"  - {kind} {side} {price} × {qty} `{short(cid)}`")
    for e in c["paper"]["own_events"]:
        extra = ""
        if e["event"] == "PLACE_ARRIVAL":
            top = e["top_at_arrival"]
            extra = f" {e['side']} {e['price']} (top Paper {top[0]}/{top[1]})" if top else f" {e['side']} {e['price']} (nessun top ancora)"
            if e["crossed_top"]:
                extra += " **ARRIVO INCROCIATO**"
        lines.append(f"  - Paper {utc(e['at_ms'])}: {e['event']} `{short(e['client_order_id'])}`{extra}")
    for r in c["responses"]:
        if r.get("fill_id"):
            flag = " (ordine arrivato incrociato: non certificabile maker)" if r["crossed_arrival_order"] else ""
            lines.append(f"  - **FILL** {r['side']} {r['quantity']} @ {r['price']} `{short(r['client_order_id'])}` "
                         f"fill `{r['fill_id']}` causa {r['cause']}{flag}")
        elif r["type"] not in ("ORDER_ACCEPTED",):
            lines.append(f"  - Risposta {r['type']} `{short(r['client_order_id'])}`" + (f" ({r['reason']})" if r["reason"] else ""))
    for u in c["unmodeled_opportunities"]:
        lines.append(f"  - Opportunità non modellata `{short(u['client_order_id'])}`: trade {u['taker_side']} {u['quantity']} @ {u['price']} "
                     f"({u['reason']}), nessun fill creato")
    acc = c["accounting"]
    lines.append(f"- Saldi: USDT {q(acc['quote'], 4)} · ETH {q(acc['base'], 5)} · costo medio {q(acc['average_cost'], 4)} · "
                 f"P&L realizzato {q(acc['realized_pnl'], 4)} · fee {q(acc['fees_paid'], 4)} · equity@mid {q(acc['equity_at_mid'], 4)}; "
                 f"disponibile USDT {q(c['capital']['available_quote'], 4)} / ETH {q(c['capital']['available_base'], 5)}; "
                 f"ordini attivi {len(c['active_orders'])}")
    return lines


def render(trace):
    h = trace["header"]
    out = ["# ER05-C — Traccia cronologica del replay stateful ETH/USDT", ""]
    out.append("Generata da `TRACE.json`. Tempi: `t+` = secondi dalla prima decisione possibile; orari UTC; "
               "decisione = tempo locale proiettato dalla qualification originale; eventi Paper in tempo exchange.")
    out.append("")
    out.append(f"- Input verificati: {h['inputs']['pass']}; seed REST legato alla catena depth: {h['seed']['pass']} "
               f"(lastUpdateId {h['seed']['seed_last_update_id']}, primo APPLIED {h['seed']['first_applied']})")
    out.append(f"- Eventi verificati da `captured_events`: {h['captured_events']['count']} "
               f"({h['captured_events']['trades']} trade accettati); esclusi {h['captured_events']['excluded']}")
    out.append(f"- Clock: {h['clock']['qualification_ref']}, local_drift_ppm {h['clock']['local_drift_ppm']}; "
               f"frontiera iniziale {utc(h['session']['initial_frontier_ms'])}; eventi pre-sessione {h['session'].get('pre_session_events')}")
    out.append(f"- Latenza base {h['params']['latency']}; cadenza {h['params']['cadence_ms']} ms; P {h['params']['publication_delay_ms']} ms")
    out.append("")
    cycles = trace["cycles"]
    shown = 0
    for c in cycles:
        verbose = bool(c.get("commands") or c.get("responses"))
        if interesting(c) or c["cycle"] % 30 == 0:
            out.extend(cycle_lines(c, verbose or c["cycle"] % 30 == 0))
            out.append("")
            shown += 1
    out.append(f"_{shown} cicli mostrati su {len(cycles)}; gli altri sono solo KEEP senza eventi propri._")
    out.append("")
    out.append("## Fine")
    out.append("")
    out.append(f"- Stop: `{trace['stop']}`")
    f = trace["final"]
    if f:
        out.append(f"- Fill applicati: {f['fill_count']} (ID unici: {f['fill_ids_unique']}); opportunità non modellate: {f['unmodeled_opportunities_total']}; "
                   f"arrivi incrociati: {len(f['crossed_arrivals'])}")
        acc = f["accounting"]
        out.append(f"- Saldi finali: USDT {q(acc['quote_quantity'], 4)} · ETH {q(acc['base_quantity'], 5)} · costo medio {q(acc['average_cost'], 4)} · "
                   f"P&L realizzato {q(acc['realized_pnl'], 4)} · fee {q(acc['fees_paid_quote'], 4)}")
        out.append(f"- Mark descrittivo all'ultimo mid causale {f['final_mark_mid']}: non realizzato {q(f['unrealized_at_mid'], 4)}, "
                   f"equity {q(f['equity_at_mid'], 4)} vs 1000 iniziali (non è liquidazione)")
        out.append(f"- Ordini attivi a fine replay: {f['active_orders_at_end']}")
        out.append(f"- Oracolo indipendente: cash {f['oracle']['quote_matches']}, base {f['oracle']['base_matches']}, fee {f['oracle']['fees_match']}, "
                   f"|Δ P&L realizzato| {f['oracle']['realized_abs_diff']:.3g}")
    out.append("")
    return "\n".join(out)
