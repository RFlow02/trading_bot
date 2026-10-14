# ER05-E3B — Implementazione delle fasi 1–2

Sorgente nativa E2A streaming e contratto temporale offline condizionale.
Nessun driver economico, ordine, acquisizione o modifica degli owner frozen.

| File | Responsabilità |
|---|---|
| `source.py` | Manifest/source pin, receive prefix, byte originali, hash chain |
| `native_decoder.py` | Scope research esplicito APR/PAID/SMART/ETH, helper frozen e schema pinned |
| `books.py` | Bootstrap offline con ValidatedMexc/BookSupervisor; audit su disco |
| `temporal.py` | Disponibilità agente, incertezza clock, arrivo/feedback condizionali |
| `qualify.py` | CLI diagnostica offline completa, rete bloccata |
| `test_native.py`, `test_temporal.py` | Fixture sintetiche, falsificazione e metamorfismi |
| `TEMPORAL_CONTRACT.md` | Dimostrazioni, correzione della proposta e limiti identificabili |
| `REPORT.md`, `TEST_RESULTS.md` | Esiti reali, L2, matrice, regressioni e decisione |
| `REPRODUCE.md` | Comandi PowerShell e proposta minima per il driver successivo |
| `results/` | Solo evidenza compatta e log dei test; nessun dataset/SQLite |

L'archivio E2A resta in `stark_evidence/er05_e2a/run_20261014_102759`.
I risultati di disponibilità/clock simulati non sono trasformati in evidenza
point-in-time originale. Leggere il contratto temporale prima di usare le API.
