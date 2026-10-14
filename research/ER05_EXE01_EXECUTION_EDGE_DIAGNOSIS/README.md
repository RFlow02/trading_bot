# ER05-EXE-01 — Execution Model & Economic Edge Diagnosis

Diagnosi forense, sola lettura, delle run E3B-4 già completate.

La domanda è se le perdite simulate di Stark dipendono dalla politica di trading, dal modello di esecuzione o dalla loro interazione.
Nessun ordine reale, nessuna nuova acquisizione, nessun nuovo replay della strategia, nessuna modifica a Quote Engine, OMS, Risk,
Accounting, PaperExchange o alla strategia congelata.

| File | Contenuto |
|---|---|
| [PROTOCOL.json](PROTOCOL.json) | Protocollo congelato prima dei risultati: input con SHA256, definizioni, classi, criteri H1–H6, tabella di decisione |
| [MATCHING_AUDIT.md](MATCHING_AUDIT.md) | Stage A: audit delle regole di matching con riferimenti al codice e segno di ogni convenzione |
| [REPORT.md](REPORT.md) | Report finale: Stage B–G, risposte A–G, raccomandazione |
| [diagnose.py](diagnose.py) | Classificazione di ogni fill e di ogni trade nativo, decomposizione esatta A/B/C/D, markout, incroci passivi, break-even |
| [reexecute.py](reexecute.py) | Strumento open-loop: la PaperExchange non modificata, ri-guidata con i comandi registrati, per leggere lo stato della coda |
| [evaluate.py](evaluate.py) | Applicazione meccanica delle regole preregistrate H1–H6 e della tabella di decisione |
| [present.py](present.py) | Tabelle in italiano e grafico SVG |
| [test_exe01.py](test_exe01.py) | 22 test deterministici: 12 esempi minimi del matching e 10 test dei calcoli |
| [REPRODUCE.md](REPRODUCE.md) | Comandi e tempi |
| `results/` | `EVALUATION.json`, `TABLES.md`, `DECOMPOSITION.svg`, `DETERMINISM.json`; per run: `DIAGNOSIS.json` e `FILLS_CLASSIFIED.csv`; per PRIMARY anche `EVENTS.csv` (ogni trade nativo) e `PASSIVE_CROSSES.csv`; `reexecution/`; `logs/` |

Esito preregistrato: **`PRIORITIZE_ORDER_LIFECYCLE_EXPERIMENT`**. Leggere il §10 del report per il perché e per i limiti: il risultato
è descrittivo e in-sample, su una sola acquisizione di due ore, e non autorizza in alcun modo il trading reale.
