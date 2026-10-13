# ER05-D1 — Verifica

Runtime pinned Python 3.14.7, `-B -s`, pytest `-p no:cacheprovider`. Nessun test live. Nessun test esistente
modificato, saltato o indebolito.

| Verifica | Esito | Evidenza |
|---|---|---|
| Test ER05-D1 (13) + ER05-C (12), seed 0 | 25 passed | `results/tests_final_seed0.log` |
| Stessi test, seed 12345 (processo nuovo) | 25 passed | `results/tests_final_seed12345.log` |
| Primo tentativo dei test ER05-D1 | 12 passed, 1 failed | `results/d1_tests_first_attempt.log` |
| Regressioni (Quote/OMS/Paper/Accounting/Integration/Risk, adapter, osservabilità, ER05-B) | 1375 passed + 698 subtest | `results/regressions_seed0.log` |
| Suite completa (`run_tests.py`) | 3437 test, 2 FAIL e 6 ERROR, 0 skip: **NON VERDE** | `results/SUITE_COMPARISON.json` |
| Confronto con ER05-C ed ER04 | Stessi 8 nomi e stesse righe finali di traceback (`environment differs from frozen pin`): zero nuove regressioni | `results/SUITE_COMPARISON.json` |
| Run a fee zero, due processi | `TRACE.json` e `TRACE.md` byte-identici | `results/DETERMINISM.json` |
| ER05-C con override di default | Byte-identico alla traccia ER05-C pubblicata | `results/DETERMINISM.json` |
| Preservazione | 584 file dello snapshot ER04 identici; nuovo solo il package; unico file tracciato cambiato: override opzionale fee in `ER05_C.../replay.py` | `results/PRESERVATION_VERIFICATION.json` |

Il fallimento del primo tentativo ER05-D1 non è un problema dei dati né degli owner. Il test di riproducibilità del
confronto confrontava tuple Python restituite da `compare()` con le liste del JSON salvato. Ora confronta dopo
serializzazione JSON; valori e asserzioni sono invariati.

Log completi e run di lavoro in `stark_evidence/er05d1/`.
