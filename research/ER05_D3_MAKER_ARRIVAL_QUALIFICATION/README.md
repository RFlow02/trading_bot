# ER05-D3 — Compatibilità frozen e qualificazione degli arrivi maker-only

- **Fase A.** Le quattro regressioni frozen di ER05-D2 sono risolte senza modificare i test. La guardia proiettata è
  sempre attiva negli entry point Paper pubblici; la riproduzione storica usa un entry point research-only esplicito.
  I replay D2 e C/D1 sono byte-identici.
- **Fase B.** Il PaperExchange ha una modalità esplicita `MAKER_ONLY_REJECT_CROSSED`: gli ordini che arrivano
  incrociati vengono rifiutati, con `ORDER_REJECTED` al tempo dell'ACK. Nel replay ETH completo i 6 arrivi incrociati
  diventano reject, i 9 fill relativi spariscono e il programma cambia dal ciclo 3. Risultato: 83 fill invece di 91,
  8 ricicli invece di 10.
- **Suite.** 3467 test con i 18 nuovi D3; restano solo gli 8 negativi storici, con traceback invariati.

Non è una certificazione della venue: vedi [LIMITATIONS.md](LIMITATIONS.md).

| Documento | Contenuto |
|---|---|
| [REPORT.md](REPORT.md) | Revisione, implementazione, replay, decisione |
| [PHASE_A_FROZEN_FIXES.md](PHASE_A_FROZEN_FIXES.md) | Esito nominativo dei quattro fix e conflitto documentato |
| [MAKER_ARRIVAL_AUDIT.md](MAKER_ARRIVAL_AUDIT.md) | Audit B1 della semantica di arrivo, ACK/reject, riserve, Risk |
| [CHANGE_SUMMARY.md](CHANGE_SUMMARY.md) | Diff minimo dei moduli produttivi e dell'harness |
| [TEST_RESULTS.md](TEST_RESULTS.md) | Test e regressioni prima e dopo ciascuna fase |
| [INVARIANT_MATRIX.md](INVARIANT_MATRIX.md) | Matrice degli invarianti |
| [LIMITATIONS.md](LIMITATIONS.md), [REPRODUCE.md](REPRODUCE.md) | Limiti residui e comandi di riproduzione |
| `results/fee_0/`, `results/fee_0_001/` | Traccia maker-only (`TRACE.json/.md`), arrivi e reject (`MAKER_ARRIVALS.json/.md`), confronto con D2 (`COMPARISON.json`, `COMPARISON_TABLE.md`), proiezioni (`PROJECTED_TRACE.json`) |
| `results/DETERMINISM.json`, `results/SUITE_COMPARISON.json` | Determinismo cross-process, riproduzione D2 e C/D1, confronto nominativo delle suite |
| `results/PRODUCTION_DIFF.patch`, `results/RESEARCH_HARNESS_DIFF.patch`, `results/phaseA_tracked.patch`, `results/PHASE_A_STATE.sha256` | Diff e baseline di Fase A |
| `results/logs/` | Log completi di suite, regressioni, test mirati e replay |

Codice: [qualify_maker.py](qualify_maker.py) (replay e confronto), [render_arrivals.py](render_arrivals.py),
[suite_compare.py](suite_compare.py), [test_phase_a.py](test_phase_a.py) e [test_maker_arrival.py](test_maker_arrival.py).
