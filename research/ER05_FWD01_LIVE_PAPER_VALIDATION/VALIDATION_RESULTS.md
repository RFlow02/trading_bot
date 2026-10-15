# Validazione software

| Controllo | Risultato e ambito |
|---|---|
| Suite baseline completa | 3.467 test; 2 failure e7 errori, classificati sotto |
| Suite modificata ampia | 3.522 test; esattamente gli stessi ID failure/error; eseguita prima degli ultimi test tool |
| Regressioni finali owner | 2.205 PASS, nessun errore; recovery/Paper/OMS/Accounting/Risk/Quote/Market Data/integration e wrapper |
| FWD su hash seed12345 | 59 PASS prima degli ultimi tre test research |
| Ultimi tool FWD | 8 PASS: include nuovo catalog binding, gate capture reale e lato trade REST |
| FWD finale completo |62 PASS, seed0, con runner consegnato |
| Verifica sul repository originale |72 PASS, seed12345, FWD finale più attestazione runtime |
| E3B causale/native/economia/EXE/RCA/SIM1/SIM2 | 257 PASS +13 subtest, seed12345 |
| Paper pytest | 233 PASS +22 subtest |
| Differenziale nativo | 28 traiettorie,0 mismatch, witness in engineering_results |
| Qualifica archivio adattata | 42 scenari legacy PASS, nessun input mancante; non è qualifica del piano FWD |
| Trial5 | L1 QUALIFIED_EVIDENCE, L2 EXACT su32 CP; L3/L4 non eseguiti |
| Prospettico | Protocollo derivato e analizzatori E3B/EXE/RCA su300 decisioni: audit PASS |
| Cattura alternativa fallita | Rifiutata prima del calcolo economico |

I conteggi si sovrappongono: non sono sommabili in un totale di casi indipendenti.
La suite ampia aveva otto problemi da pin ambiente Windows26200 contro26300: due assertion sul messaggio atteso e sei errori.
Non sono stati corretti cambiando test o pin congelati.
Il nono errore era dell'harness: il percorso dello script esterno compariva in sys.path e falliva l'attestazione.
Il runner è stato corretto per ammettere solo repository e runtime; i10 test di attestazione baseline sono poi PASS.
Le regressioni finali owner usano il percorso d'import corretto.

I test incrementali ripetono i17 test bridge e i29 scenari sessione/fault storici.
Coprono duplicati, riordino, corruzione, crash/COMMIT, ownership, esattamente-once, health, halt e recovery.
Nuovi casi: cache-owner e witness alterati, scrittura esterna/same-connection, budget, confronto full/incremental ad ogni CP di12 cicli.
Forecast: ≤100 equivalenza,101/1800, calendario native e fine sessione, configurazioni invalide.
Maker: default GENESIS identico, reject crossed, prima ACK e dopo restore.

Il test lungo e i boundary fixture sono descritti in PERFORMANCE_RESULTS.md e engineering_results/BOUNDARIES.json.
I boundary sono copie derivate: dopo FULL COMMIT un processo termina via os._exit senza close; il WAL viene riletto.
Solo il fixture disabilita l'autocheckpoint per lasciare il WAL pendente; la produzione conserva il proprio setting.
Sono testati CP1/101/999/1500/2000 e i3 tail incompleti dopoCP1500, con seed0/12345.
Non è una prova di perdita fisica di alimentazione.
Il primo helper boundary aveva rifiutato un sidecar WAL vuoto di0 byte lasciato dalle letture.
Il controllo è stato corretto: vuoto ammesso, non vuoto rifiutato; il log iniziale è conservato e i16 casi finali passano.
La determinazione storica con seed0/12345 è registrata in engineering_results/DETERMINISM.json.
L'esito post-trasferimento nel repository originale è aggiunto a POST_DELIVERY.json.
Nessun test abilita rete esterna; il loopback è ammesso esclusivamente per socketpair asyncio locale.
