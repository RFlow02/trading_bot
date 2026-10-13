# ER05-C — Verifica

Runtime pinned Python 3.14.7, `-B -s`, pytest `-p no:cacheprovider`. Nessun test live. Nessun test esistente
modificato, saltato o indebolito.

| Verifica | Esito | Evidenza |
|---|---|---|
| Test ER05-C, seed 0 | 12 passed | `results/er05c_tests_final_seed0.log` |
| Test ER05-C, seed 12345 (processo nuovo) | 12 passed | `results/er05c_tests_final_seed12345.log` |
| Primo tentativo dei test nuovi | 1 failed / 11 passed: chiave del test troppo grossolana, corretta (vedi DEVELOPMENT_NOTES) | `results/er05c_tests_initial_failure_seed0.log` |
| Regressioni dei componenti riusati e test ER05-B | 1375 passed + 698 subtest | `results/regressions_seed0.log` |
| Suite completa (`run_tests.py`) | 3437 test, 2 FAIL e 6 ERROR, 0 skip: **NON VERDE** | `results/SUITE_COMPARISON.json` |
| Confronto con ER04 | Stessi 8 nomi e stesse righe finali di traceback (`environment differs from frozen pin`), zero nuove regressioni | `results/SUITE_COMPARISON.json` |
| Determinismo | `TRACE.json` e `TRACE.md` byte-identici fra i processi seed 0 e 12345 | `results/DETERMINISM.json` |
| Preservazione | I 584 file dello snapshot ER04 sono identici; aggiunti solo package di ricerca ER05; modifiche utente preesistenti invariate | `results/PRESERVATION_VERIFICATION.json` |
| Evidenza D1.4B-6 | Solo lettura; il manifest si verifica ancora | Harness, header della traccia |

Le regressioni eseguite coprono: `quote_engine/quote_tests`, `oms/oms_tests`, `paper_execution/paper_tests`,
`accounting/accounting_tests`, `integration/integration_tests`, `risk/risk_tests`,
`recovery/recovery_tests/test_market_event_adapter.py`, `recovery/recovery_tests/test_execution_observability.py` e
`research/ER05_B_MULTIBAND_QUALIFICATION/test_multiband_closed_loop.py`.

I 12 test ER05-C verificano sulla traccia reale:

- input, seed e clock;
- esecuzione senza stop;
- ammissione e snapshot causali;
- immunità ai frame futuri;
- monotonicità del tempo locale e della frontiera;
- fill nativi, unici e successivi all'arrivo;
- nessun fill da `unknown_queue`;
- oracolo contabile indipendente;
- coerenza delle riserve;
- drain senza PLACE;
- ASK ≤ stock;
- determinismo in-process.

I log completi (suite, primo run, sensibilità) sono in `stark_evidence/er05c/`.
