# Multi-Epoch Clock — Contract Change Proposal

Data: 2026-10-16. Baseline: `0bf9ecda1269c06230b00bbd25f74f9f3be05797`.
Stato: **PROPOSTA DA APPROVARE, NON IMPLEMENTATA E NON QUALIFICATA**.

La soluzione C dell'audit rinnova la qualifica exchange nella stessa sessione. Le parole DEVE, VIETATO e RIFIUTO descrivono il contratto futuro proposto, non comportamenti già presenti. I nomi/versioni nuovi sotto sono riservati da questa proposta e devono essere controllati contro eventuali sviluppi concorrenti prima di implementarli.

## D-MEC-1 — Due responsabilità, un solo owner

Il percorso legacy mantiene `ClockQualification`, `CycleClock`, `TimedProfile`, payload, default e formule attuali. Il nuovo percorso richiede dichiarazione esplicita `clock_contract = STARK_MULTI_EPOCH_CLOCK_V1`, un piano nuovo e supporto versionato in lettura/scrittura. Nessuna monkeypatch di TimedProfile, né `replace(profile, qualification=Q1)` sul percorso legacy.

Le firme pubbliche esistenti del closed loop e del feedback restano preservate. I loro controlli di tipo esatti continuano a rifiutare contesti estranei; l'owner opt-in usa un collegamento privato che ammette soltanto il nuovo tipo esatto e il binding alla sessione/contratto dichiarati. Vietato sostituire quei controlli con duck typing o callback di autorizzazione offerte dal chiamante.

Il nuovo contesto posseduto da FreshPaperSession contiene:

| Oggetto | Contenuto / durata |
|---|---|
| `SessionLocalClock` | Anchor originale A0, jitter, drift locale, horizon locale finito, identità della sessione e del dominio di osservazione. Immutabile per tutta la sessione. |
| `ExchangeEpoch` | Sample originale Qk, anchor di selezione originale, expiry finita, quantizzazione, skew, drift exchange, identità e binding della campagna. Immutabile dopo selezione. |
| `ClockAuthority` | Epoch attivo, root di catena, riferimento all'ultimo controllo, stato candidato bounded. Mutabile soltanto dal consumer seriale tramite barriera. |
| `EpochCycleContext` | Snapshot immutabile dell'epoch e del SessionLocalClock per D/route/feedback/completion di un ciclo. Nessun cambio durante la chiamata. |

La funzione locale resta esattamente:

```
local(o) = floor((A0.wall_ns + o.monotonic_before_ns - A0.monotonic_before_ns) / 1_000_000)
```

Per Q0 e assunzioni identiche coincide con la baseline. Q1 non cambia A0, guard.last_local_ms, updated_at, created_at, timestamp audit, tempi latch, finestre reject o deadline assoluta di apertura. La wall originale rimane visibile a Health. L'anchor proprio di Q1 rimane un'osservazione per selezione/continuità; non diventa l'anchor OMS.

Rinnovo locale e ripresa dopo reboot sono fuori perimetro. La disciplina locale mantiene controlli contro A0, osservazione adiacente e regimi bounded; non si resetta la memoria dei regimi a ogni epoch. Il piano fissa `max_session_duration`, `max_total_cycles` e `max_epochs`: Qn non li incrementa. L'identità di dominio monotonic identifica la raccolta originale per replay, ma non prova che un nuovo processo possa riusare quel dominio in esercizio.

## D-MEC-2 — Identità persistente e versioni indipendenti

Canonicalizzazione: JSON UTF-8 con chiavi ordinate, separatori compatti, nessun NaN/Infinity, interi espliciti (bool esclusi), stringhe numeriche secondo i codec nativi; domain separator diverso per descriptor, epoch, manifest e catena. Non usare repr, hash Python o tempi wall come identità.

Definizioni senza dipendenze circolari:

```
session_clock_root = H(domain_root, session_id, local_clock, clock_policy, descriptor_Q0)
epoch_id(k) = H(domain_epoch, session_id, session_clock_root, k,
                previous_epoch_id_or_null, descriptor_Qk)
chain(0) = H(domain_chain, session_clock_root, epoch_id(0))
chain(k+1) = H(domain_chain, chain(k), canonical_transition_payload)
```

Il descriptor include tutti i campi di ClockQualification (sample e anchor integrali, expiry e assunzioni), selezione deterministica, hash delle osservazioni della campagna e versione della procedura. La root non dipende dal fingerprint GENESIS; GENESIS include root/descriptor e il suo fingerprint li copre. Ogni transizione include il digest del GENESIS esterno verificato, senza inserirlo retroattivamente nel descriptor Q0. Session ID, lineage già verificata e root impediscono lo scambio di epoch fra sessioni; i digest non sono firme né sostituiscono la provenienza fidata del dominio persistente.

| Strato | Legacy conservato | Nuovo contratto proposto |
|---|---|---|
| Contenitore SQLite | user_version 1 / indicizzato 3 | user_version **4**, solo nuovo journal indicizzato, medesima DDL dell'indice. Nessuna migrazione in-place. Il dispatch ammette esplicitamente 3 e 4, senza ridefinire 3 come 4. |
| Schema envelope JournalRecord | 1 | Resta 1: stessi campi e canonicalizzazione. Il contenitore 4 obbliga il reader consapevole del contratto nuovo. |
| GENESIS payload | 1 | **2**, configuration con `clock_contract`, local_clock, clock_policy, Q0/root, checkpoint_version=4. Fingerprint nuovo, vecchio parser deve rifiutare. |
| START / FEEDBACK payload | 1 / 2 | **3 / 3**, stesso legame osservato più epoch ID, epoch sequence, clock-chain root e riferimenti di causalità. Vietato mischiare versioni in una sessione. |
| CHECKPOINT | Payload 4 / stato bounded V3 | Rimangono **4 / V3**: witness economico e retirement invariati; fingerprint e covered-prefix includono il nuovo contratto e tutti i record di controllo. |
| Transizione | Assente | `CLOCK_EPOCH_TRANSITION`, payload **1**, soltanto fra cicli. Non produce righe nell'indice degli ordini. |
| Trial evidence | `STARK_TRIAL_EVIDENCE_V1` | **`STARK_TRIAL_EVIDENCE_V2`**, header e righe epoch-aware. Diagnostica interna resta `STARK_EXECUTION_DIAGNOSTICS_V3`. |
| Clean halt / seal | Certificato 1–3 / seal V1 | Certificato **4**, seal **V2** con domain separator nuovo; include contesto Clock finale e riferimenti distinti a ultimo record e ultimo CP execution. |

Non è proposto un nuovo kind EPOCH nella tabella `journal_index`: il barrier record contiene sequence e ID, i riferimenti recuperano il record per sequence e ne verificano ID/digest/prefisso. Un cache limitato conserva i descriptor necessari. Se l'implementazione richiedesse un indice aggiuntivo, occorrerebbe aggiornare e riapprovare questa decisione prima del relativo cambio DDL.

## D-MEC-3 — Acquisizione preventiva e condizioni della barriera

Stati di controllo proposti: `ACTIVE_Qk`, `COLLECTING`, `CANDIDATE_READY`, `BARRIER_CHECK`, `COMMITTED_Qk+1`, `STOP`. Non sono nuovi stati OMS, Paper o Risk, né un secondo RecoveryCoordinator. Al massimo un candidato e una richiesta pubblica in volo; nessuna sostituzione opportunistica del candidato per scegliere un esito favorevole.

La campagna segue i principi D1.4B-6: warm-up, numero fisso 20–50 tentativi, originali validi/rifiutati, nessuna media RTT/2, selezione a punto comune e disaccordi terminali. L'HTTP è un task bounded che produce soltanto osservazioni; il consumer lo preleva fra cicli. Non attende l'intera campagna sospendendo l'ACTIVE. Snapshot→D→route→feedback→CP→completion resta sincrono, senza yield. Stop cancella e attende la richiesta; una risposta tardiva non può installare un epoch.

Per una barriera si richiede **tutto** quanto segue:

1. Sessione operativa, lease valido, almeno un ciclo completato e pubblicabile; nessun START/intent/feedback irrisolto. Ultimo CP e owner correnti verificati. Il precedente completion originale è conservato, entro deadline, e incluso nella prova della barriera.
2. Adapter settled (`outstanding is None`), nessun batch attualmente trasferito all'execution; pending e ingress ancora posseduti e bounded. Nessuna perdita/drop/riordino per svuotare una coda.
3. Qk ancora valida, disciplina locale integra, stream sano e Health corrente rifatta con osservazioni originali dopo la riconciliazione. Nessun bypass di provenienza, freschezza o wall-skew.
4. Valutazione Risk nativa pura al tempo della barriera: latch prima/dopo NORMAL, nessun timeout o età unavailable. Percorso ordinario: tutte le Health OK e action inferiore a VETO. Unica eccezione: tutte le precondizioni G3 esatte con reconciliation pending-CANCEL, Risk VETO e assenza di altri blocchi. La validazione positiva non modifica gli owner Risk; un HARD_STOP fallito conserva il latch/provenienza e termina secondo Recovery nativo.
5. Candidato di sessione/root/indice k+1 corretti, sample strettamente successivo al sample attivo, assunzioni uguali alla policy fingerprinted. Il suo intero dominio d'uso è disponibile; expiry non inventata e sufficiente per segmento più riserva di stop.
6. Intervalli Qk/Qk+1 sovrapposti alle osservazioni comuni originali di controllo; proiezioni locali candidate compatibili con il modello originale. Overlap è necessario e non basta da solo. Nessuna media, intersezione usata per riscrivere sample o ampliamento di soglie.
7. Osservazione server indipendente, non usata nella selezione, eseguita dopo l'ultimo ciclo Qk e prima della barriera: verifica contro entrambe le qualifiche con request/response originali. Timeout bounded entro lo slack fra cicli e le deadline pendenti. Se non riesce, nessuna installazione. Dopo questa osservazione non parte un altro ciclo Qk prima della barriera.
8. Forecast del prossimo segmento dalla **frontiera reale** e dagli effetti pending reali entro l'envelope preapprovato; primo target successore deve poter avanzare. Nessun salto della frontiera per compensare l'acquisizione. Lead e riserve includono CPU/I/O del manifest, COMMIT, controllo post-COMMIT e stop fallback.

Se una condizione strutturale, causale, di integrità, Health o Risk fallisce, quarantena e nessun retry operativo. Se non è ancora tempo di acquisire o manca slack prima di avviare la procedura, continuazione sotto Qk soltanto se tutti i controlli ordinari e la riserva di stop sono soddisfatti. Una volta avviata, campagna fallita, disaccordo o deadline mancata sono terminali; non si sceglie di ignorare il fallimento perché Qk ha ancora margine.

## D-MEC-4 — Un solo punto di linearizzazione

Il nuovo record contiene, con validazione esatta delle chiavi e dei tipi:

| Gruppo | Campi semantici obbligatori |
|---|---|
| Identità | version, session_id, genesis_digest, clock_root, transition_id, indice k+1, epoch precedente e successore con descriptor integrale, chain precedente |
| Prefisso | ultimo record/sequence/digest, covered_prefix_sha256, ultimo checkpoint execution e witness degli owner, ultimo completed cycle, previous completion originale |
| Confine | osservazioni reconciliation e barrier-ready originali, frontiera Paper immutata, local-clock ID, Health e validazione Risk con provenance, overlap e closure indipendente |
| Carry | manifest canonico completo bounded dei pending execution e public ingress/deferred, count e digest, riferimenti ai record emittenti e alle certificazioni originali |
| Envelope | policy fingerprint, forecast witness dalla frontiera reale, deadline del COMMIT e della procedura, riserva di stop e limiti di capacità |
| Campagna | record delle 20–50 osservazioni più warm-up, rifiuti, selezione e closure; hash e binding degli artefatti raw esterni quando presenti |

Per renderlo autosufficiente, il record include le osservazioni Clock piccole della campagna; il solo hash di un file non fsynced non autorizza Q1. I frame raw rimangono artefatti originali separati: mancanti o diversi rendono incompleta la qualificazione causale, senza backfill. La dimensione massima del record e del manifest è predefinita nel piano, verificata prima dell'append.

Sequenza obbligatoria:

1. A owner execution immobili si verificano prefisso e carry; si prepara il payload. Nessun I/O pubblico/yield da questo punto al completamento della barriera.
2. Si osserva `barrier_ready`, si rifanno i controlli sensibili al tempo e si fissa `commit_deadline` entro expiry di Qk, di Qk+1, prossimo slot ammissibile e deadline dei pending. Il bound non è un timestamp COMMIT osservato.
3. `DurableJournal.append` scrive **un** `CLOCK_EPOCH_TRANSITION`, con WAL/FULL su runtime qualificato e indice derivato nello stesso COMMIT. Il COMMIT è l'unico punto di linearizzazione dell'autorità persistente.
4. Solo al ritorno confermato si osserva `barrier_complete`, si verifica l'ordine e il rispetto della deadline, si installa Qk+1 nel contesto volatile e si pubblica il cambio. Si conserva la prova post-COMMIT; ogni eccezione termina e non esegue un ciclo Qk o Qk+1.
5. Il primo START Qk+1 include riferimento alla barriera e prova `barrier_complete`. START successivi includono l'epoch/chain attivi. Il primo ciclo rifà Health/Risk; il successo della barriera non ne anticipa l'autorizzazione.

`barrier_complete.after <= commit_deadline` è la prova conservativa che COMMIT è avvenuto in tempo. Non si pretende di osservarne l'istante esatto dentro SQLite. Se il COMMIT riesce ma il controllo finale fallisce, l'autorità persistita è Qk+1 e la sessione resta terminale/non qualificata; vietato cancellare il record o tornare a Qk per produrre un esito pulito.

L'append confermato aggiunge il record al prefisso verificato e al clock cursor, **non** al contatore dei cicli. CP successivo copre la barriera nella hash del prefisso. La nuova grammatica accetta una barriera completa in stato `BETWEEN_CYCLES`; ogni record di controllo intercalato a un ciclo, ripetuto, con genitore errato o k saltato è rifiutato. Il checkpoint execution precedente resta quello da cui confrontare gli owner; i soli record di controllo accettati dopo di esso devono essere verificati, contigui e privi di mutazioni economiche.

## D-MEC-5 — Carry degli ordini e degli eventi

### Ordini ed effetti Paper

Il manifest contiene per ogni effetto ancora residente o schedulato client ID, ID exchange se noto, PLACE/CANCEL origin cycle e relativo epoch, timestamp locale originale, tipo/stato, residuo economico, timestamp exchange schedulato e digest dell'evidenza nativa. Si include il digest del working set, non la storia di tutti gli ordini. Origini di ordini ritirati sono recuperate dall'indice journal con il binding al ciclo emittente; nessun dizionario di tutti gli epoch per ogni ordine storico.

Un PLACE pendente può attraversare soltanto se supera il gate di riconciliazione ordinario: nessuna nuova eccezione UNAVAILABLE per pending-NEW. Un CANCEL verificato può attraversare sotto G3; il primo ciclo successore resta CANCEL-only finché il suo gate lo richiede. ACK, fill e cancel sono attribuiti all'epoch **emittente** come causa e all'epoch del ciclo **osservante** come disponibilità del feedback. Non si cambia il loro timestamp economico, la priorità di coda, la latenza, il fill ID o l'ordine di applicazione.

Per ciascun pending si ricalcola al confine l'età sul tempo locale A0 e si verifica l'evidenza nativa. Il valore non deve diminuire; a parità di osservazione coincide esattamente con il percorso Q0. Timeout, uguaglianza al limite e reason code mantengono le regole Risk attuali (nessun confronto nuovo `>=` al posto di `>`). Il tempo speso nella campagna e nel COMMIT conta nell'età. Cambiare epoch non è un nuovo COMMAND_PREPARED.

### Ricevute, availability e deferred

Il nuovo percorso associa un `ObservationBinding` separato a ricevuta e availability senza cambiare gli originali. Include session/root, epoch e riferimento del record che lo ha installato, sequenza sorgente/generazione e hash dell'osservazione. Il binding si forma quando l'osservazione è pubblicata nel percorso seriale del feed, usando l'autorità allora installata; non quando un evento viene infine consumato. Non è un'autorità concessa al producer: il consumer verifica identità, dominio e prefisso. Bootstrap Q0 lega esplicitamente il prefisso pre-sessione ancora dentro la sua validità; altre osservazioni precedenti non diventano qualificate per inferenza.

Il codice di cattura deve dimostrare che non pubblica osservazioni durante la sezione senza yield della barriera. Se una callback esterna può produrre bracket a cavallo del passaggio, il protocollo non sceglie un epoch per convenienza: richiede una prova univoca di ordinamento, altrimenti rifiuta. Receipt precedente e availability successiva al confine sono ammesse con **due** binding diversi, se entrambi validi. Una nuova osservazione oltre expiry di Qk non può essere etichettata Qk.

Una certificazione dell'evento contiene provenance originale, receipt/availability integrali, due binding, `exchange_timestamp <= upper_Qreceipt(receipt.after)` ricalcolato e hash delle assunzioni. Il manifest conserva certificazioni di eventi deferred e riferimenti bounded a frame già ricevuti ma non convertiti. Una conversione tardiva usa i binding originali; non assegna l'epoch corrente a una ricevuta storica. I descriptor originari vengono verificati al timestamp storico anche dopo expiry: non si estende la loro autorità futura.

Al consumo sotto Qj si verificano ancora:

```
F_previous < t <= F_target
available.after <= D.before
F_target <= lower_Qj(D.before) - P
F_target <= F_previous + max_step
```

Il bound della ricevuta usa Qreceipt; la completezza al nuovo cutoff usa Qj. Vietato ricalcolare il primo con Qj, anche se darebbe un upper più favorevole. Nuovi eventi dentro una frontiera già chiusa restano LATE; un evento non disponibile dentro la frontiera da chiudere resta terminale. DEFER conserva identità, ordine e proprietà dell'adapter. Nessun replay del batch fallito, nessun reset di deduplica a ogni epoch.

Health stream/clock e venue si rifanno al D nuovo. Un top o last trade proveniente da Qk mantiene il proprio tempo ricevuto locale A0 e la propria availability originale; la sua età aumenta normalmente. La qualifica exchange corrente serve per il confronto corrente, non per ringiovanire lo snapshot.

## D-MEC-6 — Lead, riserve e limiti finiti

Il vecchio `TrialTiming.required_q0_ms` e FWD_L_TIMING_V1 restano invariati. Il piano nuovo dichiara un envelope a segmenti. Non elimina semplicemente il controllo Q0: sostituisce l'orizzonte unico soltanto nel percorso nuovo con obblighi misurabili a ogni segmento.

Siano `Hk` il minimo fra residuo expiry, width/skew horizon e margine locale coerente; `C` acquisizione bounded, `V` verifica/manifest/forecast, `B` barriera+COMMIT+controllo, `R` polling/reaction e jitter. La riserva di stop è:

```
S(total_limit) = drain_bound + halt_replay_bound(total_limit, byte_limit)
                 + shutdown_bound + independent_final_closure_bound + safety_margin
lead >= C + V + B + R + S(total_limit)
```

Le unità si convertono outward in ns; nessuna sottrazione tronca un margine positivo verso l'alto. Ogni ciclo e procedura deve lasciare `S` sotto l'epoch attivo; non fa affidamento su un rinnovo futuro riuscito. La quantità di aperture consentite è inoltre vincolata alla visibilità di ACK/cancel nel forecast di stop fallback. Se non c'è più slack prima di avviare una campagna, la finestra si chiude in modo sticky e parte il drain sotto Qk. Una procedura già fallita resta terminale.

Il forecast candidato parte da F reale e simula segmento, confine, effetti già schedulati e drain/stop; il suo errore non si sana alzando pending timeout. I limiti Risk vengono scelti una volta prima di GENESIS da un envelope preapprovato che limita RTT/ampiezza, deriva, frontier lag e massimo costo di transizione. Ogni candidato e stato reale devono rientrare in quell'envelope; nessun cambiamento Risk/config fingerprint durante il run. Le assunzioni per quel nuovo piano richiedono qualifica propria, non ereditano l'etichetta FWD_L_SAFETY_V1.

L'halt resta O(storia): 311,7 s a 100000 cicli è una misura storica, non un limite universale. Il bound deve essere fissato prima delle prove, verificato sul volume/runtime/carico dichiarati e sorvegliato; un superamento rende la chiusura non qualificata. Se la riserva non entra nella vita utile del segmento, si riduce l'orizzonte totale o si mantiene BLOCKED. Ottimizzare/rimuovere il replay di halt o le verifiche dei predecessori è una decisione diversa, non inclusa.

Limiti persistiti: numero epoch/cicli, durata totale, dimensione campagna/manifest/record/evidenza/journal, ingress/deferred, cache descriptor, richieste e slot del segmento forecast. RAM aggiuntiva target O(pending bounded + working set + campagna + slot del segmento), non O(epoch storici); le righe sintetiche del forecast sono transitorie e non si accumulano. Il costo di forecast/ordinamento del manifest fa parte di V, anche se antecedente alla sezione COMMIT. Descriptor non più referenziati si lasciano nel journal; cache limitata con lookup verificato. Superamento di capacità: stop, mai eliminazione di evidenze per proseguire.

## D-MEC-7 — Crash, replay, halt e compatibilità

| Taglio / guasto | Stato ricostruibile | Azione operativa |
|---|---|---|
| Prima di barriera, candidato solo in RAM/log | Qk, nessun successore installato | Dopo crash, sessione non clean: nessun resume/successore. |
| Durante INSERT/COMMIT | Record assente oppure intero; mai mezzo descriptor/indice | Reopen read-only e ispezione; nessun retry dello stesso passaggio. |
| COMMIT riuscito ma risposta persa / errore aggiornando il prefisso | Qk+1 se record intero verificato; outcome API ambiguo | Quarantena; nessuna scelta di Qk in base all'errore Python. |
| Dopo COMMIT prima di barrier_complete | Qk+1 persistente, prova di completamento non osservata | Catena identificabile; validità temporale della barriera incompleta; nessuna execution. |
| Dopo barrier_complete prima di primo START | Qk+1; journal ha control tail completo | Ispezione distingue control tail da ciclo incompleto. Senza certificato clean nessun nuovo avvio. |
| Primo START Qk+1 / PREPARED / FEEDBACK senza CP | Qk+1, tail execution incompleto | Regole Recovery native, nessuna risomministrazione PLACE/CANCEL o feed. |
| CP riuscito, completion fallita | Qk+1 e CP presente; run non pubblicabile | Quarantena, evidenza temporale incompleta, successore rifiutato. |
| Halt pulito completo e closure coerente | Ultimo contesto Clock e owner verificati | Solo una nuova sessione con Q0 nuova e lineage verificata; non resume del journal. |

Il replay nuovo conserva un clock cursor bounded separato dagli owner: local root, epoch/chain attivi, ultimo record di controllo e prova di completamento quando disponibile. Verifica ogni transizione, START/FEEDBACK e prefisso; i record di controllo non generano delte OMS/Accounting, retirement o un incremento della chain diagnostica V3. Conta epoch e cicli separatamente. Non si inferisce l'epoch dal timestamp wall o dalla qualifica più recente trovata in un file.

Una barriera finale non impone un ciclo fittizio per poter fare halt. Il certificato clean 4 copre seal V2 di **tutti** i record/righe d'indice, ultimo record, ultimo CP execution, clock context/chain finali e `barrier_complete` se il journal termina sulla barriera. Le condizioni flat/NORMAL, coda Paper vuota, owner=replay e MATCH restano obbligatorie. Mancanza della prova post-COMMIT impedisce clean. Un control tail verificabile non rende clean una sessione crashata.

Il verificatore offline ricostruisce anche l'intera catena Clock oltre alle transizioni economiche; il seal del successore verifica byte e witness come D-LR-8, con separazione di versione e schema. Nessun certificato vecchio viene elevato a quello nuovo aggiungendo campi. Il failure della closure finale non falsifica i record economici già osservati, ma impedisce la qualifica della sessione temporale; non si produce una dichiarazione di successo completa basandosi solo sul clean halt logico.

Compatibilità proposta:

| Reader / archivio | Risultato richiesto |
|---|---|
| Reader nuovo, sessione legacy | Esito nativo identico, medesimo dispatch e byte immutati; nessun epoch inventato. |
| Reader legacy, sessione multi-epoch | Rifiuto esplicito per schema/versione; mai replay parziale apparentemente valido. |
| Sessione nuova dopo predecessore legacy clean | Stesse verifiche attuali RiskConfig, fee, Accounting, lineage; Q0 nuova. Se configurazioni incompatibili, rifiuto attuale conservato. |
| Sessione legacy dopo predecessore multi-epoch | Solo reader nuovo capace di verificare il certificato 4; successore usa il proprio contratto. Reader vecchio rifiuta l'intero dominio. |
| Sessione storica quarantinata o crashata | Rimane rifiutata; epoch non cura il predecessore. |

Diagnostica V3 mantiene lo stesso domain separator, indice di delta per **ciclo**, hash esatto dei delta e semantica opportunità/fill. L'envelope trial V2 lega epoch/transition alle righe CYCLE, SKIP, FAILED, RENEWAL e END e ai record autoritativi; non riparte la chain ordini a Q1. Eventi raw e certificazioni epoch permettono al replay Paper di ricostruire gli stessi input ammessi. Le differenze di metadata/prefissi dovute alle versioni nuove sono esplicite; non si pretende byte-equivalenza di journal diversi.

## Decisione richiesta al gate

Approvare o rivedere **D-MEC-1…7 come insieme**, con implementazione successiva per milestone e un piano nuovo separato dai profili congelati. La milestone senza pending non è da sola la consegna completa. Non sono incluse modifiche a E3B-4/FWD_L_SAFETY_V1/FWD_L_TIMING_V1, al Risk Engine, al modello Paper, alla strategia, né autorizzazioni live, merge o ripresa operativa dopo crash.
