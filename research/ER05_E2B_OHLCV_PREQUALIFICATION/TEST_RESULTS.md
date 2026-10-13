# ER05-E2B — Verifica offline

Runtime Python 3.14.7, CCXT 4.5.78, `-X utf8 -B -s`, pytest senza cache. HTTP
interamente sostituito nelle fixture. Nessuna acquisizione live, ordine, replay
economico o raccolta ER05-E2A.

| Verifica | Esito | Evidenza |
|---|---|---|
| Primo gruppo di test nuovi | 48 PASS | results/tests_initial_seed0.log |
| Gruppo esteso | 54 PASS | results/tests_final_seed0.log |
| Release, processo seed 0 | 54 PASS, 15.90 s | results/tests_release_seed0.log |
| Release, processo seed 12345 | 54 PASS, 15.96 s | results/tests_release_seed12345.log |
| Regressioni pertinenti | 523 PASS + 350 subtest PASS, 65.42 s | results/regressions_seed0.log |
| Suite generale | 3467 test, 2 FAIL, 6 ERROR, 0 skip, 390.961 s; **NON VERDE** | results/full_seed0.log |
| Baseline E2A | Stessi otto negativi, traceback completi identici, zero nuove regressioni | results/SUITE_COMPARISON.json |
| Determinismo di analisi | METRICS.json e REPORT.md byte-identici fra processi, input sintetici 24 h/21 simboli/84 pagine/42 righe | results/DETERMINISM.json |
| CLI e sintassi PowerShell | Compile, help, check reale/fallback uguali; comandi manuali solo parsati | results/CLI_VALIDATION.json, results/POWERSHELL_SYNTAX.json |
| Preservazione | Tutti i 26551 file preesistenti nelle quattro repo invariati; ER05-E2A byte-identico | results/PRESERVATION_VERIFICATION.json |

Test nuovi: configurazione e UTC microsecondi; griglia e pagina fisse; cohort reale
ed esplicito senza cambi retroattivi; esclusione future/incomplete senza alterare
metriche passate; oracoli indipendenti per RV/ER/net/DD/volumi; trend, flat, plateau,
singola candela; gap senza rendimento o inversione sintetici; duplicate audit e
conflitti oltre precisione float; original order contro sorting CCXT; invalidi
OHLC/volume/time; raw order ignoto; tag tokenized con provenienza, nome insufficiente;
barriera pubblica; parser nativo con 21 simboli; originali 8 colonne distinti da
normalized 6; budget/timeout e output collision rifiutati prima del factory;
errore 429 senza retry; Ctrl+C con prefisso sealed e close del client; input senza
metadati con una sola lettura exchangeInfo; partial acquisition senza winner;
binding delle pagine senza overwrite; hash tamper/missing/extra e report riproducibile.

Le regressioni includono Pair Selector, Market Data, exporter e gate di storia,
test E1 e tutti i 42 test E2A. Gli ignore nel comando pertinente riguardano soltanto
script live opt-in: nessun test frozen è modificato, indebolito o nascosto. Il runner
storico non scopre il package nuovo, testato separatamente.

I sei ERROR e due FAIL della suite completa provengono dai medesimi test frozen
di book fidelity/source pin, con `environment differs from frozen pin`. Non si
cambiano pin o aspettative per rendere verde la suite. I traceback completi sono
confrontati, non solo l'ultima riga.

Due tentativi della demo nell'ambiente limitato sono stati interrotti prima di
produrre output; le esecuzioni successive nella stessa modalità locale usata per
le regressioni sono completate con HTTP finto e clock fissi. La demo non è una
raccolta MEXC né un benchmark economico. Sono pubblicati solo i risultati derivati
compatti, marcati SYNTHETIC_FIXTURE; dataset originali di test rimangono locali.

| Requisito | Qualifica |
|---|---|
| API pubbliche CCXT, rate limiter, pagine/budget espliciti | PASS offline |
| Cutoff preciso, closure, raw order, duplicati, gap e OHLCV validi | PASS offline |
| Disponibilità originale point-in-time | NOT_PROVEN, mai dichiarata come PASS |
| Metriche quantitative e indipendenza dai dati futuri esclusi | PASS offline |
| Ranking E1 e strategia preservati | PASS |
| Tokenizzazione solo con tag pubblico; altro UNKNOWN | PASS offline e fonte salvata ispezionata |
| Report/descriptive output riproducibili | PASS su input identici, fra processi |
| E2A e tutti i file preesistenti intatti | PASS |
| Disponibilità live OHLCV delle 21 coppie | NOT_TESTED; solo avvio manuale futuro |
| Crossing, trade aggressivi, fill, FIFO, P&L, edge | NOT_EVALUATED |

Comandi esatti in REPRODUCE.md e nei JSON accanto ai log; overhead del runner
può differire dalle durate pytest/unittest riportate nelle tabelle.
