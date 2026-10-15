# ER05-SIM-01 — Simulator Consistency Audit

Audit di coerenza, sola lettura, degli input e delle convenzioni del simulatore offline (PaperExchange alimentata dal catalogo E2A), su
quattro discrepanze lasciate aperte da EXE-01 e RCA-01:

- **A** allineamento temporale tra book e trade;
- **B** impatto di mercato dei nostri ordini;
- **C** completezza del flusso dei trade;
- **D** coerenza dei reject maker.

Nessun replay, nessuna modifica al motore, ai dati o alla strategia.

| File | Contenuto |
|---|---|
| [PROTOCOL.json](PROTOCOL.json) | Protocollo congelato prima dei risultati (SHA256 `7af1e44e…db0c`) |
| [REPORT.md](REPORT.md) | Report finale e correzioni proposte |
| [audit.py](audit.py) | Lettura in streaming del catalogo nell'ordine di Paper; i quattro audit; verdetti |
| [present.py](present.py) | Tabelle in italiano |
| [test_sim01.py](test_sim01.py) | 7 test: posizioni dei print, riflesso, incrocio, aritmetica degli sweep, falsificazione delle soglie |
| [REPRODUCE.md](REPRODUCE.md) | Comandi |
| `results/` | `EVALUATION.json`, `TABLES.md`, `DETERMINISM.json`; per mercato `SIM.json`, `TRADES_ALIGNMENT.csv` (ogni print), `FILLS_IMPACT.csv` (ogni fill), `ARRIVALS.csv` (ogni arrivo); `logs/` |

Esito preregistrato: **`REQUIRES_MODEL_CORRECTION`** (A e completezza dei contenuti). La correzione è un compito separato, da
autorizzare.
