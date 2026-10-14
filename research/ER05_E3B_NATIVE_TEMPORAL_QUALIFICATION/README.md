# ER05-E3B — Implementazione delle fasi 1–2

Sorgente nativa streaming market-agnostic e contratto temporale offline condizionale.
Nessun driver economico, ordine, acquisizione o modifica degli owner frozen.

La generalizzazione corrente è documentata in [GENERALIZATION.md](GENERALIZATION.md).
APR/PAID/SMART/ETH costituiscono soltanto il cohort empirico E2A. L'universo del
reader proviene da configurazione e metadata sigillati, senza default di simboli.

| File | Responsabilità |
|---|---|
| `source.py` | Manifest/source pin, receive prefix, byte originali, hash chain |
| `markets.py` | Namespace Spot verificato e capacità esplicite, separati da Pair Selector |
| `native_decoder.py` | ID nativi derivati dai metadata, helper frozen e schema pinned |
| `books.py` | Bootstrap offline con ValidatedMexc/BookSupervisor; audit su disco |
| `temporal.py` | Disponibilità agente, incertezza clock, arrivo/feedback condizionali |
| `qualify.py` | CLI diagnostica offline completa, rete bloccata |
| `test_native.py`, `test_temporal.py` | Fixture sintetiche, falsificazione e metamorfismi |
| `fixtures.py`, `test_market_agnostic.py` | Cohort come dati e fixture generalizzate, non osservazioni live |
| `TEMPORAL_CONTRACT.md` | Dimostrazioni, correzione della proposta e limiti identificabili |
| `REPORT.md`, `TEST_RESULTS.md` | Esiti reali, L2, matrice, regressioni e decisione |
| `REPRODUCE.md` | Comandi PowerShell e proposta minima per il driver successivo |
| `results/` | Evidenza storica 353abcc preservata; nuovi esiti in `generalization/` |

L'archivio E2A resta in `stark_evidence/er05_e2a/run_20261014_102759`.
I risultati di disponibilità/clock simulati non sono trasformati in evidenza
point-in-time originale. Leggere il contratto temporale prima di usare le API.
