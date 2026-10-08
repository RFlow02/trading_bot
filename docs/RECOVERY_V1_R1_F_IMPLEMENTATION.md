# Recovery v1 — R1-F: State Bridge & Coherent Restoration

Baseline: ce29382caf5a7798f74833bc5be82a8910700237; Paper offline, seriale,
single-writer. La specifica R1-F e l'integrazione sui tre gap R1-E sono le
istruzioni correnti. I report e acceptance storici sono riferimenti, non
autorizzazioni a cambiare frozen. Unico incremento, RUNNING indisponibile.

## Architecture preflight, prima delle modifiche di codice

| Criterio | A: replay solo R1-D/R1-E + genesis | B: bridge + journal |
| --- | --- | --- |
| Completezza | Preparati/risposte permettono una proiezione OMS/Accounting con primitive frozen; mancano genesis, Action/Plan NOOP/WAIT e attestazione del completamento del ciclo. I timestamp dei batch esistono, ma non sostituiscono lo stato iniziale del guard. Audit completo non ricostruibile da quei due record. | Stato di tutti gli owner richiesti leggibile pubblicamente; audit completo acquisito, indici verificati, DTO ricreati con API esistenti. Paper escluso. |
| Frozen | Il replay locale non richiede modifiche frozen, ma servirebbero ulteriori evidenze Recovery per l'audit completo. Il solo journal R1-D/E è insufficiente; la scelta non presuppone un'autorizzazione a modificarlo. | Nessuna modifica frozen o R1-E necessaria: dizionari pubblici OrderStore, AuditTrail.entries/append, costruttori ID/DTO e LocalTimeGuard.accept. |
| Codice e duplicazione | Un replay completo richiederebbe ampliare la storia registrata o duplicare planning/quoting. | Serializer espliciti e bridge; verifica di coerenza riusa prepare/apply OMS e Accounting, senza seconda state machine o copia mutable durante esecuzione. |
| Crash window | Non risolve F02; COMMIT intent/feedback non prova ciclo completato. | Marcatore prima del ciclo e checkpoint dopo carry completo; ogni tail viene rifiutata. Non risolve F02 né verifica Paper corrente. |
| Validazione | Proiezione parziale facile, equivalenza audit impossibile con la storia attuale. | Proiezione frozen confrontata con snapshot, audit completo e tutti i batch del prefisso; differential cross-process obbligatorio. |
| Costo | Restore da tutta la storia; persistenza piccola, ma informazioni insufficienti. | Snapshot/audit completo costano memoria e I/O proporzionali alla storia. Nessuna retention o ottimizzazione prematura. |
| Manutenibilità/determinismo | Aggiungere dati necessari renderebbe il formato più ampio; non basta il replay esistente. | DTO pubblici versionati e costruttori frozen; default economici preservati, contesto Decimal verificato. |

Scelta **B**, perché permette l'equivalenza completa dei soli owner logici
richiesti senza cambiare frozen e senza pretendere che R1-D/E contengano dati
assenti. La ricostruzione/verifica con primitive frozen mantiene almeno la
correttezza dimostrabile della proiezione A; il checkpoint conserva anche
l'audit completo. Non si sceglie B per eleganza o velocità.

Tre gap verificati esplicitamente: F02 resta aperto alla reconciliation con
Paper; la consistenza globale fill-ID/payload/owner è verificata durante
restoration, senza cambiare dedup OMS; lo stato durevole incompleto viene
integrato da genesis e snapshot completi. Paper non viene ripristinato.

## Risultato e perimetro

R1-F produce nuovi owner logici equivalenti a un checkpoint di ciclo completo,
con audit completo e verifica delle transizioni locali tramite primitive frozen.
Restituisce un candidato storico: non attesta la verità corrente di Paper e
non autorizza RUNNING. Ogni tail viene rifiutata, anche se il chiamante ritiene
che l'applicazione sia terminata. Nessun replay operativo della tail.

Un solo journal/sessione/simbolo nel perimetro R1-F, scrittore seriale esclusivo
per contratto del chiamante. Nessun lock o garanzia tra processi indipendenti.
Il bridge non mantiene owner paralleli durante l'esecuzione. La proiezione su
owner nuovi esiste soltanto durante validazione/cattura/restore.

File aggiunti, nessun file esistente modificato:

- `recovery/recovery_files/state_bridge.py`: confine di cattura, controllo della storia, restore.
- `recovery/recovery_files/state_codec.py`: serializer espliciti delle DTO e configurazioni.
- `recovery/recovery_tests/test_state_bridge.py`: 17 test unittest deterministici, con subTest.
- `docs/RECOVERY_V1_R1_F_IMPLEMENTATION.md`: questo report.

## API e contratti reali riutilizzati

| API | Contratto |
| --- | --- |
| `record_session_genesis(journal, *, ...)` (`state_bridge.py:81`) | Journal inizialmente vuoto, OMS/audit/dedup vuoti; conserva i valori reali iniziali, fee, RiskConfig, latch, baseline, ID, guard e contesto Decimal. Restituisce JournalRecord immutabile. |
| `begin_recovery_cycle(journal, verified_config, *, verified_genesis, ...)` (`state_bridge.py:203`) | COMMIT di un marcatore PRIMA delle mutazioni del ciclo. Associa ID stabili dei record prepared/feedback, identità del ciclo e i due tempi locali. Non chiama OMS/Paper. |
| `record_state_checkpoint(journal, verified_config, *, verified_genesis, completed_step, ...)` (`state_bridge.py:321`) | Richiede PaperClosedLoopStepResult reale, batch corrispondenti e carry dei suoi snapshot Accounting/dedup/Risk. Acquisisce senza modificare gli owner; verifica coerenza prima dell'unico append atomico. |
| `restore_owners(journal_path, verified_config, *, verified_genesis)` (`state_bridge.py:354`) | Unica API principale di restore. Riapre DurableJournal, verifica tutto il prefisso/tail, crea owner nuovi isolati. Non chiama Paper, Coordinator o Gate. |
| `RestoredOwners` (`state_bridge.py:35`) | Sessione, checkpoint/high-water, OrderStore, AuditTrail completo, Accounting, dedup, evidenze fill, RiskSession, ID generator, LocalTimeGuard. Nessuna autorizzazione operativa. |

`RecoveryIncompleteError` distingue checkpoint assente/tail irrisolta;
`RecoveryStateError` identifica incoerenza, schema/configurazione incompatibile.
Gli errori del DurableJournal mantengono la loro famiglia originale.

API pubbliche frozen riutilizzate: `OrderStore.add/update` e i due dizionari
pubblici (`oms/oms_files/order_store.py:7`); `AuditTrail.entries/append`
(`oms/oms_files/audit_trail.py:138,154`); `ClientOrderIdGenerator`
(`oms/oms_files/command_preparer.py:18`); `prepare_place_command:57`,
`prepare_cancel_command:110`; `apply_execution_response`
(`oms/oms_files/execution_response_handler.py:38`); `apply_execution_result`
(`accounting/accounting_files/accounting_engine.py:85`); `LocalTimeGuard.accept`
(`paper_execution/paper_files/oms_paper_adapter.py:184`). Nessun accesso ai
campi privati degli owner da parte del bridge.

La configurazione Risk effettiva è fornita esternamente e confrontata campo
per campo con genesis (`state_codec.py:171`). Fee e valori iniziali sono
registrati integralmente, non sostituiti da fingerprint. `verified_genesis`
deve essere il JournalRecord conservato fuori dal DB dal produttore iniziale
fidato; ricavarlo dallo stesso journal non verificato annulla questo controllo.
R1-F non introduce un archivio separato per tale riferimento: la sua disponibilità
e provenienza sono una precondizione esplicita. In sua assenza il restore rifiuta.

## Schema persistente e copertura

Si riusa lo schema SQLite v1 di DurableJournal, senza migrazioni o nuove tabelle.
Schema payload Recovery versione 1:

| Record | Campi |
| --- | --- |
| `SESSION_GENESIS` | version, session_id, configuration, configuration_fingerprint, initial_state. Configuration contiene RiskConfig completa, FeeSchedule e profilo aritmetico Decimal. |
| `RECOVERY_CYCLE_STARTED` | version, session_id, cycle_id, intent_record_id, feedback_record_id, decision_processed_at_ms, feedback_processed_at_ms. |
| `RECOVERY_STATE_CHECKPOINT` | version, session_id, checkpoint_id, covered_sequence, last_completed_cycle_id, configuration_fingerprint, covered_prefix_sha256, state, state_sha256. |

`state`: ordini completi con tutte le 13 proprietà OrderState; indice exchange;
tutte le 8 proprietà di ogni AuditEntry, comprese Action/Plan e NOOP/WAIT;
le 6 proprietà Accounting; fill-ID processati; latch/baseline RiskSession;
prefix/next_sequence; last_local_ms. La RiskConfig è nella genesis verificata.
Il registry fill è derivato da TUTTI i feedback coperti, conservati nel journal,
e restituito come tuple di ExecutionResponse complete; non è una seconda dedup.

Numeri OMS/feedback: riuso dei tag R1-D/E, int in stringa decimale e float.hex;
Decimal in stringa senza conversione float, enum espliciti e None preservato.
La prova include contatore oltre 2**53, Decimal `1000.00`, baseline UNAVAILABLE.
Il profilo Decimal conserva precisione, rounding, limiti, clamp e trap; la
proiezione lo applica in localcontext senza cambiare il contesto del caller.
I flag diagnostici sticky del contesto non sono owner persistiti.

Grammatica verificata: GENESIS alla sequenza 1, poi ripetizione esatta di
START → OMS_PREPARED_BATCH → PAPER_FEEDBACK_OBSERVED → CHECKPOINT.
Il prepared deve essere Risk-enabled. Sessione, correlazioni, ID, tempi e
progressione del latch sono verificati (`state_bridge.py:130`).

"Coperta" significa sequenze contigue 1..covered_sequence, con high-water
uguale alla sequenza immediatamente precedente il checkpoint. Il digest lega
ogni record, inclusi checkpoint precedenti e marker: nessuna riga sconosciuta,
duplicata, di altra sessione o saltata è accettata. I checkpoint precedenti
sono verificati per schema, manifest e digest; il loro stato è superato dallo
snapshot completo più recente. L'intera storia prepared/feedback viene invece
confrontata con l'audit completo e la proiezione locale di quest'ultimo snapshot.
I digest rilevano alterazioni, non costituiscono firme o prova contro la
riscrittura intenzionale di un'intera storia valida e dei suoi checksum.

## Confine coerente e invarianti

Ordine necessario del chiamante seriale:

1. Conservare la genesis verificata e confermare START prima di qualunque mutazione.
2. Installare i callback journal reali R1-D/E con gli ID e tempi dichiarati.
3. Eseguire il ciclo esistente, senza scrittori concorrenti.
4. Trasportare esattamente Accounting, processed_fill_ids e next_risk_session restituiti.
5. Catturare, validare e confermare il checkpoint con identità stabile.

Il codice verifica l'identità dei tre snapshot trasportati e i batch del risultato;
valori equivalenti ma ricreati prima del carry sono rifiutati. Cattura e restore
ricostruiscono le transizioni locali su owner nuovi usando le funzioni frozen,
poi confrontano tutte le proprietà persistite. Il bridge verifica entrambi
gli indici, chiavi client corrette e unicità exchange. ID consumati, clock,
Accounting, dedup, snapshot OMS e ogni update audit devono concordare.

Le risposte mantengono il ciclo originario risolto tramite AuditTrail; un fill
osservato dopo il PLACE non viene attribuito al nuovo ciclo. Il latch persistito
deve corrispondere alla decisione durevole finale; baseline originali immutate.
Non si ricalcolano le regole Risk senza gli input originari: le decisioni durevoli
sono evidenza, non prova indipendente della valutazione economica.

Un errore durante capture/COMMIT non riporta successo e non innesca retry.
Il caller deve fermare il percorso e ispezionare il journal. Il bridge non
possiede Paper e non introduce un nuovo fail-stop o un percorso di cancellazione.
Le API legacy rimangono accessibili: nessun interlock contro il bypass del
marker da chiamanti esterni. La disciplina single-writer è obbligatoria;
mutazioni fuori dal protocollo non sono attestabili da un checkpoint precedente.

## Tre gap R1-E e crash window

| Gap | R1-F | Limite aperto |
| --- | --- | --- |
| F02: effetti dentro advance_to senza AdvanceResult | START/prepared senza feedback/checkpoint rendono la tail esplicitamente incompleta. Il test esegue un vero evento Paper prima di interrompere advance_to. | Nessuna ricostruzione degli effetti non restituiti. Serve reconciliation autorevole di Paper sopravvissuto. |
| Global fill-ID consistency | Registry di tutti i fill osservati nella stessa sessione/journal; identità, client/exchange owner e payload devono coincidere. Duplicati compatibili conservano la dedup frozen. | Non vede fill non restituiti in F02, altri journal/sessioni o Paper corrente. Non attesta unicità globale fuori dal perimetro. |
| Incomplete durable state | Genesis completa, audit completo e checkpoint dei logical owner colmano i dati mancanti al solo R1-D/E. Equivalenza differenziale cross-process. | Paper, clock/sequenze/event queue Paper, input market/quote/Health e configurazione operativa Paper non sono ripristinati. |

Per confrontare fill duplicati è escluso soltanto processed_at_ms, tempo di
osservazione riattribuibile al ciclo. Restano esatti response_type, session,
client_order_id, exchange_order_id, exchange_timestamp_ms, reason, fill_id,
quantity e price, inclusa rappresentazione numerica (`state_bridge.py:230`).
R1-F rifiuta incompatibilità PRIMA della proiezione dedup, senza modificare OMS.

| Finestra | Evidenza e comportamento |
| --- | --- |
| C01: prima del prepared COMMIT | START durevole e nessun prepared: tail rifiutata. Prima di START, il protocollo vieta qualsiasi mutazione del ciclo. Nessuna falsa attestazione di intenti. |
| C02: prepared COMMIT / routing parziale | Intenzione preparata osservabile, non esecuzione confermata. Tail rifiutata; reconciliation necessaria. |
| C03/F02: dentro advance_to | Effetti Paper anche parziali e non registrati restano possibili. Nessun feedback/checkpoint completo: rifiuto, senza fallback allo snapshot vecchio. |
| C04: feedback COMMIT prima di OMS | Batch durevole non implica fill contabilizzato. Tail rifiutata, senza ripresa automatica. |
| C05: OMS/Accounting parziali | Manca un risultato completo/carry; proiezione o audit incompleto impediscono checkpoint. Tail rifiutata. |
| C06: applicazione/carry completi prima del checkpoint | Anche questa tail viene rifiutata; non basta supporre che il volatile fosse aggiornato. |
| C07: COMMIT checkpoint ambiguo | Eccezione originale/famiglia journal propagata, mai successo fittizio. Riapertura e ispezione ID stabile: record completo presente oppure tail. Nessun retry con altro ID. |
| C08: checkpoint COMMIT confermato | Restore di nuovi owner logicamente equivalenti allo snapshot coperto. La verità Paper corrente resta da riconciliare. |

## Validation realmente eseguita

Ambiente: Python 3.14.7, Windows build 26300. Copia isolata dei file correnti,
incluse le due modifiche utente; SQLite reale e componenti frozen reali.
Ordine richiesto rispettato, nessun test escluso o pin modificato:

| Comando | Esito |
| --- | --- |
| `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | 96 test OK, 15.414 s; 79 preesistenti + 17 R1-F. |
| `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests risk/risk_tests integration/integration_tests -q` | 1139 test e 624 subtest OK, 1.84 s. |
| `python -B run_tests.py` | 2832 test, 158.796 s; 2 failure + 6 errori, esclusivamente gli otto problemi Research preesistenti. I 17 test R1-F compaiono una volta ciascuno nella discovery. |

Confronto esatto degli ID di failure/error con il log finale R1-E: nessun ID
aggiunto o rimosso. Pin Windows 26200 contro host 26300, nessun intervento:

- ERROR `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop`.
- ERROR `test_failed_trials_retained_without_replacement_exactly_two_rounds`.
- ERROR `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator`.
- ERROR `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial`.
- ERROR `test_repeated_deep_error_has_precedence_over_coverage_evidence`.
- ERROR `test_smoke_runs_exactly_two_fresh_instances_not_evidence`.
- FAIL `test_source_pins_checked_before_exchange_factory`.
- FAIL `test_config_rejects_changed_source_and_hidden_snapshot_retries`.

I primi sette sono in `research/research_tests/test_mexc_book_coverage_runner.py`,
l'ultimo in `research/research_tests/test_mexc_reconnect_lifecycle.py`.
La suite globale non è verde; l'acceptance R1-F ha prove dedicate superate e
nessuna nuova regressione rispetto a questa baseline.

Differential principale: quattro cicli con PLACE, ACK, partial fill 0.4,
CANCEL e HARD_STOP_CANCELLING → HARD_STOP_DRAINED. Snapshot completo dei vivi,
distruzione degli originali e nuovo processo Python con riapertura SQLite:
identici store/indici, tutte le proprietà Accounting, dedup/payload, Risk/latch,
baseline, ID, guard e AuditTrail completo (13 eventi). PLACE/CANCEL/advance/routing
Paper intercettati separatamente per dimostrare zero chiamate nel restore.

Prove addizionali: restore ripetuto crea owner isolati; gate default-deny e
RUNNING irraggiungibile; genesis/checkpoint mancanti; configurazione effettiva
incompatibile; alterazione dello stato anche con digest ricalcolato; sequenza
mancante; record sconosciuto/sessione diversa/checkpoint duplicato; carry
incompleto; clock/indici errati; latch/baseline alterati; tutti i tipi di tail;
F02 reale dopo effetto Paper; fill con quantità/prezzo/exchange time/reason
incompatibili; collisioni client/exchange ownership prima della dedup; duplicato
compatibile tra batch con diverso tempo di osservazione; Decimal/UNAVAILABLE/ID
grande; COMMIT SQLite negato e ACK perso dopo COMMIT realmente eseguito.

Crash reale cross-process: il padre osserva da connessione SQLite indipendente
il confine pre-COMMIT o post-COMMIT, termina il figlio e riapre il journal.
Pre-COMMIT: vecchio checkpoint + tail, rifiuto. Post-COMMIT: nuovo checkpoint
disponibile e candidato ripristinabile. Nessuna simulazione del COMMIT SQLite.
Il test dimostra perdita del processo, non power-loss dell'host o del disco.

### Performance e complessità misurate

Run Recovery: 17 record, 4 checkpoint, 13 audit entry. Payload checkpoint
UTF-8: 3285, 6356, 10264, 10261 byte (media 7541.5 byte).
Media capture + validazione + COMMIT: **9.065 ms** su quattro checkpoint;
restore: **7.702 ms** su cinque riaperture. Dati descrittivi di questo host e
scenario piccolo, nessun limite di performance imposto nei test.

Serializer e proiezione crescono con ordini/audit/risposte. Ogni checkpoint
conserva l'audit completo; storia persistita complessiva può crescere quadraticamente
con il numero di cicli. La verifica dei digest di ogni prefisso checkpoint legge
i prefissi precedenti: costo complessivo potenzialmente quadratico nella storia
(in byte, incluse snapshot ripetute). Il restore riusa la storia completa, senza
promettere velocità costante. Nessuna cache, compressione, retention o scheduler.

## Scope, limiti e dipendenze per Recovery A

Verifica SHA-256 prima della consegna: tutti i 392 file già tracciati sono
identici alla baseline di lavoro, inclusi R1-E e tutti i frozen. I 496 percorsi
protetti del repository originale (135 file runtime inclusi) sono invariati.
Preservate le modifiche utente a
`pair_selection/selector_files/market_universe_updated.py` e `run_tests.py`;
nessuno dei due viene incluso nell'incremento. Hook post-commit invariato,
core.hooksPath non impostato. Nessuna nuova dipendenza, nessun nuovo framework,
nessuna modifica a formule, strategie o contratti Integration.

Acceptance di restoration dei logical owner: superata nel protocollo seriale
documentato, con audit completo, ricostruzione isolata e rifiuto delle tail.
Non è un restore parziale dei logical owner richiesti; gli owner Paper sono
esplicitamente fuori perimetro. Nessuna modifica frozen aggiuntiva necessaria.

RUNNING rimane irraggiungibile; nessun CANCEL-only, HealthInputs o restart
effettivo. Nessuna dichiarazione exactly-once, safe restart, crash-safe o
production-ready. Un batch osservato e un candidato restaurato non dimostrano
rispettivamente Accounting applicato o Paper riconciliato.

Recovery A richiede ancora: Paper sopravvissuto e fonte autorevole per ordini,
fill e stato d'esecuzione; gestione esplicita di routing ambiguo/F02 e tail;
confronto dei fill non osservati con registry e payload; regole per eventuale
ricostruzione/replay coerente della tail; disponibilità fidata della genesis e
verifica delle configurazioni operative necessarie; ownership esclusiva e
integrazione dei marker/callback/checkpoint nel futuro percorso supervisionato;
solo successivamente un protocollo di autorizzazione Gate fondato su restore
e reconciliation dimostrati. Questi requisiti restano aperti, senza simulazioni.

Commit: un solo incremento R1-F, dopo acceptance, con hook attivi. Il post-commit
del repository esegue automaticamente push. L'utente ha fornito la successiva
autorizzazione esplicita richiesta dalla specifica: «Autorizzo commit e push».
Nessun hook viene disabilitato o modificato.
