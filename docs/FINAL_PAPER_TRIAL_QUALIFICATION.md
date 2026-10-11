# STARK — Final Paper Trial Qualification

Baseline: `63f58aa9360aa3cf2664fd4febeb77517b953950` (D1.4B-7). Qualifica del 11 ottobre 2026 sul runtime dedicato Windows. **Verdetto: CONDITIONAL GO** per il primo trial supervisionato, subordinato a una successiva autorizzazione esplicita dell'utente e al preflight della sua nuova Q0. Nessun consenso creato o firmato, nessuna sessione Paper execution-enabled avviata.

## Scelta quantitativa di Broute

**Adottato 65 ms.** Massimo operativo nei dati conservati train/OOS1/val2: 54.2551 ms. Il margine sale da 0.7449 a 10.7449 ms (+10 ms). Il modello nativo `CycleClock` aumenta la compensation di 10 ms: non viene cambiato alcun contratto frozen.

| Envelope di riferimento (Q0 pubblica D1.4B-6, bootstrap 120 s) | 55 ms | 65 ms |
| --- | ---: | ---: |
| Compensation | 1.655–1.657 ms | 1.665–1.667 ms |
| Latenza effettiva PLACE ACK | 1.725–1.727 ms | 1.735–1.737 ms |
| Latenza effettiva CANCEL | 1.715–1.717 ms | 1.725–1.727 ms |
| Visibilità ACK / CANCEL dall'invio | 1.600 / 1.600 ms | 1.600 / 1.600 ms |
| Prima decisione CANCEL / round trip minimo | indice 9 / 18 cicli | indice 9 / 18 cicli |
| Pending-new / cancel-pending | 1.920 / 1.920 ms | 1.920 / 1.920 ms |

Ricalcolati forecast di 40 e 50 cicli con `timing_envelope`, `opening_plan`, `PaperLatencyConfig` e Q0 originali. I 50 cicli renderebbero matematicamente possibile aprire per 33 cicli; **si conservano 23**, mantenendo il margine di 10 cicli e la durata qualificata. Le route in coda senza round trip sono escluse dalla finestra.

Riletti tutti i nove set di timing originali, outlier inclusi. Nei 10.560 campioni operativi train+val2: zero superamenti sia di 55 sia di 65 e di Bfeedback 120. Il limite Clopper–Pearson 95% per 50 cicli resta 1.408% per deadline, 2.817% per l'unione. 65 migliora il margine, non prova una riduzione statistica rispetto a 55: entrambi avevano zero superamenti operativi. I 2.640 campioni operativi OOS1 danno anch'essi zero superamenti di 65. Nessuna nuova campagna indipendente di latenza viene rivendicata. Restano le assunzioni di stazionarietà/indipendenza e l'esclusione dei carichi esterni pesanti; in val2 esterno resta un outlier route di 712,3 ms e Bfeedback resta vulnerabile agli stalli di storage.

## Envelope e piano congelato

- Broute **65**, Bfeedback **120**, P **1.000** ms; calendario assoluto, cadence **200**, max_step **250**, min_spacing **100**, loop guard **150** ms. Entrambe le deadline partono da D: 65 ms sono inclusi nei 120, quindi lo slack verso la cadence non diminuisce. Con il massimo pre-D di training (77,4018 ms), lo slack conservativo resta 2,5982 ms; lo scheduler salta gli slot persi e recupera con max_step 250.
- Finestra: **23** cicli; cutoff nella Clock locale ancorata al monotonic, **20.200 ms dall'inizializzazione**; chiusura sticky e nessun PLACE successivo.
- Ultimo PLACE ammesso: indice **22**; round trip osservabile fino all'indice **39**; forecast totale **40** cicli / **8 s**, drain minimo **3,4 s**; massimo dichiarato **50** cicli (**10 s nominali**, non un limite di wall time in presenza di slot saltati).
- Risk `pending_new` e `cancel_pending`: **1.920 ms**, uguali in trial e Risk; margine nominale **320 ms = cadence + Bfeedback**.
- Q0 richiesta all'apertura: **55.130 ms** = 50×200 + 120 + expiry 10 + shutdown 5.000 + closure 10.000 + sicurezza 30.000. Orizzonte Q0 dichiarato **175.130 ms** inclusi i 120 s massimi di bootstrap. La Q0 del trial autorizzato deve essere acquisita di nuovo e superare il forecast nativo; quella di questa verifica non è riutilizzabile.
- Capitale iniziale simulato **1.000 USDT**, **0 ETH**; budget bid **20 USDT**, ask **0**, un livello. Tutti gli altri parametri conservati.

Piano definitivo: `docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json`.

SHA-256 **canonico**, JSON con chiavi ordinate e separatori `,` / `:` secondo `canonical_sha256`:

`d6b13ad2f64f99bbfcf538f3eb085e61c22e030d4472e8cd7e612d3488d493bd`

Piano 55 precedente preservato nel Git baseline e nell'archivio come `plan_broute55_preserved.json`; hash canonico `71ae361d4da36a9973b69e1017de389e3e88a4d7a60d6313f11fe2e7c153dc07`. Il vecchio consenso, se esistesse, sarebbe rifiutato dal legame nativo all'hash del piano; non viene generato alcun nuovo consenso.

## Verifiche e preflight

- Runtime: **QUALIFIED_RUNTIME**, Python **3.14.7**, SQLite **3.54.0**; DLL effettivamente caricata dal runtime dedicato. Verifica integrale ripetuta: **4.670 file**, nessuno mancante, aggiunto o alterato. Manifest SHA-256 `cc24f2e608acebbe7add4c8e4f39f8c940bc6317d67ca60b429128dafc3b28ab`.
- **42 replay offline**: 55/65 × 11 scenari, senza/con fill (cutoff senza fill). Owner, Risk, OMS, PaperExchange, Accounting e WAL nativi; Clock e wire sintetici, nessuna rete. Invarianti: target entro cutoff, frontier crescente, START coerente con la sessione, assenza di burst, nessun PLACE dopo chiusura, massimo 50 cicli.
- Jitter persistente, ritardi pre-D di 25 ms, stallo 175 ms, stallo 450 ms e stalli 4×230 ms: drain completato; lag da 124/399/429 ms torna a zero. ACK massimo **1800 ms**, CANCEL massimo **1602 ms** (1602 con jitter); sotto Risk 1.920 ms. Compensation massima **2.148 ms** negli stalli con esposizione: non è una violazione, poiché la visibilità effettiva resta nei timeout grazie al recupero del frontier.
- Route di 60 ms: 55 rifiuta e mette in quarantena; 65 completa il drain. Route di 66 ms e completion di 160 ms: fail-closed anche con 65. Q0 in scadenza: `QUALIFICATION_EXPIRING`, ordine attivo → `HALT_NOT_CLEAN`. Cutoff prima del primo PLACE: zero comandi, drain CLEAN; il lag residuo di questo caso piatto non necessita recupero. Ogni fill residuo nei replay resta `HALT_NOT_CLEAN`.
- Suite completa sul runtime dedicato: **3.373** test in **330,704 s**, **3.365 superati**, **2 FAIL + 6 ERROR storici Research**. Identità e traceback uguali a `d1_4b7/full_final.log`: **zero regressioni**. Passati tutti i test interessati, inclusi Clock, scheduler, preflight/consenso, lifecycle/cutoff, Risk e crash/recovery WAL. Suite completa ripetuta **dopo il congelamento**: ancora **3.373** test in **330.717 s**, stessi otto esiti storici e zero differenze nei traceback (`postfreeze_verification.json`). Nessun test modificato o indebolito.
- Preflight pubblico nuovo: esecuzione **DISABLED**, **40/50** preflight nativi superati, incluso il primo. Q0/forecast, Health, backlog e adapter passano **50/50**. Gli altri **10** rifiutano solo per `VENUE_LAST_TRADE_STALE` (età superiore 2.003–2.901 ms contro il limite di 2.000): il gate conserva la sua soglia e impedirebbe aperture con riferimento stale. Il wrapper diagnostico esterno aggiunge solo `preflight()` al ramo disabled e verifica che non possa armarsi: codice produttivo invariato. Journal con **solo GENESIS**, zero START, route, PLACE/CANCEL/fill su dati live; halt **CLEAN**, closure **CONSISTENT_OBSERVATION**, catena con coda ancorata **QUALIFIED_EVIDENCE**.
- Prima Q0 residua: **106500 ms**, richiesta **55.130 ms** (slack **51.370 ms**); ultimo controllo **96.710 ms**. Compensation dalla Q0 effettiva **1658–1662 ms**, round trip dell'ultimo PLACE sempre entro indice 39, deadline candidate sempre 1.920 ms. Assenza di credenziali nel client pubblico verificata dal guard nativo; configurazione senza credenziali, nessuna lettura di `.env` o variabili credenziali nel percorso e nessun client privato istanziato.

Le evidenze D1.4B-7 sono state solo lette. Archivio nuovo: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/final_paper_trial_qualification/`, con i piani 55/65, forecast completi, replay/journal, log suite, preflight disabilitato e digest degli input originali. Manifest finale `MANIFEST_POST_FREEZE.json`, SHA-256 `a3a0449095bb6621abf4be4073adc33ea819e64aa50df51a0dd3d147a216aa25` (manifest precedente preservato); riepilogo verificabile in `docs/FINAL_PAPER_TRIAL_QUALIFICATION.json`. Conservati anche i tentativi diagnostici falliti: import root esterno rifiutato dall'attestazione, frame buffer omesso nella costruzione diagnostica, e aspettativa errata di lag zero nel caso cutoff già piatto; corretti solo nell'harness esterno. Un tentativo sandbox interrotto non aveva avviato replay.

## Condizioni operative e verdetto

**CONDITIONAL GO.** Primo trial solo con operatore presente, host quieto senza suite/benchmark/backup/carichi pesanti concorrenti, runtime dedicato attestato, session root nuovo ed esclusivo, piano e manifest ricontrollati. Prima del primo PLACE: acquisire una nuova Q0, bootstrap entro 120 s, margine ≥55.130 ms, forecast compatibile con 23/50 e timeout 1.920, Health valida, venue fresca e backlog zero. Nessun rinnovo Q0 durante ACTIVE.

Conservare i limiti di durata/budget sopra. Arresto nativo per deadline, Health/Risk, timeout, Q0, fault, interruzione operatore e limiti di cicli/skip. CLEAN richiede inventario piatto, nessun ordine attivo e riconciliazione MATCH; un fill può lasciare inventario e produrre `HALT_NOT_CLEAN`, da gestire come evidenza di simulazione senza cleanup artificiale.

P=1.000 ms resta un'ipotesi condizionale; completezza dei trade pubblici non provata, fill/P&L simulati non dimostrano eseguibilità o profittabilità. Power-loss fisico non qualificato. Queste condizioni impediscono un GO incondizionato. **Fermarsi dopo il commit minimo: l'esecuzione Paper richiede una decisione successiva ed esplicita dell'utente.**
