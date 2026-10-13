# ER05-B — Risultati verificati

| Run | Risultato effettivo | Tempo processo | Output |
|---|---|---|---|
| Mirati seed 0, versione finale | 5 passed, nessun skip/xfail | 1.14 s | [log](results/focused_seed0.log) |
| Mirati seed 12345, versione finale | 5 passed, nessun skip/xfail | 1.375 s | [log](results/focused_seed12345.log) |
| Regressioni sei layer | 1348 passed, 687 subtests passed | 15.214 s | [log](results/regressions_seed0.log) |
| Runner storico completo | 3437 tests; 2 FAIL, 6 ERROR, 0 skip; exit 1 | 484.111 s (runner: 477.345 s) | [log](results/full_seed0.log) |
| Tracce due processi/seed | Byte-identiche, 4 scenari, 21 step | — | [verifica](results/DETERMINISM.json) |
| Preservazione | 21515 file preesistenti invariati | — | [verifica](results/PRESERVATION_VERIFICATION.json) |

La suite completa **non è verde**. Confronto con ER04 `stark_evidence/econ_research_04/logs/suite_post.log`: stessi nomi, stesso numero e stessi traceback, zero nuovi problemi e zero traceback mutati. Non è stata usata soltanto l'uguaglianza del conteggio. I sei ERROR appartengono a campaign/round-rule Research; i due FAIL si aspettano altri messaggi di source pin. Tutti sono ancora legati a `environment differs from frozen pin`. Nessun pin è stato cambiato per ottenere verde.

I nuovi casi non vengono raccolti da run_tests.py: il package è isolato e il loader esistente è preservato. Sono quattro funzioni, con due parametri per T03, per cinque casi pytest. I subtest non sono sommati al conteggio di funzioni o al runner completo. I comandi esatti, seed, cwd, exit e tempi sono nei JSON accanto ai log; [REPRODUCE.md](REPRODUCE.md) fornisce comandi diretti.

Le regressioni pertinenti sono state eseguite dopo la prima qualificazione dei cinque casi; la review successiva ha reso espliciti gli eventi causali di rimozione/ripristino della liquidità, la priorità di osservazione del top prima del repricing e una verifica read-only di passività a ogni PLACE_ARRIVAL delle nuove fixture. Dopo queste modifiche i cinque casi e gli export sono stati rieseguiti in entrambi i processi. Nessun componente/test esistente è cambiato; non è stata ripetuta inutilmente l'intera suite.

Log pubblicati come UTF-8/LF; il confronto traceback normalizza soltanto i newline. SUITE_COMPARISON.json conserva SHA del log raw originario e SHA della copia pubblicata. [DEVELOPMENT_NOTES.md](DEVELOPMENT_NOTES.md) rende espliciti gli errori corretti nei nuovi setup/expected prima della versione finale.
