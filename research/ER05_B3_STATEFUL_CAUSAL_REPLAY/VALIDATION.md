# ER05-B3 — Verifica offline

Runtime pinned Python3.14.7, -B -s, PYTHONDONTWRITEBYTECODE=1; pytest no:cacheprovider. Nessun test live. I test esistenti restano immutati; nessun nuovo test economico su dati reali perché il harness non è stato avviato.

| Verifica corrente | Esito | Campo della prova |
|---|---|---|
| Input/source/protocollo |16 controlli PASS |Manifest raw/summary, counts/session,10 pin source, protocol hash |
| Quote geometry e coverage, processi seed0/12345 |JSON completo byte-identico |Solo geometria/snapshot coverage, non lifecycle o P&L |
| Focused, seed0 |97 passed +63 subtests |ER05-B + causal driver/clock/adapter/recorder |
| Focused, seed12345 |97 passed +63 subtests |Stessi test, processo nuovo |
| Regressioni componenti |1348 passed +687 subtests |Quote/OMS/Paper/Accounting/Integration/Risk |
| Suite completa |3437 test,391.229 s,2 FAIL e6 ERROR,0 skip |**NON VERDE** |
| Comparazione ER05-B ed ER04 |PASS |Stessi8 nomi **e traceback**, zero nuovi negativi |
| Preservazione |21543 file preesistenti,0 modificati |Trading/evidence/consent; runtime non scritto; .git/.venv/cache esclusi |

I97 test focused comprendono i5 casi ER05-B già presenti: non sono97 nuovi test multibanda. Le687 subtest non si sommano al totale3437. Il runner storico non raccoglie il nuovo dossier e non è stato alterato. I source-pin Research negli8 negativi continuano a rifiutare «environment differs from frozen pin»; non sono stati aggiornati per ottenere verde.

Log e comandi/exit/tempi originali in results/*_local.log e *.json. I due tentativi sandbox incompleti sono conservati separatamente come focused_seed0 e regressions_seed0: exit4294967295, terminati dal task dopo verifica dell'identità dei processi, nessun risultato finale. Non sono baseline verdi né negativi identificati. La ripetizione locale termina senza modifiche al prodotto/assert. Il log completo è normalizzato soltanto CRLF→LF per Git; SHA originale e SHA pubblicato sono nel riepilogo. Traceback comparati normalizzando solo newlines.

Confronto suite in results/SUITE_COMPARISON.json, determinismo in results/DETERMINISM.json, source/contract hash in results/SOURCE_REFERENCES.json e conservazione in results/PRESERVATION_VERIFICATION.json. Questo non attesta correttezza del replay stateful reale: quello rimane NOT_EVALUABLE.
