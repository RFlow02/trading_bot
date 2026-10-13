"""Readable maker-arrival / reject trace from one qualify_maker output directory.

Usage: python -B -s -m research.ER05_D3_MAKER_ARRIVAL_QUALIFICATION.render_arrivals <output dir>
Writes MAKER_ARRIVALS.md next to TRACE.json, MAKER_ARRIVALS.json and COMPARISON.json.
"""
from collections import Counter
import json
from pathlib import Path
import sys


def load(directory, name):
    return json.loads((directory / name).read_text(encoding="utf-8"))


def render(directory):
    trace, arrivals, comparison = (load(directory, n) for n in ("TRACE.json", "MAKER_ARRIVALS.json", "COMPARISON.json"))
    cycles = {c["cycle"]: c for c in trace["cycles"]}
    d3 = arrivals["d3"]
    out = [f"# ER05-D3 — Arrivi maker e reject (maker fee {comparison['maker_fee']})", "",
           "Generato da `TRACE.json` e `MAKER_ARRIVALS.json` del replay maker-only (guardia attiva). "
           "Valutazione Paper all'arrivo, in tempo exchange, contro il top fresco già elaborato "
           "(eventi di mercato dello stesso ms prima dell'arrivo).", "",
           f"- Arrivi PLACE: {len(d3)}; esiti: {dict(Counter(r['status'] for r in d3))}; "
           f"motivi: {dict(Counter(r['reason'] for r in d3))}.",
           f"- Report OMS: {dict(Counter(r['report'] for r in d3))}.",
           f"- Arrivi non verificabili (top assente/stale/ambiguo): {sum(r['status'] == 'UNVERIFIABLE' for r in d3)}.", "",
           "## Ordini rifiutati e conseguenze sul programma", "",
           "| Ciclo | t+ s | Ordine | Lato | Prezzo | Quantità | Top all'arrivo (bid/ask) | Motivo | Report |",
           "|---:|---:|---|---|---:|---:|---|---|---|"]
    rejected = [r for r in d3 if r["report"] == "ORDER_REJECTED"]
    for r in rejected:
        top = "/".join(r["top_at_arrival"]) if r["top_at_arrival"] else "—"
        out.append(f"| {r['cycle']} | {cycles[r['cycle']]['t_session_s']} | `{r['client_order_id']}` | {r['side']} | "
                   f"{r['price']} | {r['quantity']} | {top} | {r['reason']} | {r['report']} ({r['report_reason']}) |")
    out += ["", "Ciclo successivo a ogni gruppo di reject (stato Risk e comandi effettivamente preparati):", ""]
    for k in sorted({r["cycle"] for r in rejected}):
        nxt = cycles.get(k + 1)
        if nxt is None or "risk" not in nxt:
            continue
        planned = Counter(p[0] for p in nxt["planned"])
        commands = Counter(f"{c[0]}_{c[2]}" for c in nxt["commands"])
        out.append(f"- Ciclo {k + 1}: Risk {nxt['risk']['action']} ({', '.join(nxt['risk']['reasons']) or '—'}); "
                   f"azioni OMS {dict(planned)}; comandi {dict(commands) or 'nessuno'}.")
    lost = comparison["d2_fills_on_crossed_arrivals"]
    out += ["", "## Fill ER05-D2 su ordini arrivati incrociati", "",
            f"Nel programma D2 (arrivo storico) {len(lost)} fill provenivano da ordini arrivati incrociati. "
            "Nel programma maker-only quegli ordini sono rifiutati: nessuno di questi fill esiste "
            f"({sum(not f['same_fill_in_d3'] for f in lost)} su {len(lost)} assenti con stesso lato/prezzo/quantità/ms).", "",
            "| Ciclo D2 | Lato | Prezzo | Quantità | ms exchange | Causa | Presente in D3 |", "|---:|---|---:|---:|---:|---|---|"]
    for f in lost:
        out.append(f"| {f['cycle']} | {f['side']} | {f['price']} | {f['quantity']} | {f['exchange_ms']} | {f['cause']} | "
                   f"{'sì' if f['same_fill_in_d3'] else 'no'} |")
    out += ["", "## Tutti gli arrivi", "", "| Ciclo | Ordine | Lato | Prezzo | Top (bid/ask) | Esito | Motivo | Report |",
            "|---:|---|---|---:|---|---|---|---|"]
    for r in d3:
        top = "/".join(r["top_at_arrival"]) if r["top_at_arrival"] else "—"
        out.append(f"| {r['cycle']} | `{r['client_order_id']}` | {r['side']} | {r['price']} | {top} | {r['status']} | "
                   f"{r['reason']} | {r['report'] or '—'} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    (directory / "MAKER_ARRIVALS.md").write_text(render(directory), encoding="utf-8", newline="\n")
    print("written", directory / "MAKER_ARRIVALS.md")
