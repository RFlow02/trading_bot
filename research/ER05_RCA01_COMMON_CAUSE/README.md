# ER05-RCA-01 — Common Root Cause Analysis

Diagnosi retrospettiva, sola lettura, delle run E3B-4 già completate (PRIMARY, T500, T2000; APR, PAID, SMART, ETH). La domanda è se
i problemi economici osservati abbiano un meccanismo comune.

Nessun replay, nessun ordine reale, nessuna modifica a codice di produzione, evidenze o strategia.

| File | Contenuto |
|---|---|
| [PROTOCOL.json](PROTOCOL.json) | Protocollo congelato prima dei risultati (SHA256 `de9cc194…53fb`): definizioni temporali, metriche con segni, popolazioni, ipotesi H1–H7, regole di decisione, risorse |
| [RECONSTRUCTION_SPEC.md](RECONSTRUCTION_SPEC.md) | Specifica della ricostruzione temporale-causale in 14 passi e statuto di ogni tempo |
| [REPORT.md](REPORT.md) | Report finale, con la sezione "La domanda della causa comune" e la specifica del prossimo esperimento |
| [rca.py](rca.py) | Modulo di analisi deterministico: ricostruzione per decisione e per ordine, deterioramento, blocchi di regime, test |
| [evaluate.py](evaluate.py) | Applicazione meccanica delle regole H1–H7, classificazione, prossimo esperimento, mappa dei meccanismi |
| [present.py](present.py) | Tabelle in italiano e due grafici SVG |
| [test_rca.py](test_rca.py) | 15 test: tempi, segni, disponibilità causale, classificazioni, coerenza con EXE-01, falsificazione delle regole |
| [REPRODUCE.md](REPRODUCE.md) | Comandi e tempi |
| `results/` | `EVALUATION.json`, `TABLES.md`, `SCENARIO_SENSITIVITY.svg`, `MECHANISM_MAP.svg`, `DETERMINISM.json`; per run `RCA.json` e `BLOCKS.csv`; per PRIMARY anche `ORDERS_RECON.csv` (ogni ordine) e `DECISIONS.csv` (ogni decisione); `logs/` |

Esito: **`INDEPENDENT_CAUSES_SUPPORTED`**, prossimo esperimento **`NEW-INDEPENDENT-CAPTURE`**. Questo esito sostituisce la
raccomandazione LIFECYCLE di EXE-01; il motivo è nel report. Il risultato è descrittivo e in-sample e non autorizza il trading reale.
