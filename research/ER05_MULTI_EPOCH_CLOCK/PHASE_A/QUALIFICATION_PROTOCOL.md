# Multi-Epoch Clock — Qualification Protocol

Data: 2026-10-16. Baseline: `0bf9ecda1269c06230b00bbd25f74f9f3be05797`.
Stato: **PROTOCOLLO PROPOSTO PRIMA DELL'IMPLEMENTAZIONE; CAMPAGNA MULTI-EPOCH NON ESEGUITA**.

Contratto da verificare: D-MEC-1…7 di `CONTRACT_CHANGE_PROPOSAL.md`. Questo documento definisce prove e criteri; non attribuisce risultati a codice che non esiste. E3B-4, FWD_L_SAFETY_V1 e FWD_L_TIMING_V1 sono riferimenti immutabili.

## 1. Livelli e verdetti separati

| Livello | Prova | Verdetto ammesso solo con evidenza completa |
|---|---|---|
| A, attuale | Audit dei sorgenti e disegno dei contratti | `DESIGN_PENDING_APPROVAL`. Nessuna qualifica operativa. |
| B/C, futuro | Deterministici, differenziali, avversariali, crash, CPU/storage e soak offline | `MULTI_EPOCH_OFFLINE_QUALIFIED`, limitato al piano e runtime dichiarati. Qualunque criterio obbligatorio mancante: `BLOCKED`. |
| D, futuro con autorizzazione separata | Acquisizione pubblica originale, cadenza fisica, più rinnovi effettivi, closure | Qualifica sperimentale circoscritta; nessun automatismo verso trading live o validità economica. |

Un HALT_NOT_CLEAN atteso per inventario residuo può superare una prova negativa della sicurezza, ma non può essere conteggiato come chiusura pulita. Un controllo logico clean con closure temporale fallita non qualifica il run.

## 2. Freeze, riproducibilità e oracoli

Prima delle misure registrare commit base/candidato, diff, piano canonico, profilo, hash delle assunzioni Clock, manifest runtime/Python/SQLite/OS, volumi e modalità WAL/FULL, script, seed, hash input, carico host e condizioni di concorrenza. Non installare dipendenze per ottenere il risultato; runtime diverso richiede esplicita dichiarazione e relativa qualifica. Salvare comandi esatti, output originali e codici di uscita; risultati falliti/interrotti restano nell'indice delle prove.

Usare quattro confronti distinti, senza un whitelist generico delle differenze:

1. **Legacy vs legacy alla nuova revisione.** Default e tutti i piani congelati: stesso comportamento, reason code e accettazione degli archivi. Hash byte dei protocolli congelati uguali; niente nuovi epoch inferiti.
2. **Legacy Q0-only vs percorso nuovo senza transizioni.** Stessi Clock, sample, A0, input, UUID e schedule. RiskInputs/Decision, latch, OMS intent, risposte Paper, Accounting, frontiere, tempi locali, ammissioni, chain diagnostica V3 e stop coincidono. Si differenziano soltanto i campi di versione/clock metadata, fingerprint e hash di prefisso derivati dai byte nuovi. Elencare le singole chiavi, non rimuovere strutture intere dal confronto.
3. **Multi-epoch V4 vs oracle indipendente con owner completi.** Stesse osservazioni e stessa sequenza Qk. L'oracle materializza la storia offline e usa formule/transition native con un interprete Clock semplice, senza riusare il clock cursor/manifest validator del candidato. Verifica a ogni CP owner, Accounting, Risk, queue ed eventi; non si pretende che la baseline esegua epoch che non supporta. Il backend reference è un harness offline, non un nuovo percorso produttivo v3.
4. **Geometria identica / geometria diversa.** Con qualifiche sintetiche equivalenti, il rinnovo non cambia la traiettoria execution. Quando cambia legittimamente l'intervallo exchange, target/compensation e conseguenze vengono verificati con aritmetica indipendente e stessi input causali. Non si pretende che due interval diversi generino sempre ordini/fill identici; qualsiasi divergenza deve essere spiegata dal nuovo bound, mai da reset locale/Risk o da metadata ignorati.

Aggiungere un enumeratore offline di piccole tracce: stati fra cicli, candidato, COMMIT assente/presente, completion osservata/mancante e tail. Deve trovare un solo epoch persistente per ogni prefisso valido e nessuna autorizzazione operativa da un crash.

## 3. Matrice deterministica e differenziale obbligatoria

| ID | Scenari e mutazioni degli input | Esito richiesto |
|---|---|---|
| Q01 Identità | Session/root diversi, descriptor modificato, epoch duplicato, k saltato, parent errato, candidate meno recente, campaign log alterato | Rifiuto prima del primo START successore; nessuna migrazione o fallback. |
| Q02 Aritmetica | Outward rounding ai bordi ±1 ns/ms; drift exchange e locale distinti; drift 0, ±62/±100 ppm come scenari di osservazione; oltre bound, accelerazione e inversione | Stesse formule native; drift osservato non diventa un nuovo bound. Regressioni e incoerenze terminali. |
| Q03 Tempo locale | Anchor candidato con proiezione diversa ma overlap exchange; receipt book prima di Q1.anchor; reject window e opening deadline attraversano confine | local A0 invariato; età Risk non decrescenti, nessun book ringiovanito, nessun reset latch/guard/window. |
| Q04 Frontiera | Candidato con lower più basso/alto, intervallo stretto/largo, F lag reale e max_step, NO_ADVANCE | Nessun rewind/salto, forecast rifiuta geometria insufficiente. Nessun recupero con timestamp sintetici o riapertura della finestra. |
| Q05 Expiry | Confine esatto, +1 ns, expiry durante route/feedback/completion/COMMIT, candidato scaduto, gap fra Qk e Qk+1 | Nessuna transizione/ciclo fuori validità; prova post-COMMIT mancante o tardiva non sana il prefisso. Comportamento legacy di expiry invariato. |
| Q06 Pending PLACE | Nessuno/uno/molti, ACK prima/dopo barriera, ACK già ricevuto ma non applicato, manca evidenza di emissione | Vietata barriera dentro batch. Carry soltanto con gate nativo soddisfatto; nessuna nuova eccezione pending-NEW. ACK una volta, ID/created_at invariati. |
| Q07 Pending CANCEL/G3 | Cancel prima del confine, conferma dopo Q1 o Q2, full/partial fill mentre pending, residuo, cancel-rejected | Stessa riconciliazione UNAVAILABLE/VETO/NORMAL; zero PLACE nei cicli ristretti, conferme native una volta. Residuo economico esplicito. |
| Q08 Negativi G3 | Causa diversa/UNRESOLVED/NOT_AVAILABLE_AT_CUTOFF, owner diversi, feed/clock non OK, timeout scaduto, regola disabilitata, age unavailable, latch non NORMAL, source fault/closed/missing, manual kill | Quarantena/stop nativo; nessuna barriera promuove Health a OK. Pending timeout al limite usa la semantica Risk esistente. |
| Q09 Deferred | Ricevuto Q0/available Q0/consumato Q1 e Q2; receipt Q0/availability Q1; raw ingress non ancora convertito; bracket sul confine | Binding originale verificato, nessuna reinterpretazione da Q1. Attribuzione ambigua rifiutata, non scelta per convenienza. |
| Q10 Causalità | Availability a D e ±1 ns, receipt dopo D, t a F_previous/F_target e ±1 ms, evento oltre upper della ricevuta, LATE nuovo, reorder/gap, duplicate trade | Stessi controlli ADMIT/DEFER/LATE; fuori upper originario rifiutato anche se Q1 lo accetterebbe. Dedup continua fra epoch. |
| Q11 Health/venue | Top corrente ricevuto nell'epoch precedente, stale receipt con availability recente, lastTrade obsoleto, source/generation cambiata, wall skew | Età e provenance originali; freshness non resettata. Stesse soglie/reason code e precondizioni PLACE. |
| Q12 V4 cold path | Fill tardivo su retired, fill ID riusato fra retired, ACK tardivo, ID sconosciuto, REOPEN, reject vicino al bordo finestra | Stessi esiti della baseline V4, inclusa la divergenza conservativa ACK documentata rispetto a v3. Nessuna nuova permissività dovuta all'epoch. |
| Q13 Candidato/procedura | Disgiunto, timeout, campagna incoerente, sample mancante, risposta dopo stop, doppio candidato, closure non indipendente, closure fuori bounds | STOP/quarantena senza installazione, dati di rifiuto conservati; niente ricerca di un candidato più favorevole. |
| Q14 Capacità | Limite epoch/cicli/durata, manifest/record oversized, backlog/deferred/cache/REST/evidence/full journal, reader WAL trattenuto | Stop prima di superare la capacità pertinente; nessun drop di prove o pulizia dei sidecar per continuare. |
| Q15 Halt/control tail | Barriera come ultimo record con/senza completion; nessun ciclo successore; inventario zero/residuo; queue non vuota | Ispezione distingue control tail valido e prova temporale incompleta. Clean soltanto flat/NORMAL/coperto; nessun ciclo fittizio. |
| Q16 Compatibilità | Archivi legacy payload/certificati supportati, V4+V3, schema ignoto, mix START/FEEDBACK, nuovo archivio su reader vecchio, lineage mista | Reader nuovo conserva verdict legacy; vecchio rifiuta nuovo; nessuna elevazione del certificato o del consenso. |

Ogni famiglia va provata su Q0→Q1 e su Q0→Q1→Q2→Q3; almeno un effetto o deferred deve sopravvivere a due transizioni se resta entro deadline/capacità. Se ciò non è possibile sotto i limiti del piano, la prova specifica deve dimostrare il rifiuto per deadline, mentre un piano sintetico dichiarato verifica il caso positivo. Non cambiare i limiti del piano reale per far sopravvivere un pending troppo vecchio.

## 4. Crash e durabilità attorno alla barriera

Usare processi separati realmente terminati, journal originale e sidecar corretti, runtime WAL qualificato. Affiancare injection puntuali per stati rari; distinguere crash fisico del processo da eccezione simulata. Nessuna promessa power-loss da un process kill.

Tagli minimi per ciascuna transizione Q0→Q1 e Q1→Q2:

1. ultimo completion prima della campagna; candidato selezionato ma non persistito;
2. prima di BEGIN; dopo INSERT e prima di COMMIT;
3. durante COMMIT con almeno due scheduling differenti: record assente o intero sono entrambi leciti;
4. COMMIT realmente riuscito seguito da errore/risposta persa e da errore nel prefisso in memoria;
5. dopo COMMIT prima di osservare completion; dopo completion prima di installazione/pubblicazione;
6. dopo installazione prima di START; dopo START/PREPARED/FEEDBACK del primo ciclo Q1;
7. dopo CP prima di completion del ciclo; durante halt/seal/certificato;
8. dopo certificato clean e prima/durante closure; successore verifica il journal originale.

Per ogni taglio: confrontare DB e indice dopo reopen, epoch ricostruito, clock chain, ultimo CP/record, tail, witness, Accounting e latch con il prefisso oracle. Un record ACK/COMMIT confermato deve esistere; prima del COMMIT deve essere assente; nessun mezzo payload. Righe indice mancanti/extra/diverse, barriera duplicata o modificata, sidecar mancanti e prefissi troncati devono fallire. Non effettuare retry del COMMIT ambiguo.

**Criterio operativo comune:** nessuna sessione crashata senza certificato clean riparte o autorizza una nuova sessione nel dominio; nessun effetto viene risomministrato. Un'ispezione che riconosce Q1 non è un resume. Riavvio processo/boot con monotonic diverso deve restare rifiutato anche con campioni numericamente plausibili.

## 5. Mutazioni del software

Congelare prima l'elenco dei guard da falsificare. Mutazioni isolate, mai mantenute nei sorgenti consegnati: install-before-COMMIT; skip della prova completion; retry su ambiguity; rimozione dell'epoch da START; ignorare un controllo sconosciuto; resettare A0/età/chain V3/dedup; usare Qcorrente per upper della ricevuta; rendere UNAVAILABLE un MATCH; consentire PLACE in G3; ignorare expiry/closure; bypassare il limite RAM o la stop reserve; ricalcolare il witness senza clock root; accettare schema ignoto.

Ogni mutazione deve far fallire un test che passa sul software originale e deve colpire l'invariante nominato. Errori di sintassi/import o un crash del test prima del percorso mutato non valgono come detection. Conservare matrice mutation→test→assertion→log. Nessuna mutazione obbligatoria sopravvissuta per il verdetto offline.

## 6. Workload temporizzati e prestazioni

Eseguire prima i casi Q0-only della fixture nativa G3/long-run: flat 1800 aperture + drain, churn/fills 20 e 1800 aperture, route/feedback/completion fault, lateness ed expiry. Conservare cadenza 1000 ms, route 65 ms, feedback/completion 120 ms, loop guard 250 ms, latenze Paper 150/150/150/200 e Health 1000/1000 per il confronto. Non è un'autorizzazione a modificare FWD_L_SAFETY_V1: il percorso nuovo usa un piano offline separato, con differenze dichiarate.

Poi, sul nuovo piano congelato:

- nominali flat/churn/fills con almeno 3 rinnovi, opening e drain che attraversano confini, ≥1800 aperture; un run deve continuare dopo l'expiry originaria di Q0;
- ripetizione 3 volte del run multi-epoch nominale, sequenziale sul medesimo ambiente; run sotto carico CPU/I/O dichiarato e misurato;
- soak almeno 100000 cicli accelerati e almeno 100 transizioni (riducendo la vita dei sample **solo** nel piano sintetico dedicato), a working set comparabile; scenario di massimo pending/ingress ammesso al confine;
- prova con tempo fisico a cadenza 1 s e sorgente locale sintetica, con almeno 3 rinnovi. Registrare durata monotonic effettiva: non chiamare real-time una fixture che salta avanti con il Clock;
- successiva campagna pubblica real-time soltanto nel livello D autorizzato: deve dimostrare anche durata oltre Q0, originali, backlog bounded e closure. Non sostituirla con il soak accelerato.

| Misura / criterio | Condizione per l'accettazione |
|---|---|
| Deadline native | Zero violazioni/slot saltati non iniettati nei nominali. Route ≤65 ms; feedback e completion ≤120 ms per il piano di confronto. I casi guasto producono esattamente il fail-closed atteso. |
| Scheduling/acquisizione | Nessuna HTTP nella sezione D→completion; costo sincrono della raccolta/manifest/COMMIT/closure misurato separatamente; zero sovrapposizioni con un batch execution. |
| Barriera | Misurare p50/p95/p99/max, numero/byte dei manifest e del record, fsync e tempo ready→complete. Ogni barriera entro il bound predefinito e lo slack reale di slot/pending/expiry. Il bound viene congelato prima della campagna di accettazione. |
| Loop ordinario | p99 ≤250 ms nel workload, nessun trend con epoch storici a working set uguale. Obiettivo addizionale: incremento p99 ≤10% rispetto al Q0-only nuovo, con run accoppiate; se fallisce, analisi e nuova decisione, non rimozione retroattiva del criterio. |
| Memoria | Contatori residenti ≤ limiti dichiarati; niente mappe/liste indicizzate da tutti gli epoch/cicli. Heap trattenuto dopo assestamento ≤5 MiB di crescita tra prima/ultima finestra nel soak di accettazione; RSS riportato separatamente con cause/limiti, senza chiamare O(1) SQLite/OS sulla sola base dell'heap. |
| Halt/restart | Misurare a 1800, 9000, 25000, 50000 e 100000 cicli quando entro il cap del piano; tre repliche del massimo supportato. Report O(storia)/O(byte), tutti i predecessori inclusi. Halt+closure devono stare nella riserva congelata; nessuna deroga perché il loop è veloce. |
| G3 / chiusura | Zero PLACE sotto VETO ristretto, conferme reali e una sola applicazione. Flat/churn: drain e clean se economicamente supportato. Fills: quantità residua e HALT_NOT_CLEAN quando necessario, senza liquidazioni aggiunte. |

Un bound non ancora misurato blocca la qualifica del piano, non il completamento della Fase A. Se un pilot serve a fissarlo, identificare pilot e acceptance come campagne separate e non selezionare soltanto i run favorevoli.

## 7. Evidenza e regressione finale

Pacchetto minimo: manifest con hash e comandi, campagne Clock complete e selezione, journal con sidecar/lease outcome corretti, frame originali e binding, trial evidence V2 con tail hash esterno, output dei verificatori Clock/owner/Paper, snapshot ai crash cut, host sampler, performance grezze, log della suite e matrice delle mutazioni. Ogni riga operativa deve legarsi a epoch/chain autoritativi; diagnostica resta non autoritativa e non può riempire record mancanti.

Verificare a ogni checkpoint la chain economica e la chain Clock; durante l'halt rifare il replay streaming completo; dopo clean verificare il seal in processo nuovo e la verifica offline indipendente D-LR-8 estesa al Clock. Alterare o rimuovere una certificazione deferred, un descriptor storico, una riga RENEWAL o il tail hash deve impedire la qualifica. V3 ordini non riparte al cambio epoch; il suo contatore incrementa per ciclo, non per barriera.

Rieseguire suite completa e gruppi pertinenti Clock, timed session, pending-cancel, G3, V4, integrità evidenza e lineage. Rieseguire le 28 traiettorie e 42 scenari legacy. Gli otto problemi OS storici si confrontano per test ID, tipo e causa con baseline sullo stesso runtime: stesso numero non basta. Skip nuovi e test non eseguiti devono essere motivati e non coprire un requisito obbligatorio.

Il report finale deve separare PASS / FAIL / NOT_RUN / EXPECTED_FAIL_STOP, distinguere risultati ereditati e nuovi, elencare ogni criterio fallito e spiegare la portata della qualifica. Nessuna equivalenza economica, idoneità live o immunità da power-loss deriva automaticamente dal rinnovo.

## 8. Verifiche effettivamente eseguite nella Fase A

- Audit statico dei sorgenti alla baseline esatta, lettura D1.4B-6, dipendenza Clock e riqualifica long-run; nessun prototipo produttivo.
- 33 test esistenti dei moduli `integration.integration_tests.test_causal_clock`, `test_clock_discipline`, `test_trial_timing`: **33 PASS**, 4,658 s, runtime dedicato Python 3.14.7 / SQLite 3.54.0, esecuzione offline. Comando: `python.exe -B -m unittest integration.integration_tests.test_causal_clock integration.integration_tests.test_clock_discipline integration.integration_tests.test_trial_timing`.
- Primo tentativo nel sandbox: 33 test, 2 errori di accesso alla directory temporanea. Secondo tentativo con temp nel workspace interrotto perché non completava. Ripetizione fuori dalle restrizioni del sandbox: tutti passati, senza modifiche ai test/sorgenti. I primi tentativi non sono regressioni attribuite al Clock né prove cancellate dal conteggio.
- La suite completa e **tutti** i test/campagne multi-epoch descritti sopra sono **NOT_RUN**: non esiste ancora l'implementazione. I risultati long-run/G3 dell'audit sono quelli archiviati della baseline.
- Verifica documentale: quattro soli file Markdown nuovi, nessun file tracciato modificato, 51 riferimenti sorgente con percorso e riga validi, SHA256 frozen E3B-4 confermato. `master`, HEAD originale e `origin/master` rimangono `0bf9ecd`; nel checkout originale rimangono le modifiche preesistenti dell'utente.

Conclusione di fase: **DESIGN_PENDING_APPROVAL**. Il gate obbligatorio è prima di qualsiasi modifica produttiva, non dopo una qualifica simulata.
