# Recovery v1 — R1-C.1 e R1-D

Data: **8 ottobre 2026**. Repository `RFlow02/trading_bot`, branch `master`.
Baseline: **`bf0230aa2b71ef9ffb14af3ab3f133fa8188c7f9`**.
Perimetro: **Paper offline, seriale, single-writer**.

La richiesta allegata è l'istruzione corrente; [AGENTS.md](../AGENTS.md), [acceptance OMS/Paper](OMS_PAPER_V1_ACCEPTANCE.md), [acceptance Risk](RISK_V1_ACCEPTANCE.md), [R0-B](RECOVERY_V1_R0_B_CONTRACT_AUDIT.md), [R1-A](RECOVERY_V1_R1_A_IMPLEMENTATION.md), [R1-A.1/R1-B](RECOVERY_V1_R1_A1_R1_B_IMPLEMENTATION.md) e [R1-C](RECOVERY_V1_R1_C_IMPLEMENTATION.md) sono riferimenti tecnici/storici. L'utente ha autorizzato due commit separati, uno dopo i test pertinenti di ciascuna fase, mantenendo l'hook di pubblicazione attivo.

## Checkpoint fase 1: R1-C.1

**Append non esegue più scansioni dei record. Schema, durabilità, identità e transazioni restano quelli R1-C.** Il checkpoint è stato completato e pubblicato come **`3b78b261df3e47ae3e3c86f57f22df1c503a8381`** prima dell'inizio di R1-D. Nessun boundary frozen era modificato nel primo commit.

File modificati: [durable_journal.py](../recovery/recovery_files/durable_journal.py), [test_durable_journal.py](../recovery/recovery_tests/test_durable_journal.py). File aggiunto: questo report.

### Granularità dei controlli

- Apertura e `read_records()` conservano [validazione completa:161](../recovery/recovery_files/durable_journal.py#L161): schema esatto, versione, integrity_check SQLite, sequenza e canonizzazione di ogni payload.
- [append():190](../recovery/recovery_files/durable_journal.py#L190) valida il nuovo input, acquisisce `BEGIN IMMEDIATE`, controlla soltanto [versione e schema applicativo:150](../recovery/recovery_files/durable_journal.py#L150), esegue INSERT e COMMIT. Non chiama `_read_checked()`, non legge i payload preesistenti e non ricerca duplicati in Python.
- SQLite `UNIQUE(record_id)` rifiuta duplicati identici o incompatibili. Solo `SQLITE_CONSTRAINT_UNIQUE` accompagnato dalla presenza dell'ID, verificata con lookup indicizzato, diventa `JournalConflictError`. CHECK/NOT NULL e altre violazioni rimangono `JournalIntegrityError`, con rollback e chiusura.
- Schema modificato dopo l'apertura è ancora rifiutato prima dell'INSERT. Una modifica esterna a un vecchio payload, mantenendo lo schema, viene rilevata in lettura o riapertura: append non certifica di nuovo tutti i record precedenti. Il test preesistente di corruzione durante l'istanza è aggiornato esplicitamente a questa granularità, conservando la prova di rifiuto su read/reopen.
- Rollback, successo soltanto dopo COMMIT, `DELETE`/`EXTRA`, assenza di retry e ambiguità di un errore COMMIT restano invariati. Nessuna modifica dello schema, delle API pubbliche o del Gate.

Il costo dell'append include serializzazione del nuovo payload, metadata dello schema, indice SQLite e I/O durevole; non si dichiara tempo totale O(1). È eliminato il lavoro O(n) sui record preesistenti. Il lookup di conflitto viene eseguito soltanto dopo una vera violazione UNIQUE.

### Benchmark informativo

Python **3.14.7**, SQLite **3.50.4**, stesso host e impostazioni DELETE/EXTRA. Database temporanei separati: 30 append per campione, tre campioni per dimensione; tabella con mediana dei millisecondi per append. Seed SQL valido in una transazione separata, apertura/validazione iniziale e seed esclusi dal tempo misurato. Benchmark prima della modifica e dopo, senza suite concorrenti; script e database non fanno parte del repository.

| Record iniziali | R1-C prima, ms | R1-C.1 dopo, ms |
| --- | --- | --- |
| 0 | 6.373 | 5.929 |
| 100 | 6.808 | 6.010 |
| 1000 | 11.689 | 6.234 |
| 5000 | 33.306 | 6.179 |

Questi tempi descrivono la misura locale, non soglie di acceptance. Il test di scaling usa journal reali di 0/10/100/1000 record, verifica cinque statement per append, nessuna lettura della tabella dei record o integrity_check durante l'append, e sequenza/contenuto corretti in lettura. Le strutture interne B-tree e il costo di sincronizzazione non vengono stimati con una soglia temporale.

### Test fase 1

| Validazione | Esito reale |
| --- | --- |
| `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | **42 metodi, OK**, 9.331 s; 24 journal e 18 Gate/Coordinator/autorizzazione. |
| `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests integration/integration_tests risk/risk_tests -q` | **1139 passed, 624 subtests passed**, 1.80 s. |
| `python -B run_tests.py` | **2778 test**, 151.730 s; **42 Recovery OK, eseguiti una volta**. Soltanto **2 failure + 6 error Research già noti**, stessi otto ID della baseline R1-C. |

I nuovi [test dei constraint:282](../recovery/recovery_tests/test_durable_journal.py#L282) verificano CHECK e NOT NULL SQLite reali, incluso NOT NULL con ID già esistente: non vengono classificati come duplicati; rollback conserva il record confermato e la sequenza alla riapertura. L'iniezione limitata avviene nel valore passato all'INSERT dopo validazione, senza sostituire connessione o transazione. [Scaling:317](../recovery/recovery_tests/test_durable_journal.py#L317) e [granularità read/append:263](../recovery/recovery_tests/test_durable_journal.py#L263) verificano il nuovo costo e il confine di validazione. Restano eseguiti i test reali di morte del processo prima COMMIT e uscita immediata dopo COMMIT.

Diff Git del checkpoint: **3 file**, **142 righe aggiunte / 10 rimosse**. Produzione: **+19 / −7**, modulo di 271 righe; test: **+65 / −3**; report: 58 righe. Questi conteggi Git correggono i conteggi difflib riportati nella prima versione del documento. Schema SQL identico alla baseline. Verifica della copia testata: tutti i 384 tracked fuori dai due file Recovery modificati invariati. Nessuna modifica frozen al checkpoint.

## Fase 2: R1-D — write-ahead del batch preparato

**Con `make_journal_before_route` installato, l'intero batch preparato e la decisione Risk vengono confermati in un unico record SQLite prima del primo routing Paper.** Non viene introdotta alcuna autorizzazione RUNNING. Le prove positive usano Integration direttamente, con OMS/Risk/Paper reali; il Coordinator resta chiuso.

### File e contratto del hook

| File | Modifica |
| --- | --- |
| [paper_decision_cycle.py](../integration/integration_files/paper_decision_cycle.py#L50) | Un parametro finale `before_route=None`; [invocazione singola:180](../integration/integration_files/paper_decision_cycle.py#L180) prima del [loop di routing:182](../integration/integration_files/paper_decision_cycle.py#L182), nel try fail-stop già esistente. **+5 righe, 0 rimosse**. |
| [paper_closed_loop.py](../integration/integration_files/paper_closed_loop.py#L40) | Stesso parametro; forwarding solo se diverso da None. **+5 righe, 0 rimosse**. |
| [recovery_coordinator.py](../recovery/recovery_files/recovery_coordinator.py#L50) | Parametro opzionale e forwarding al medesimo loop, **+2 righe**. Il [controllo Gate:82](../recovery/recovery_files/recovery_coordinator.py#L82) resta la prima istruzione e precede qualunque uso del hook. |
| [prepared_batch_journal.py](../recovery/recovery_files/prepared_batch_journal.py) | Nuovo modulo di **109 righe**: tre serializer espliciti e una factory di callback, nessuna classe nuova. |
| [test_prepared_batch_journal.py](../recovery/recovery_tests/test_prepared_batch_journal.py) | Nuovo modulo di **507 righe**, 16 metodi unittest/subTest e osservazione di Paper reale. |
| [test_risk_session_state.py:74](../integration/integration_tests/test_risk_session_state.py#L74) | Il test di firma mantiene i default Risk e verifica i tre parametri finali `risk_session`, `risk_control`, `before_route`, incluso il nuovo default None. **+2 / −1**; nessun test rimosso o escluso. |
| Questo report | Esiti delle due fasi e limiti. |

Solo i **due sorgenti frozen di produzione autorizzati** cambiano. Il test di firma del medesimo boundary è adeguato al parametro aggiuntivo richiesto: la precedente aspettativa di Risk come ultimi due parametri era incompatibile con qualunque aggiunta finale. Posizione, tipo e default di tutti i parametri preesistenti rimangono invariati. Nessuna modifica a simulation, RiskGate, altri sorgenti Integration, OMS, Paper, Accounting, Risk, QuoteEngine, Discovery Gate o contratti di strategia/formule.

Il contratto è un callback **sincrono** `before_route(prepared_commands, risk_result)`, dove il primo argomento è l'esatta tuple completa di `PreparedCommand` restituita da OMS e il secondo è `RiskOmsCycleResult | None`. Il risultato Risk contiene la `RiskDecision`, incluso `next_latch`, e l'eventuale diagnostica `risk_error`. Il callback viene invocato una sola volta anche se la tuple è vuota. Il suo valore di ritorno è ignorato; un normale ritorno del callback journal avviene soltanto dopo append/COMMIT riuscito. Callback asincroni non appartengono a questo contratto.

Con None il decision cycle esegue il percorso precedente e il closed loop non aggiunge il nuovo keyword alla chiamata downstream. Non cambiano quote, planning, budget, lifecycle, RiskDecision, feedback o carry della sessione. Una callback arbitraria ha l'obbligo contrattuale di confermare il batch: Integration non attesta il contenuto di codice arbitrario. La garanzia di COMMIT documentata qui riguarda la callback journal reale fornita da R1-D.

### API Recovery e identità

[make_journal_before_route:51](../recovery/recovery_files/prepared_batch_journal.py#L51) richiede un `DurableJournal` reale e keyword esplicite `session_id`, `batch_id`, `decision_id`, `decision_processed_at_ms`. Non genera ID, sessioni o tempi. La factory valida i metadati e restituisce la callback; la callback registra `OMS_PREPARED_BATCH` mediante un solo append e restituisce il `JournalRecord` confermato.

Quando Risk è presente, ID/tempo devono coincidere con il ciclo Risk e il batch deve essere l'esatta tuple `risk_result.oms_result.prepared_commands`, impedendo di registrarne soltanto un sottoinsieme. Il timestamp locale dello snapshot preparato deve coincidere con la decisione. Questo controllo non prova ownership o provenienza al riavvio: gli identificativi della sessione e del batch restano responsabilità del caller. Un duplicato, incluso identico, produce `JournalConflictError`; nessuna identità sostitutiva, retry o nuovo PLACE viene generato dalla callback.

### Schema di OMS_PREPARED_BATCH

La tabella e `PRAGMA user_version=1` restano immutati. Colonne del record: `session_id` dichiarato, `record_id=batch_id`, `event_type=OMS_PREPARED_BATCH`, `correlation_id=decision_id`, sequenza SQLite e schema_version 1.

| Payload JSON v1 | Contenuto |
| --- | --- |
| `payload_version`, `session_id`, `batch_id`, `decision_id`, `decision_processed_at_ms` | Versione applicativa del payload, identità stabili e tempo locale OMS/Risk della decisione. |
| `commands` | Lista ordinata come OMS; ogni elemento contiene `command_type`, `desired_order`, `actual_order` e lo snapshot preparato `order`. |
| `desired_order` | Null per CANCEL; per PLACE conserva symbol, side, price, quantity originali. |
| `actual_order` | Null per PLACE; per CANCEL conserva lo snapshot originale, che può precedere quello preparato. |
| `order` e `actual_order` | Tutti i campi reali OrderState: client/exchange ID, symbol/side, price, original/filled quantity, status, cancel_pending, created/updated_at_ms, last_exchange_event_ms. Nessun acknowledgment aggiunto. |
| `risk` | Null in modalità legacy; altrimenti `decision` completa e diagnostica `error` (None o risk_error). |
| `risk.decision` | Tutti i campi RiskDecision: spec_version, symbol, evaluated_at_ms, action, blocked_sides, cancel_resting/all, reason_codes, primary_reason, unavailable_signals, evaluation e next_latch. |
| `evaluation` | Tutti gli otto campi di ogni RuleResult, ordine originale conservato. |
| `next_latch` | phase, triggered_at_ms, trigger_codes, last_evaluated_at_ms esatti. |

[Numeri:12](../recovery/recovery_files/prepared_batch_journal.py#L12): i termini OMS ammettono int/float built-in nel contratto frozen. Si codificano come `{"type":"int","value":"9007199254740993"}` oppure `{"type":"float","value":"0x1.999999999999ap-4"}` per 0.1. Nessuna conversione int→float, arrotondamento Decimal o calcolo economico. `float.hex()` conserva la rappresentazione binaria, compreso lo zero con segno; int resta una stringa decimale esatta. La decodifica dimostrativa è esclusivamente nei test, con `int`/`float.fromhex`, senza restore operativo.

Enum espliciti, sequenze mantenute come liste, insiemi blocked_sides ordinati, JSON canonico del journal. Nessun repr di DTO o serializer riflessivo. La decisione e il latch possono essere ricostruiti come DTO nei test; RiskConfig, baseline, RiskInputs completi, Accounting, audit/store globali, generator/clock e stato Paper/EventQueue non fanno parte di questo record.

### Evidenza di COMMIT → ROUTING e failure semantics

| Stato osservabile | Garanzia e limite |
| --- | --- |
| Preparazione OMS prima del commit | ID, OrderStore/AuditTrail e, nel closed loop, clock locale possono già essere mutati. Un crash in questo intervallo non è risolto; nessun rollback coordinato o restore. |
| Intento non confermato con rollback verificato | Errori di validazione/storage prima del commit: zero routing. Nei test query_only il DB riaperto è vuoto, ma OMS è preparato e Paper invalidato. |
| Errore COMMIT senza risultato positivo | Non autorizza routing. L'esito durevole può essere ambiguo: occorre ispezionare il journal; non si presume automaticamente assenza dell'intento. |
| Intento confermato, routing non iniziato | Record completo durevole. Eccezione dopo commit o morte reale del processo dentro il hook: nessun comando del batch instradato. Nessun retry automatico. |
| Routing iniziato, anche parzialmente | Record resta completo e immutato; Paper può aver ricevuto soltanto parte del batch. Nessun esito sent/acked, exactly-once o accettazione Paper dedotto dal commit. |

Il callback è dentro il catch `BaseException` post-preparazione già presente nel decision cycle. Errore originale, KeyboardInterrupt e SystemExit propagano senza wrapper, Paper viene invalidato e il loop non raggiunge routing o feedback. Il runtime deve essere scartato secondo il contratto Integration; Gate e latch non vengono silenziosamente resettati o sostituiti. Il closed loop conserva RiskSession soltanto quando restituisce il proprio risultato: persistere next_latch nel batch non introduce una restoration della sessione.

| Test R1-D | Evidenza |
| --- | --- |
| [Complete batch:137](../recovery/recovery_tests/test_prepared_batch_journal.py#L137) | Decision cycle e closed loop reali con due PLACE: callback singola, sequenza osservata **COMMIT, ROUTE, ROUTE**. Connessione SQLite indipendente read-only vede tutti e due i comandi prima del primo submit_place reale. |
| [CANCEL:182](../recovery/recovery_tests/test_prepared_batch_journal.py#L182) | Due CANCEL reali dopo ACK, snapshot actual/prepared distinti conservati, Risk HARD_STOP e next_latch esatti. |
| [Empty Risk:212](../recovery/recovery_tests/test_prepared_batch_journal.py#L212) | Batch vuoto registrato una volta con decisione Risk reale e nessun submit. |
| [Storage failure:231](../recovery/recovery_tests/test_prepared_batch_journal.py#L231), [interrupts:263](../recovery/recovery_tests/test_prepared_batch_journal.py#L263), [duplicates:282](../recovery/recovery_tests/test_prepared_batch_journal.py#L282) | Zero routing, errore esplicito/originale, fail-stop e nessun retry o consumo di ID aggiuntivo dopo il fallimento. Il consumo iniziale della preparazione OMS è preservato, non annullato. |
| [Partial route:296](../recovery/recovery_tests/test_prepared_batch_journal.py#L296), [confirmed/unrouted:318](../recovery/recovery_tests/test_prepared_batch_journal.py#L318) | Primo submit reale e secondo fallito, record intero immutato; separatamente commit seguito da errore prima del primo submit. |
| [None compatibility:334](../recovery/recovery_tests/test_prepared_batch_journal.py#L334), [legacy exceptions:349](../recovery/recovery_tests/test_prepared_batch_journal.py#L349) | Omitted vs None, Risk-enabled e legacy: risultati e snapshot di tutti gli owner uguali. Errori quote/post-OMS, interrupt ed exit conservano identità e confini fail-stop. |
| [Exact numbers:380](../recovery/recovery_tests/test_prepared_batch_journal.py#L380), [synthetic Risk:397](../recovery/recovery_tests/test_prepared_batch_journal.py#L397), [binding:406](../recovery/recovery_tests/test_prepared_batch_journal.py#L406) | Grandi interi, float e zero con segno esatti; tutti i campi Risk/RuleResult/latch ricostruiti, diagnostica sintetica conservata, batch troncato/metadati incoerenti rifiutati. |
| [Gate:433](../recovery/recovery_tests/test_prepared_batch_journal.py#L433) | Tutte le fasi chiuse, inclusa HALTED, rifiutano con hook journal reale senza mutare owner o journal. RUNNING resta indisponibile. |
| [Process death:449](../recovery/recovery_tests/test_prepared_batch_journal.py#L449) | Figlio con ciclo reale conferma due comandi, verifica Paper/queue ancora vuoti e segnala `COMMITTED_UNROUTED`, poi attende su stdin. Il padre vede il record da SQLite indipendente, esegue kill reale e attende. Reopen conserva l'intento; nessuna esecuzione di routing completata. |

Le osservazioni di routing usano una sottoclasse di test di PaperExchange che chiama il vero submit e aggiunge soltanto osservazione/fault injection. Connessione e transazioni journal rimangono reali; i test non dipendono esclusivamente da mock permissivi. Nessun test apre RUNNING per verificare il ramo positivo.

### Validation finale R1-D

| Validazione | Esito reale |
| --- | --- |
| Recovery dedicata | **58 metodi, OK**, 9.894 s: 42 del checkpoint + 16 R1-D. |
| Frozen pertinenti | **1139 passed, 624 subtests passed**, 1.85 s. Il test di firma verifica l'aggiunta richiesta, senza eliminare le garanzie Risk. |
| `python -B run_tests.py` | **2794 test**, 152.615 s; **58 Recovery OK, eseguiti una volta**. Solo **2 failure + 6 error Research**, stessi otto ID delle baseline R1-C e C.1; nessuna nuova regressione. |

Comandi dedicati identici alla fase 1, stessa copia isolata, bytecode e cache pytest disattivati. Il confronto Counter preesistente impone raccolta Recovery esattamente una volta; il log completo viene confrontato con tutti i 58 ID e con gli otto failure/error ID Research noti. Nessun test Research/pin, runner o esclusione live cambiato.

Diff produzione R1-D: **+121 / −0 righe** (109 modulo Recovery, 10 boundary frozen autorizzati, 2 Coordinator). Totale produzione nei due incrementi: **+140 / −7**. Nessuna classe o tabella nuova; nessun framework o dipendenza. Verifica AST dei due boundary: rimossi soltanto il nuovo parametro/forwarding/invocazione e le righe documentali del hook, tutto l'AST restante coincide con la baseline C.1. Verifica hash: i **382 tracked** del checkpoint fuori dai cinque file esistenti modificati in R1-D, incluso il journal C.1, restano identici. Diff Git R1-D: **7 file, 723 righe aggiunte / 8 rimosse**, di cui **+121 / −0 produzione**, **+509 / −1 test**, **+93 / −7 report**.

## Protezione e limiti finali

Baseline iniziale: **386 tracked**, **135 runtime**, **490 percorsi distinti** protetti mediante hash. Checkpoint post-C.1: **387 tracked**, **491 percorsi distinti**. Codice e test eseguiti nella copia isolata dei tracked correnti, incluse le modifiche utente. Database dei nuovi test e del benchmark esclusivamente temporanei. Runner, pin/test Research, modifica selector, frozen fuori dai due boundary di produzione autorizzati e dal loro singolo test di firma, output/runtime, configurazioni e hook rimangono invariati. I file trasferiti sono identici alla versione verificata; ciascun commit esclude le due modifiche utente originali.

Gli otto problemi Research noti riguardano il pin OS `Windows-11-10.0.26200-SP0` rispetto all'host `Windows-11-10.0.26300-SP0`; non vengono occultati e la suite globale non è dichiarata verde. Non vengono eseguiti test di power loss o guasto hardware.

L'uso del callback in Integration non impone esecuzione esclusivamente supervisionata. None, callback arbitrari e entry point diretti legacy/Paper restano responsabilità del caller; una stringa session_id non prova ownership. Non esistono attestation, lock fra processi, retry operativo, routing exactly-once, procedure CANCEL sicure, restore o reconciliation. Il gate chiuso del Coordinator continua a impedire nuove operazioni supervisionate, ma non tutte le chiamate dirette nel repository.

Rimangono irrisolti crash prima del commit dopo mutazioni OMS, esiti COMMIT/routing ambigui, atomicità fra journal e owner in memoria, stato Accounting/dedup/Paper/EventQueue/clock, RiskConfig/baseline e fonti autorevoli per restore/reconciliation/ownership. Il record next_latch è un fatto durevole della decisione, non una certificazione di safe restart. R1-C.1 e R1-D si fermano a ottimizzazione e write-ahead del batch; **Recovery completo, safe restart e production readiness non sono dichiarati**.
