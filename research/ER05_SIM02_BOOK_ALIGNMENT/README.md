# ER05-SIM-02 — Book alignment, consecutive-X0 prints and simulator reliability

Seguito di SIM-01. Domanda iniziale: il ritardo del book rispetto ai trade cambia i risultati simulati? Durante il lavoro è emersa una
domanda più importante: una classe di print nativi MEXC (`X0`, ID d'ordine consecutivi) non interagisce con il book visibile, e su
ETH produce quasi tutti i nostri fill.

| File | Contenuto |
|---|---|
| [RELIABILITY.md](RELIABILITY.md) | **Scheda di affidabilità del simulatore**: di cosa fidarsi e di cosa no, per grandezza e per mercato |
| [REPORT.md](REPORT.md) | Report completo |
| [PROTOCOL.json](PROTOCOL.json) | Protocollo congelato (SHA256 `8a47b906…5641`) |
| [PROTOCOL_ADDENDUM.json](PROTOCOL_ADDENDUM.json) | Addenda 01 (`241b59d9…27e1`): scoperta dei print `X0`, misure pianificate |
| [PROTOCOL_ADDENDUM_02.json](PROTOCOL_ADDENDUM_02.json) | Addenda 02 (`0fbb287b…1ca8`): ritiro dell'adozione come default, forchetta, test di priorità di prezzo |
| [align.py](align.py) | Flusso venue riallineabile e filtrabile (riusabile, default invariato), curva di allineamento, evidenza `X0`, test di priorità, open-loop, verdetti |
| [closed_loop.py](closed_loop.py) | Replay E3B-4 a ciclo chiuso con il flusso senza `X0` (unica differenza) |
| [analyze_closed.py](analyze_closed.py) | Confronto originale / senza `X0` con contabilità E3B-4, decomposizione EXE-01, test RCA-01 |
| [test_sim02.py](test_sim02.py) | 8 test |
| [REPRODUCE.md](REPRODUCE.md) | Comandi e tempi |
| `results/` | `VALIDATION`, `CURVE`, `X0_EVIDENCE`, `PRIORITY`, `CLOSED_LOOP`, `CLOSED_LOOP_RUNS`, `EVALUATION`, `DETERMINISM` (JSON); `runs/<mercato>/DELTA_*.json` (open-loop); `logs/` |

Nessuna modifica a PaperExchange, catalogo, runner E3B-4, OMS, Quote Engine, Risk, Accounting, evidenze o strategia.
