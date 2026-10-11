# STARK — D1.4B-6: WAL Durability & Adaptive Clock Qualification

## 1. Baseline, perimetro e decisione

Baseline verificata `841791a1055980078bb548d13f7189ef49cc3a4e`, repository `RFlow02/trading_bot`, branch concordato `master`. HEAD, master, origin/master e remoto erano concordi prima del lavoro. L'incremento adotta WAL+FULL **solo su runtime SQLite corretto**, conserva DELETE+EXTRA per le sessioni storiche e introduce discipline locale esplicita con ricampionamento preventivo senza sostituire l'autorità Clock.

H1 è chiuso nel perimetro software e prestazionale condizionale verificato con SQLite 3.54.0 e trial brevi; le code I/O restano possibili e provocano stop, non deadline inventate. H2 è corretto nel modello locale dichiarato e verificato oltre l'orizzonte precedente. Il rinnovo attivo per sessioni lunghe **non è implementato né qualificato**. La readiness del primo esperimento Paper resta **UNQUALIFIED**, distinta dall'accettazione del codice.

Review della baseline: D1.4B-5 documenta H1 con code DELETE+EXTRA fino a 2.879 ms e 5+5 superamenti fuori campione su 1.760 cicli; H2 con arresto dopo circa 80,5 s ACTIVE e slew −62 ppm. L'ipotesi di costo filesystem/antivirus nel report precedente non era dimostrata e non viene trattata come causa certa. Qui il confronto WAL/DELETE usa la stessa versione corretta 3.54.0 sullo stesso host; i numeri storici non vengono attribuiti alla nuova versione né cancellati.

Modifiche utente preservate byte per byte: `pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`, `Claude outputs/D1_3_3C_RECOVERY_CLOCK_UNAPPLIED.patch`. Hook preservati; nessuna riscrittura della storia. Risk, OMS, Accounting, QuoteEngine, PaperExchange/fill model, latenza base Paper, driver MEXC, supervisor e source pin CCXT non sono stati modificati. Non sono stati eseguiti Paper live, ordini reali, deploy o accessi privati. PLACE/CANCEL esistono soltanto nei replay deterministici offline con owner e modello nativi.

File dell’incremento (17 software/test/benchmark più questo report):

- `integration/integration_files/causal_clock.py`
- `integration/integration_files/clock_discipline.py`
- `integration/integration_files/public_clock.py`
- `integration/integration_tests/test_clock_discipline.py`
- `recovery/recovery_benchmarks/benchmark_trial_timing.py`
- `recovery/recovery_benchmarks/benchmark_wal_clock.py`
- `recovery/recovery_files/durable_journal.py`
- `recovery/recovery_files/fresh_session.py`
- `recovery/recovery_files/health_evidence.py`
- `recovery/recovery_files/history_inspection.py`
- `recovery/recovery_files/sqlite_recovery.py`
- `recovery/recovery_tests/test_durable_journal.py`
- `recovery/recovery_tests/test_session_continuity.py`
- `recovery/recovery_tests/test_sqlite_recovery.py`
- `recovery/recovery_tests/test_wal_durability.py`
- `research/run_mexc_recovery_shadow.py`
- `research/run_mexc_supervised_shadow.py`
- `docs/D1_4B_6_DURABILITY_ADAPTIVE_CLOCK_REPORT.md`

Evidenze esterne: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/d1_4b6/`. `before.json`, `software_frozen.json`, log originali, campioni NDJSON, benchmark, manifest e `delivery.json` permettono di distinguere codice verificato, esiti intermedi e commit finale. Gli esiti intermedi falliti sono conservati. I file sincronizzati del Project e i journal preesistenti non sono stati modificati.

## 2. Architettura e alternative

Unico driver/book MEXC, unico MexcStreamSupervisor, unico RecoveryCoordinator/FreshPaperSession e unico CycleClock. Composizione A: il consumer rimane sincrono sul feed event loop da snapshot a Recovery, senza yield. Il ricampionamento HTTP può cedere controllo **prima** della composizione: il feed continua, il backlog resta bounded, poi si acquisisce uno snapshot corrente originale. Nessun worker Recovery aggiuntivo.

DurableJournal conserva schema v1, ID unici, payload canonico, ordine seriale, BEGIN IMMEDIATE/INSERT/COMMIT e comportamento per COMMIT ambiguo. Cambiano soltanto modalità di storage qualificata, controlli runtime/capacità e checkpoint esplicito dell'owner. Nessun buffering sostituisce COMMIT. La certificazione di halt e la hash chain nativa continuano a governare Recovery/quarantena; il journal non diventa autorità di execution.

| Clock | Correttezza e rischio | Costo/manutenibilità | Sessioni lunghe |
|---|---|---|---|
| A: campagna fresca + monitor adattivo | Conserva Q0 e timestamp; termina a expiry | Minimo; nessun HTTP durante il trial | Più lungo del precedente limite spurio, ma entro Q0 |
| B: A + candidato preventivo | Continuità verificata; candidato non installato; timeout/disaccordo terminali | Una campagna bounded prima dello snapshot; pressione sul backlog misurabile | Prepara il rinnovo, **non estende l'autorità della sessione** |
| C: epoch Q0→Q1→Q2 attive | Richiede transizione atomica durevole, provenienza di ogni evento e replay delle operazioni pendenti | Cambia contratti frozen e attribuzione temporale; non giustificato per la prima Paper | Solo se dimostrata completa |

Scelta **B**, con monitor A riutilizzabile. C non viene simulata tramite reanchor o semplice overlap degli intervalli. Mancano identità/versionamento durevole, binding della qualificazione per eventi deferred e intenti pendenti, barriera atomica tra cicli riconciliati, replay/restart delle transizioni e prove multi-epoch. I test confermano che un candidato nuovo non può reinterpretare ricevute anteriori. Nessun secondo owner o nuova state machine di execution.

## 3. Runtime SQLite e matrice WAL

Il Python installato usa SQLite **3.50.4**. La documentazione SQLite segnala un difetto WAL-reset corretto nelle versioni 3.51.3+, 3.50.7 e 3.44.6 delle rispettive linee: il runtime installato non è accettabile per WAL. Guard preventivi rifiutano nuovi WAL e recovery WAL prima di aprire/creare il DB; DELETE storico resta supportato. [Fonte SQLite](https://www.sqlite.org/wal.html).

La qualifica utilizza **3.54.0 ufficiale**, DLL isolata nei soli processi di verifica, senza sostituire l'installazione Python. Archivio originale e provenienza conservati in `sqlite_runtime/`; SHA3-256 archivio `f5fb500c73a3afd89976386bb8e4fdc8b5b65c052e187fb1ada1f5de034cd45b`, SHA256 DLL `5ca6a16bdd2c5a5037b1e3a942d9ac1c66efe2def902b202d44774680a8a4656`. La riproduzione richiede l'esplicito bootstrap isolato di `run.py`; un normale avvio col runtime 3.50.4 fallisce chiuso. Anche la suite normale su quel runtime non è qualificata: i risultati qui riportati appartengono al runtime isolato dichiarato. `runtime_installed_final.json` conferma sul runtime reale il rifiuto prima della creazione del WAL, il rifiuto della recovery senza byte cambiati e il supporto DELETE+EXTRA. Non è stata effettuata una migrazione operativa globale. [Distribuzione ufficiale](https://www.sqlite.org/download.html).

| Prova | DELETE+EXTRA storico | WAL+FULL 3.54.0 | Evidenza/criterio |
|---|---|---|---|
| Modalità/reopen | DELETE e synchronous=3 | WAL e synchronous=2 | PRAGMA letti e verificati, nessun fallback |
| Conversione richiesta su file esistente | Rifiutata | Rifiutata | Nessuna migrazione silenziosa |
| START/PREPARED/FEEDBACK/CHECKPOINT | Contratti nativi conservati | Stesso ordine, visibilità dopo COMMIT | Reader concorrente, ID duplicati rifiutati |
| Kill prima/durante/dopo COMMIT | Prefisso atomico | Prefisso atomico | Processi OS realmente terminati |
| COMMIT riuscito/risposta persa | Contratto ambiguity nativo | Record presente al reopen | Nessun retry, nessuna assunzione di assenza |
| Recovery non checkpointato | Hot rollback nativo conservato | DB+WAL+SHM originali | Kill, reopen, preflight, hash chain e inspection |
| Hash/tampering/quarantena | Suite nativa | Suite nativa + WAL | Nessun MATCH artificiale; integrità rifiutata |
| Lease/lock/read-only | Suite nativa | Lease liberata dopo kill, writer lock rifiutato | Un owner seriale; nessun writer diagnostico |
| Reader trattiene checkpoint | N/A | PASSIVE incompleto/TRUNCATE busy | Dopo release TRUNCATE completo, record conservati |
| Automatico/esplicito | N/A | Auto CP testato; PASSIVE/FULL/RESTART/TRUNCATE | Risultati busy/log/copied originali |
| Filesystem pieno/I/O | Contratti nativi | SQLITE_FULL reale e IOERR iniettato | Istanza chiusa, prefisso confermato conservato |
| Archivio chiuso read-only | Byte preservati | Byte e directory preservati | Nessuna creazione artificiale di sidecar vuoti |
| Runtime vulnerabile | DELETE ammesso | WAL rifiutato | Nessun DB vuoto creato o recovery avviato |

Auto-checkpoint nativo **1000 pagine**, non disabilitato. WAL verificato prima di ogni append rispetto a **64 MiB**; superamento chiude l'istanza senza eseguire. È un limite prima della transazione: un singolo payload molto grande può oltrepassarlo prima del controllo successivo; non è una quota filesystem assoluta. Il profilo verificato usa payload nativi rappresentativi e reader brevi. Nessuna coda illimitata introdotta.

Un archivio WAL chiuso senza `-wal` usa read-only immutable **solo sotto il contratto di accesso seriale esterno** per evitare nuovi sidecar. Con WAL presente il reader usa mode=ro e legge i dati originali non checkpointati. Non usare immutable per una base che cambia in concorrenza, non copiare il solo DB live e non cancellare sidecar per ottenere una storia apparente. I certificati/hash nativi continuano a rifiutare storia incompleta.

## 4. Crash/restart e limite della durabilità

Il test parametrico termina forzatamente 8 processi reali: 2 modalità × prima, due tentativi durante e dopo COMMIT. Durante: trace callback prima dell'istruzione, rilascio e kill immediato/1 ms; l'esito può essere assente o presente, mai parziale. Non si pretende di sapere l'istruzione esatta del crash. Dopo un append confermato il record deve essere presente; prima di COMMIT deve essere assente. Altri processi vengono uccisi con WAL non checkpointato, con storia nativa di 4 checkpoint e con SessionLease detenuta.

`SQLITE_FULL` viene provocato dal limite reale di pagine SQLite durante un'allocazione grande: verifica il percorso motore/rollback, non esaurisce il disco dell'utente. IOERR del checkpoint viene iniettato; non è una disconnessione fisica del dispositivo. Le prove di processo lasciano attivo OS/cache/controller: **non sono power-loss test**. Il contratto FULL dipende dal VFS e dall'onestà delle sincronizzazioni dello storage. [Synchronous SQLite](https://www.sqlite.org/pragma.html#pragma_synchronous), [atomic commit SQLite](https://www.sqlite.org/atomiccommit.html).

## 5. Modello matematico Clock e invarianti

Un ReceiveClock originale è `(wall_ns, monotonic_before_ns, monotonic_after_ns)` immutabile. Per due osservazioni p,c, il disaccordo locale compatibile con i bracket è:

```
Ilocal = [Δwall − (c.after − p.before), Δwall − (c.before − p.after)]
Tlocal = J + ceil(max(0,c.after − p.before) × ρlocal / 10^6)
```

Regressioni wall/monotonic restano errori indipendenti. Se Ilocal è disgiunto da `[-Tlocal,+Tlocal]`, il guard rifiuta. `J=5 ms` e `ρlocal=100 ppm` sono **assunzioni esplicite**, separate dai 100 ppm exchange. Se local_drift_ppm è assente, si conserva il guard storico fisso. Si verifica anchor originale, coppia adiacente e riferimenti di regime bounded (128, spaziatura derivata J/ρ). A 180 s il bound dall'anchor è 23 ms, mentre il confronto adiacente resta circa 5 ms: una deriva progressiva non viene scambiata per un salto. Discontinuità inferiori all'incertezza dichiarata possono restare non falsificate.

Displacement originale e frequenza relativa `Fraction(10^6 × (Δwall−Δmono), Δmono)` sono diagnostici. La stima non altera intervalli, local_ms, cutoff, compensation, deadline o frontier; non viene usata come bound. Nessuna correzione di time.time_ns(), reanchor, offset medio, RTT/2 assunto, timestamp ritoccato o riclassificazione della storia.

L'intervallo exchange resta la formula nativa con aritmetica intera outward. Con `tq=serverTime`, u=quantizzazione+server/event skew, ns/ms=M:

```
lower(m) = floor(((tq−u)M² +(M−ρexchange)(m−response_mono)) / M²)
upper(m) = ceil (((tq+u)M² +(M+ρexchange)(m−request_mono )) / M²)
```

Disponibilità solo da response originale a expiry. Eventi devono soddisfare `event_timestamp <= upper(receipt)`, e admission nativa conserva availability≤D, target≤lower(D)−P, frontiere strettamente crescenti e DEFER senza lookahead. Health mantiene freshness, top identity/provenance, skew exchange, riconciliazione prima di D e motivi nativi. Cambia soltanto il confronto locale, con il modello dichiarato; non si alzano i limiti Health per evitare stop.

## 6. Ricampionamento preventivo e continuità

Il monitor prevede quattro orizzonti conservativi: expiry; ampiezza exchange residua divisa per 2ρexchange; margine Health rispetto alla wall originale diviso per ρexchange+ρlocal; envelope locale finito a expiry meno il displacement, diviso per ρlocal. L'orizzonte sicuro è il minimo. Il lead è durata massima della campagna + guard di chiusura + `2J + massimo residuo adiacente osservato` + polling/reaction guard. Nessuna soglia fissa di reanchor.

Per la campagna pubblica: procedura≤30 s, chiusura≤30 s, loop guard 100 ms, polling 25 ms; lead circa 60,235 s. Se il margine è già ≤procedura+guard, stop terminale. Se raggiunge il lead si acquisiscono 20 campioni originali usando keep-alive già caldo, registrando validi e rifiutati; si sceglie il più stretto con aritmetica nativa, senza media degli offset. Timeout, campioni incoerenti/disgiunti o regressioni fermano il trial.

Il candidato viene conservato **senza installazione**. Si verifica overlap vecchio/nuovo al punto osservato, ordine delle campagne e compatibilità delle proiezioni locali nel modello esplicito. Overlap è un controllo necessario, non un certificato multi-epoch. A fine prova si ripete il controllo contro Q0 ed esegue una nuova osservazione `/api/v3/time` indipendente; la closure non corregge cicli precedenti. Q0 resta valida per l'intera prova, expiry terminale e nessun fallback allo stimatore. Questo protocollo può supportare la preparazione di una futura sessione, non continuare una sessione oltre expiry.

## 7. Benchmark, budget ed envelope

Misure CPU/I/O reali, Clock/feed dei replay sintetici esplicitamente dichiarati. Medesimo host/volume, entrambe le modalità con DLL 3.54.0. Tre campagne alternano DELETE/WAL, WAL/DELETE, DELETE/WAL; 60 DB per modalità/campagna, 124 payload nativi START/PREPARED/FEEDBACK/CHECKPOINT, **22.320 append per modalità**. Carico: scrittura 4 KiB con fsync ogni 20 ms e reader mode=ro breve ogni 25 ms. Surrogato dichiarato, non worst case del computer. Campagne finali sequenziali, nessuna suite o Shadow concomitante.

| Campagna/modalità | n | p50 ms | p95 | p99 | p99.9 | max |
| --- | --- | --- | --- | --- | --- | --- |
| 0 DELETE | 7440 | 3.429 | 4.311 | 19.165 | 175.622 | 232.270 |
| 0 WAL | 7440 | 1.992 | 3.441 | 3.744 | 35.792 | 53.428 |
| 1 WAL | 7440 | 2.060 | 3.535 | 3.954 | 7.301 | 27.216 |
| 1 DELETE | 7440 | 6.056 | 8.334 | 22.158 | 167.212 | 3427.949 |
| 2 DELETE | 7440 | 3.528 | 4.508 | 19.442 | 189.094 | 233.336 |
| 2 WAL | 7440 | 1.101 | 1.416 | 1.935 | 26.861 | 92.442 |

Checkpoint PASSIVE SQLite, 60 per campagna WAL:

| Campagna | p50 ms | p95 | p99 | p99.9 | max |
| --- | --- | --- | --- | --- | --- |
| 0 | 2.979 | 4.821 | 5.231 | 5.231 | 5.231 |
| 1 | 3.022 | 4.651 | 5.351 | 5.351 | 5.351 |
| 2 | 2.241 | 2.967 | 4.006 | 4.006 | 4.006 |

WAL finale sempre 2.500.872 byte (607 pagine log/copied), poi TRUNCATE a zero in 180/180 DB. Reader busy DELETE 39 complessivi, WAL zero. Questa misura osserva 607 pagine e non viene confusa con l’auto-checkpoint a 1000.

| Replay/misura | n cicli | p50 ms | p95 | p99 | p99.9 | max |
| --- | --- | --- | --- | --- | --- | --- |
| baseline_delete D→route | 880 | 15.023 | 29.275 | 37.294 | 195.847 | 195.847 |
| baseline_delete D→completion | 880 | 31.031 | 48.585 | 72.399 | 206.208 | 206.208 |
| baseline_delete owner intero | 880 | 35.979 | 54.877 | 78.281 | 212.825 | 212.825 |
| training_wal D→route | 3960 | 5.787 | 7.410 | 8.739 | 41.658 | 54.400 |
| training_wal D→completion | 3960 | 12.340 | 15.909 | 17.520 | 61.155 | 76.393 |
| training_wal owner intero | 3960 | 20.411 | 26.344 | 39.097 | 108.901 | 118.296 |
| out_of_sample_wal D→route | 1320 | 4.108 | 5.269 | 5.694 | 38.282 | 38.924 |
| out_of_sample_wal D→completion | 1320 | 8.818 | 11.482 | 12.216 | 45.206 | 45.880 |
| out_of_sample_wal owner intero | 1320 | 17.060 | 22.134 | 23.461 | 55.776 | 56.623 |

Training: 135 halt CLEAN/45 rifiuti per esposizione; controllo DELETE 30/10; fuori campione 45/15. Tutti drenati. Superamenti effettivi fuori campione: **0/1320 route oltre 55 ms e 0/1320 completion oltre 77 ms**; training e controllo zero oltre 213/239 ms. I fixture temporali non fanno enforcement sulle misure CPU/I/O: queste violazioni sono calcolate indipendentemente dai timestamp sintetici.

Verifica aggiuntiva, eseguita separatamente dopo suite/Shadow: 3 WAL longevi ×1500 append, 1000 pagine di auto-checkpoint nativo, stesso carico. NOOP legge i contatori senza effettuare copia. Aumento delle pagine copiate a ≥1000 identifica 7 checkpoint automatici per campagna: **21 totali**. Costo incluso nell’append/COMMIT, non isolato dal fsync.

| Campagna auto | p50 append ms | p95 | p99 | p99.9 | max | max COMMIT con auto CP | max WAL byte |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 2.057 | 3.593 | 3.916 | 7.754 | 8.113 | 8.113 | 4148872 |
| 1 | 1.997 | 3.494 | 3.774 | 7.175 | 8.324 | 8.324 | 4148872 |
| 2 | 2.071 | 3.635 | 4.051 | 7.527 | 7.911 | 7.911 | 4148872 |

Reopen conserva tutti i 1500 record per DB. PASSIVE finale 2,819–3,049 ms; FULL/RESTART successivi sono su log già copiato e non rappresentano il costo di copiare un WAL pieno; TRUNCATE 0,281–0,311 ms, zero byte. Le prove col reader trattenuto coprono separatamente busy e capacità.

Guard candidato per il futuro runner completo: **175 ms** = ceil a 25 ms di (118,2965 ms owner training +36,7537 ms massimo timer Shadow). Il guard Shadow resta 100 ms (massimo corpo consumer 44,714 ms); il nuovo guard è una derivazione diagnostica, non un bound garantito né una modifica retroattiva. Cadence 200 ms resta superiore a 175 ms e Bfeedback+lag misurato. `shadow_audit.json` conserva derivazione e limiti.

La prima campagna `io/` è conservata separatamente: una parte si è sovrapposta ai test e contiene un massimo WAL **760,723 ms**. È uno stress reale, non viene eliminato né usato come campione intercambiabile per la calibrazione finale. Anche il massimo WAL finale 92,442 ms mostra che un budget 77 ms non è un bound assoluto dello storage; le violazioni devono arrestare il trial. Le code e la differenza fra campagne impediscono promesse deterministiche basate sui quantili.

Replay completo nativo: training 180 trial/3.960 cicli WAL, controllo DELETE 40/880 e fuori campione 60/1.320 WAL. Una PLACE e una CANCEL per trial offline; tutti i trial drenano, senza errori. Un quarto produce fill reale del modello nativo: il rifiuto di halt per esposizione residua è atteso e preservato, non viene chiamato CLEAN né flattenato artificialmente.

Budget derivati su **D→route e D→completion completi**, non su un modello con un unico COMMIT lento: Broute=55 ms, Bfeedback=77 ms. Con 3.960 campioni e zero superamenti, upper Clopper–Pearson 95% per ciclo 0,0007562, proiezione a 30 cicli 0,02244 per ciascuna deadline. Sono numeri **condizionali** a campioni exchangeable/indipendenza e stazionarietà non dimostrate; non una garanzia o probabilità certificata live. La selezione del budget sul training aggiunge limite di selezione; il fuori campione è separato e più piccolo, insufficiente da solo a certificare il target probabilistico. Nessuna modifica al criterio nativo di invalidazione della deadline.

Cadence candidata 200 ms = arrotondamento a 25 ms di max(step nativo 200, Bfeedback+12 ms lag p99 storico candidato). Dopo Shadow si riporta separatamente il guard candidato ricavato dal massimo intero owner+timer lag, senza applicarlo retroattivamente alla prova.

Forecast nativo dichiaratamente sintetico con RTT=300 ms, età Q=60 s, quantizzazione=1, skew=50, drift=100, P=1000, basi Paper congelate 40/70/30/60 ms, 30 cicli: apertura massima 13 cicli, ultima apertura 12, drain previsto entro ciclo 29, compensation 1671 ms, Risk pending_new/cancel_pending candidato **1877 ms** con margine cadence+Bfeedback=277. Il fuori campione usa questa geometria e drena effettivamente in 22 cicli. Risk è configurato solo nei fixture tramite la funzione trial esistente; le altre soglie restano native. Per una futura sessione l'envelope va ricalcolato con la qualificazione pubblica realmente scelta e con margine per startup, chiusura e expiry. Non è stato installato un piano Paper live.

## 8. Shadow pubblica e qualifica delle assunzioni

Piano congelato prima della run: 360 s, 10.000 frame, raw/diagnostica Clock≤32 MiB ciascuno, driver≤512 frame/8 MiB, pending adapter≤100.000, trade retention≤10.000; 50 GET pubbliche/8 MiB REST, startup≤15 s, richieste≤5 s, campagne≤30 s, closure≤30 s. Solo ETH/USDT, nessuna credenziale. Timer event loop originale call_later bounded, senza thread aggiuntivi. Stop/shutdown affidati a owner/supervisor esistenti.

| Esito/qualifica | Misura |
| --- | --- |
| Stop | DURATION_LIMIT; nessun fault; Recovery HALTED, supervisor chiuso, zero errori |
| Orizzonte | 360,714 s feed inclusi startup/closure; 349,126 s ACTIVE; 348,392 s ACTIVE fino all’ultima osservazione |
| Feature | Complete dopo 68,673 s; 291,307 s complete; 1847 snapshot incompleti per volatilità, 171 bootstrap |
| Recovery/Health | 9227 OBSERVED; tre cause Health OK ×9227; MARKET_BOOK_OBSERVATION_DIFFERS=0/9227, FEED_NOT_AVAILABLE_AT_CUTOFF=0/9227 |
| Originali | 7494 binari =7478 trasferiti+16 suffix conservati; zero duplicati/gap; 2.911.258 byte binari, 28.179.294 byte evidenza frame/suffix |
| Feed | 3470 book publication (~9,939/s ACTIVE), 644 cambi top effettivi (~1,845/s); 2 regressioni publication registrate, zero duplicate trade |
| Provenance | CCXT pin verificato; una snapshot pubblica nativa; nessun reconnect/recovery attempt, lineage/generation=1 |
| Backlog | Driver picco135/512 e40975/8MiB; buffer conversione1312/10000; pending diagnostici87542/100000; zero overflow |
| Execution | Zero admitted/deferred Paper, zero avanzamenti frontier, zero cicli/ordini/risposte execution; 87542 eventi unadmitted dichiarati al close |
| Clock Q0 | 20/20 validi, zero rifiutati; indice14; RTT273,0952 ms; intervallo alla selezione376 ms, widths osservate377–448 ms |
| Clock horizon | Anchor→expiry383,798 s; 29,620 s residui dopo closure; 11245 originali e8 riferimenti di regime |
| Deriva | Disaccordo finale−5,8017 ms, stima diagnostica−16,3993 ppm; nessun reanchor/correzione |
| Preventivo | Trigger329,772 s da start, margine60,228 s; campagna6,362 s,20/20 validi indice17 RTT266,4067 ms; overlap coerente, candidato non installato |
| Closure | Nuova osservazione originale indipendente CONSISTENT_OBSERVATION contro Q0; nessuna validazione retroattiva |
| Falsificazioni | 7478 publication timestamp +1345 trade timestamp +9227 cutoff snapshot/reconciliation verificati offline; zero violazioni |
| REST | 46/50 GET,142292/8MiB byte;43 riusi; recorder non impone limite body prima del parse: perimetro osservato, non bound di memoria ostile |
| Trade WS/REST | 0 verificati,1345 non comparabili;201 righe REST,0 ID comparabili; retention coverage NON provata |
| Venue | 553 osservazioni LAST_TRADE_STALE,8673 OPEN diagnostiche; prova sulla quantità minima rifiutata per MINIMUM_NOTIONAL, senza modifica o routing |
| Shutdown | Owner8,814 ms; totale484,651 ms; suffix originali conservati, unresolved0 |

| Metrica Shadow | n | p50 ms | p95 | p99 | max |
| --- | --- | --- | --- | --- | --- |
| receipt_to_consumer_ms | 7478 | 21.826 | 35.671 | 3545.345 | 6398.039 |
| receive_to_available_ms | 7478 | 0.235 | 3.037 | 621.461 | 4022.016 |
| snapshot_to_shadow_ms | 9227 | 0.370 | 0.510 | 0.557 | 44.435 |
| receipt_to_shadow_ms | 9227 | 56.666 | 100.320 | 104.175 | 286.952 |
| recovery_ms | 9227 | 0.338 | 0.468 | 0.509 | 0.693 |
| reconciliation_ms | 9227 | 0.134 | 0.189 | 0.211 | 0.325 |
| health_ms | 9227 | 0.031 | 0.045 | 0.049 | 0.095 |
| event_loop_lag_ms | 11245 | 5.850 | 9.458 | 11.622 | 6373.489 |

| Diagnostica | n | p50 ms | p95 | p99 | max |
| --- | --- | --- | --- | --- | --- |
| decode_ms | 7478 | 0.117 | 0.580 | 1.147 | 59.081 |
| adapter_ms | 9226 | 0.003 | 0.456 | 0.970 | 27.028 |
| publication_age_upper_ms | 7478 | 358.000 | 377.000 | 380.000 | 436.000 |
| event_loop_timer_lag_ms | 11674 | 5.845 | 9.593 | 11.795 | 36.754 |

Publication age lower può essere negativa (minimo dell’intervallo non prova un’età negativa); upper massimo436 ms<P candidato1000. Disponibilità effettiva arriva fino a4022 ms nel bootstrap e receipt→consumer fino a6398 ms durante attese: non vengono equiparate a P né nascoste. Health usa lo snapshot corrente e la disponibilità originale; gli eventi diagnostici accumulati non vengono ammessi alla Paper. Le 60 differenze ticker raw rispetto al book condiviso sono diagnostiche e non un falso MATCH del book autorevole.

Una frequenza−16,4 ppm rimane condizionale al modello 100 ppm; il disaccordo originale supera i5 ms senza falsificarlo. Le pubblicazioni future, salti e expiry sono ancora controllati. Il pending diagnostico al87,5% della capacità impedisce di estrapolare questa Shadow a durate arbitrarie: un’esecuzione economica deve qualificare il consumo/settlement reale, non alzare la capacità per evitare stop. I gate nativi del summary restano tutti UNQUALIFIED; solo acquisizione pubblica è qualificata nel perimetro e feature/Health sono complete/OK nelle osservazioni indicate.

Le durate Recovery/Health Shadow escludono START/PREPARED/routing/advance/CHECKPOINT: non sostituiscono il benchmark completo. Il vecchio indicatore `event_loop_lag_ms` è ritardo della schedulazione del consumer e include la pausa HTTP preventiva; il nuovo timer misura ritardo effettivo dell'event loop anche durante le attese HTTP. La differenza non viene nascosta.

Assunzioni: quantizzazione 1 ms, server/event skew 50 ms, drift exchange/local 100 ppm e jitter locale 5 ms restano **condizionali, non dimostrati universalmente**. I campioni, guard avversariali, confronti originali e closure costituiscono falsificazioni/verifiche nel perimetro osservato. P=1000 ms resta candidato: età upper misurata e confronto WS/REST dei trade non provano assenza di eventi tardivi o persi fuori dall'intersezione/retention. Nessuna correzione retroattiva. Budget economici completi live **UNQUALIFIED**, feature qualificate soltanto dove effettivamente disponibili. Nessuna deduzione di garanzia da percentuali senza errori.

## 9. Test, mutazioni e regressioni

Finale con software congelato e SQLite 3.54.0: **48/48** guard WAL/Clock/trial; **924/924** mirati Clock, Recovery, OMS, Risk, lifecycle e closed loop; suite richiesta `python -B run_tests.py`: **3.343 test, 3.335 pass, 6 ERROR e 2 FAIL Research storici**. Baseline 3.316 test, incremento +27. `regression_final.json` confronta identità, cause e tracce originali, non soltanto il numero: tutti gli otto esiti sono identici. Nessun skip/xpass, source pin modificato o runner ripulito per rendere verde la suite.

La review finale ha rimosso due override DELETE inseriti eccessivamente nei test di interruzione della registrazione, esercitando nuovamente il nuovo WAL. L'override rimane soltanto nel fixture fisicamente storico v1. I test lineage sono stati ripetuti con successo e la suite completa ripetuta sul set finale (`full_final.log`). `software_frozen_before_final_test_review.json` e il freeze finale mostrano che cambia soltanto quel file di test: codice produttivo, benchmark, guard e relativi test di mutazione/Shadow sono identici alle versioni verificate.

**15/15 mutazioni rilevate** sul software finale: runtime fix, FULL, COMMIT, ambiguity close, capacità WAL, migrazione, reader sealed, guard locale, deriva lunga, outward rounding, expiry, lead, intervalli disgiunti, hot-swap illegittimo, failure latch. Ogni mutazione avvia un test reale e deve fallire; errori di import/sintassi non contano come detection. Mutazioni in memoria di un processo isolato, mai nei file produttivi. Log iniziali e ripetizione finale separati.

Avversariali: ±62/±100 ppm, oltre 100 con accelerazione/inversione e riferimenti di regime, jitter al limite/+1 ns, salto wall ±10 ms, monotonic regressivo, candidate disgiunto, timeout e rinnovo fallito/tardivo/anticipato, expiry in ciclo con contesto invalidato, preservazione dell'anchor e rifiuto di reinterpretare ricevute anteriori. Le prove native mantengono cutoff/deferred/Risk/Recovery/restart; non si dichiarano provate transizioni epoch che non esistono. Una run senza fault non sostituisce questi test negativi.

Review: controllo manuale del diff, delle formule, della precedenza dei guard, delle transazioni, dei reader e degli hash frozen. Non è stata fornita né eseguita una review indipendente separata; non si attribuisce questa autoreview a un reviewer indipendente. Gli esiti intermedi dei test e l'errore nel primo script di confronto sono conservati; il confronto finale corretto non richiede rieseguire una suite il cui codice è rimasto identico.

## 10. Problemi residui classificati

| Severità | Problema | Effetto e prossimo requisito |
|---|---|---|
| CRITICAL | Nessun nuovo difetto dimostrato nel perimetro congelato | Non equivale a prova dell'assenza di difetti; runtime WAL vulnerabile viene rifiutato |
| HIGH | Runtime operativo installato 3.50.4 | Adozione esplicita e verificata di SQLite corretto prima di nuove sessioni WAL; bootstrap di prova non è deploy |
| HIGH | Assunzioni P/skew/drift e deadline live condizionali | Qualifica dell'esperimento e margini con dati/clock effettivi; nessuna EXPERIMENT_READY ora |
| HIGH per completezza | Nessun ID trade comparabile WS/REST nella Shadow | Zero omissioni misurate non significa completezza: la run verifica zero ID comuni; serve evidenza indipendente sufficiente |
| HIGH per sessioni lunghe | Rinnovo attivo multi-epoch assente | Servono barriera/identità/evidenza durevole, deferred e pending, replay/restart; fermarsi entro Q0 |
| MEDIUM | Coda I/O estrema e carico non stazionario | WAL migliora il profilo, non elimina lo stop; campagne ulteriori se cambia carico/runtime/volume |
| MEDIUM | Power-loss, storage/controller non fisicamente qualificati | Process crash e SQLite_FULL non sostituiscono power cut/fsync del dispositivo |
| MEDIUM | Venue band al D rispetto all'arrival; last-trade/window non journaled | Residui D1.4B-5 preservati; niente garanzia venue economica dai replay |
| MEDIUM | Recovery venue violation e conversione bootstrap prima della prima execution | Restano requisiti per un runner economico; questa Shadow non esegue |
| MEDIUM | Limite 64 MiB controllato prima dell'append e reader immutable seriale | Perimetro di payload/accesso esplicito; niente quota universale o backup live del solo DB |
| LOW | Otto esiti Research storici | Identici e preservati, non attribuiti a questo incremento |

Il precedente modello prestazionale con un solo COMMIT lento non è usato per i nuovi budget; il relativo helper storico non viene riscritto. La campagna preventiva può trattenere il consumer per alcuni secondi: feed e timer proseguono, backlog viene misurato e la composizione riparte da dati originali disponibili, mai da uno snapshot inventato.

## 11. Giudizi finali e acceptance

**Software correctness: ACCEPTED nel perimetro qualificato** — WAL+FULL 3.54.0, modalità legacy preservata, fail-closed, owner nativi, disciplina con assunzioni esplicite, nessuna epoch attiva. Accettazione fondata su test, differenziale degli otto esiti, mutazioni, benchmark fuori campione, Shadow e review del diff; non pretende una suite totalmente verde o power-loss fisico.

**Experimental readiness: UNQUALIFIED** — nessuna autorizzazione implicita alla prima Paper live; runtime operativo e assunzioni causali/economiche vanno chiusi esplicitamente. H1/H2 trattati con evidenze nel perimetro breve dichiarato, non trasformati in promesse per orizzonti arbitrari.

**Operational readiness: UNQUALIFIED** — Python installato invariato/non idoneo al nuovo WAL, rinnovo attivo lungo assente, storage/condizioni live non integralmente qualificati. Il prossimo passo è una decisione verificabile sul runtime corretto e sul perimetro del primo trial, mantenendo queste protezioni.

Commit unico solo dopo acceptance, su `master`, includendo esclusivamente i 18 file dell'incremento. Hook normali preservati; push e concordanza HEAD/master/origin/master/remoto verificati e SHA registrato in `delivery.json` esterno. Nessuna sessione Paper live avviata da questo task.
