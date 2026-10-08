# Recovery v1 — R1-D.1 + R1-E

Baseline: `ad44236c7703bae24520ee25c952c88febf0927d`, branch `master`,
repository `RFlow02/trading_bot`. Perimetro Paper offline, seriale, single-writer.
I due incrementi hanno test e commit separati. Non viene implementato safe restart.

La richiesta allegata e la sua integrazione dell'utente sono le istruzioni
correnti. AGENTS, acceptance OMS/Paper e Risk, audit R0-B e report R1-A,
R1-A.1/R1-B, R1-C e R1-C.1/R1-D sono riferimenti tecnici e storici letti,
non autorizzazioni a estendere il task. L'autorizzazione persistente dell'utente
comprende commit e pubblicazione su GitHub con l'hook originale attivo.

## Checkpoint R1-D.1 — Coordinator hardening

`RecoveryCoordinator.run_paper_step()` non accetta più `before_route` e non
lo propaga al delegate. La sua assenza è intenzionale: quando esisterà una vera
autorizzazione RUNNING, il Coordinator dovrà possedere il journal e costruire
internamente i callback. Tale capacità rimane assente in questo incremento.
Nessun sostituto, nuovo sistema di ownership o percorso operativo è introdotto.

File modificati: `recovery/recovery_files/recovery_coordinator.py`,
`recovery/recovery_tests/test_recovery_coordinator.py`,
`recovery/recovery_tests/test_prepared_batch_journal.py`. File aggiunto: questo report.
Tutti i frozen, incluse le firme legacy Integration, restano identici alla baseline.

Il test di firma conserva il confronto di tutti i parametri precedenti, tipi,
default e risultato, escludendo esplicitamente il solo hook Integration.
I test con journal reale rifiutano `None`, callback journal, lambda e booleano
con `TypeError` in tutte le fasi chiuse, senza mutare owner o journal.
I test delle normali chiamate supervisionate continuano a verificare il rifiuto
del Gate prima di qualunque ingresso downstream. RUNNING resta irraggiungibile;
HALTED resta terminale. I percorsi diretti legacy possono ancora aggirare il Coordinator.

## Validazione R1-D.1

Eseguiti nell'ordine, nella copia isolata dei tracked correnti (incluse le due
modifiche utente), Python 3.14.7, bytecode e cache pytest disattivati:

| Suite | Risultato reale |
| --- | --- |
| `python -B -m unittest discover -s recovery/recovery_tests -t . -v` | 58 metodi, OK, 8.901 s |
| `python -B -m pytest -p no:cacheprovider oms/oms_tests paper_execution/paper_tests accounting/accounting_tests risk/risk_tests integration/integration_tests -q` | 1139 passed, 624 subtests passed, 1.85 s |
| `python -B run_tests.py` | 2794 test; 58 Recovery OK, ciascuno una volta; solo 2 failure + 6 error Research già noti |

Gli otto ID coincidono con il log finale della baseline R1-D: pin Windows 26200
contro host 26300. La suite globale non è verde; nessun pin o test è escluso,
modificato o occultato. Checkpoint R1-D.1 superato, prima di iniziare R1-E.
Verifica hash: 386 tracked fuori dai tre file Recovery modificati invariati
nella copia testata; tutti i frozen invariati. Diff di produzione: +2 / -2 righe,
nessuna nuova API. Journal e Gate non cambiano.

Primo commit: **`561cbf65469dc55bad7f6cfcd2650141fa4444d7`**, pubblicato e
verificato su `origin/master` prima dell'inizio di R1-E. Runner completo:
145.322 s. Diff Git: **4 file, +63 / -7** (produzione +2/-2, test +11/-5,
report iniziale 50 righe). Il report viene ampliato soltanto nella seconda fase.

## R1-E — Durable feedback ingestion

**Con il callback journal reale installato, il batch restituito con successo
da Paper è confermato in SQLite prima di qualsiasi applicazione delle sue
risposte a OMS, AuditTrail, dedup o Accounting.** Questa garanzia non copre
effetti Paper interrotti dentro `advance_to`, stato completo o ripresa operativa.

### File e API

| File | Cambiamento |
| --- | --- |
| [paper_feedback_cycle.py:25](../integration/integration_files/paper_feedback_cycle.py#L25) | Parametro finale `before_apply_feedback=None`; chiamata sincrona prima del ciclo OMS, nello stesso catch BaseException post-advance: +6 righe. |
| [paper_closed_loop.py:40](../integration/integration_files/paper_closed_loop.py#L40) | Stesso parametro finale; forwarding al feedback solo se non None: +4 righe. |
| [feedback_batch_journal.py:36](../recovery/recovery_files/feedback_batch_journal.py#L36) | Nuova factory e due serializer espliciti, 85 righe; nessuna nuova classe/tabella/dipendenza. |
| [test_feedback_batch_journal.py](../recovery/recovery_tests/test_feedback_batch_journal.py) | Nuovi 21 metodi unittest con subTest, runtime/SQLite reali, osservazione e fault injection circoscritta. |
| [test_recovery_coordinator.py:160](../recovery/recovery_tests/test_recovery_coordinator.py#L160) | Confronto firma: entrambi i callback Integration intenzionalmente assenti dal Coordinator. |
| [test_risk_session_state.py:74](../integration/integration_tests/test_risk_session_state.py#L74) | Adeguamento della sola aspettativa della firma finale del loop; posizione/default di Risk e before_route conservati. |
| Questo report | Checkpoint, formato, prove e limiti. |

L'adeguamento del test di firma Integration è necessario per l'aggiunta finale
richiesta: la vecchia aspettativa degli ultimi tre parametri non può rimanere
identica aggiungendo un quarto parametro. Non viene indebolito un algoritmo
frozen. Nessun altro source/test frozen è modificato.

Il contratto Integration è `before_apply_feedback(advance_result,
local_processed_at_ms)`, una chiamata sincrona per advance riuscito, anche con
zero risposte o zero eventi. Il valore restituito è ignorato. Callback asincroni
non appartengono a questo contratto; una callback arbitraria non attesta COMMIT.
L'acceptance di persistenza riguarda la factory journal reale di R1-E.

La factory richiede `DurableJournal` reale e keyword obbligatorie `session_id`,
`feedback_batch_id`, `observing_cycle_id`, `feedback_processed_at_ms`. Nessun ID,
tempo o nuova sessione generato implicitamente. Il callback valida il tempo
locale contro quello associato, il DTO AdvanceResult, final_time_ms e le tuple
tipizzate complete, serializza e restituisce JournalRecord soltanto dopo append
riuscito. Identità del ciclo e sessione sono metadati espliciti del caller, senza
attestazione di ownership o binding automatico al ciclo Integration.

Sequenza reale: [LocalTimeGuard.accept:49](../integration/integration_files/paper_feedback_cycle.py#L49)
→ [advance_to:51](../integration/integration_files/paper_feedback_cycle.py#L51)
→ AdvanceResult completo → [callback nel try:62](../integration/integration_files/paper_feedback_cycle.py#L62)
→ [append/COMMIT:190](../recovery/recovery_files/durable_journal.py#L190)
→ remapping locale/provenienza audit → applicazione OMS → dedup → Accounting.
Errore del callback invalida Paper e propaga l'identica eccezione senza applicare
risposte. Il clock locale e Paper possono già essere avanzati: nessun rollback.

None conserva il flusso precedente e non aggiunge keyword al delegate. Il
Coordinator non espone nessuno dei due callback, non possiede ancora un journal
e rifiuta ogni operazione; RUNNING resta irraggiungibile. I percorsi diretti
Integration/OMS/Paper restano pubblici, quindi il Gate non è globale.

### Record PAPER_FEEDBACK_OBSERVED

Schema SQL **v1 invariato**, una riga atomica `journal_records` per batch.
`record_id=feedback_batch_id`, `correlation_id=observing_cycle_id`,
`session_id` esplicito, `event_type=PAPER_FEEDBACK_OBSERVED`. UNIQUE(record_id)
è globale al database, anche fra tipi/sessioni; ID dei batch intent/feedback
devono essere distinti. Un duplicato, anche identico, genera JournalConflictError,
senza overwrite, identità sostitutiva, application o retry.

| Campo payload v1 | Contenuto |
| --- | --- |
| version | 1 |
| session_id, feedback_batch_id, observing_cycle_id | Identità dichiarate dal caller; il ciclo **osserva** il feedback, non origina necessariamente gli ordini. |
| feedback_processed_at_ms | Tempo locale dell'applicazione prevista, verificato rispetto al callback. |
| final_time_ms | Esatto tempo finale exchange restituito da Paper. |
| execution_responses | Lista completa nel medesimo ordine della tuple restituita. |
| processed_event_metadata | Lista nel medesimo ordine dei ScheduledEvent processati. |

Ogni [risposta:13](../recovery/recovery_files/feedback_batch_journal.py#L13)
conserva tutti i nove campi frozen: response_type, client_order_id,
exchange_order_id, processed_at_ms, exchange_timestamp_ms, reason, fill_id,
fill_quantity, fill_price; None resta null. Enum esplicito. Tempi raw Paper
non sono sostituiti dai tempi rimappati locali; i due domini restano distinti.

Quantity/price riusano il codec R1-D `_number`: int come stringa decimale con
tag int, float finito come stringa float.hex con tag float. Nessun int→float,
arrotondamento o calcolo economico. Round trip test-only con grandi interi
oltre 2^53 e float adiacenti. I timestamp/sequence/priority sono interi JSON
nativi, conservati esattamente da Python: un consumer futuro deve leggere
interi esatti, senza convertirli in float. Nessun decoder operativo aggiunto.

I [metadati causali:24](../recovery/recovery_files/feedback_batch_journal.py#L24)
sono scheduled_at_ms, sequence_id, event_type, priorità del contratto EventQueue,
client_order_id, market_symbol, market_exchange_timestamp_ms, trade_id.
Le ultime tre informazioni sono null dove assenti. Non si inventa un legame
1:1 risposta/evento che AdvanceResult non espone. Un evento trade può produrre
più fill; entrambi gli ordini restituiti sono conservati.

Non sono persistiti i payload completi di book/trade/top, ordini Paper globali,
coda futura, book knowledge, unmodeled opportunities, trade dedup, contatori,
causal high-water mark, failed flag o snapshot degli owner. Questi metadati
non costituiscono uno snapshot Paper né un input completo per replay.

La correlazione effettiva delle risposte alla PLACE/CANCEL originaria continua
a usare AuditTrail.resolve_response_decision_id, senza assegnare la decisione
osservante a tutte le risposte. Il test del ciclo successivo conserva in audit
`decision-0` per ACK/fill osservati e registrati nel ciclo `decision-1`.

### Crash window e limiti delle prove

| Finestra | Evidenza e comportamento |
| --- | --- |
| F01, prima advance | Validazione temporale respinta senza accesso Paper; separata interruzione iniettata prima del corpo advance, zero feedback/record. Nella chiamata standalone Paper resta sano; il loop può avere già effetti di decisione ed usa il proprio fail-stop. |
| F02, dentro advance | SystemExit iniettato dopo il vero aggiornamento ACK Paper: clock/ordine/queue già mutati, AdvanceResult non restituito, zero record e zero applicazioni. Paper invalida la run. **Finestra non recuperata**. |
| F03, errore journal dopo advance | SQLite reale query_only: zero chiamate OMS/Accounting, store/audit/dedup/Accounting invariati rispetto al pre-feedback, Paper invalido e clock già avanzato. Errore journal identico propagato. |
| F04, COMMIT prima apply | Kill reale di processo figlio bloccato nel hook dopo COMMIT. Reader indipendente e reopen conservano fill+ACK; prima della kill il figlio verifica OMS PENDING_NEW, zero receipt/fill contabili. Batch durevole, **applicazione non dimostrata**. |
| F05, durante apply | Iniezione dopo il vero primo OMS oppure prima del secondo Accounting: OMS/audit avanzati, stato Accounting/dedup del caller vecchio, possibile nuovo Accounting solo locale. Record completo durevole e run invalidata; nessun rollback/ripresa automatica. |
| F06, COMMIT ambiguo | SQLite authorizer nega COMMIT: assenza record alla riapertura. Separatamente Connection reale esegue COMMIT e poi solleva OperationalError: record presente ma callback fallita. In entrambi zero apply/retry, nessun falso successo. Ispezione successiva per ID stabile, non nuova identità. |

Solo F04 usa morte reale del processo in questa suite. F01/F02/F03/F05/F06
sono verifiche deterministiche del boundary con fault injection descritta;
non prove di tutti i punti d'interruzione, guasto disco o power loss.
DELETE/EXTRA e le assunzioni SQLite/filesystem restano quelle R1-C.

### Fill identity e dedup

Le risposte conservano l'intero payload fill e le identità client/exchange,
sessione/batch osservante e tempi. Questo rende disponibili i dati da confrontare
in una futura ricostruzione. Non viene introdotta una seconda dedup OMS.
La UNIQUE del batch non è unicità globale del fill_id. Il test registra in un
altro batch due DTO con lo stesso fill_id e quantità diverse e verifica che
entrambi i payload rimangano visibili; non li applica al runtime.

R1-E verifica struttura, rappresentazione, unicità del record e ordine, **non
coerenza globale fill-ID→payload/owner**. L'OMS frozen verifica exchange identity
prima del no-op duplicato, ma il set dei fill processati non confronta payload
già osservati. Replay/restore futuro dovrà confrontare questi dati e restare
fail-closed su incompatibilità, prima di applicare fill. Tale verifica resta
un requisito da implementare, non una garanzia attuale.

Un record confermato non prova fill contabilizzato; non esistono application
markers/checkpoint correlati né exactly-once Accounting. Non è sicuro riusare
il runtime parzialmente applicato o riprodurre le risposte su stato arbitrario.

### Test e complessità

Le prove positive usano OMS/Paper/Accounting/Risk e SQLite reali. Le patch
osservano le applicazioni chiamando le funzioni originali o iniettano errori
precisamente delimitati. ORDER_ACCEPTED, CANCEL_CONFIRMED, CANCEL_REJECTED,
fill parziali/multipli vengono prodotti da Paper reale. Paper non ha producer
ORDER_REJECTED: il test sostituisce un ACK nel risultato di un vero advance
con DTO rejection valido per verificarne il contratto, senza dichiarare una
funzionalità Paper nuova. Omitted/None confrontati su tutti gli owner, nei
percorsi standalone/loop e legacy/Risk. I due callback journal usati insieme
confermano intent prima di feedback, senza aprire il Gate.

| Prova | Riferimento |
| --- | --- |
| COMMIT visibile prima OMS/Accounting, due risposte in ordine | [test:104](../recovery/recovery_tests/test_feedback_batch_journal.py#L104) |
| Due fill parziali, nove campi e clock separati | [test:151](../recovery/recovery_tests/test_feedback_batch_journal.py#L151) |
| Decisione originaria distinta da ciclo osservante | [test:168](../recovery/recovery_tests/test_feedback_batch_journal.py#L168) |
| Confirmation/rejection e batch vuoti | [test:181](../recovery/recovery_tests/test_feedback_batch_journal.py#L181), [test:220](../recovery/recovery_tests/test_feedback_batch_journal.py#L220) |
| F01/F02/F03, identità degli errori | [test:246](../recovery/recovery_tests/test_feedback_batch_journal.py#L246), [test:264](../recovery/recovery_tests/test_feedback_batch_journal.py#L264), [test:288](../recovery/recovery_tests/test_feedback_batch_journal.py#L288), [test:315](../recovery/recovery_tests/test_feedback_batch_journal.py#L315) |
| F05/F06 | [test:338](../recovery/recovery_tests/test_feedback_batch_journal.py#L338), [test:379](../recovery/recovery_tests/test_feedback_batch_journal.py#L379) |
| Batch duplicati, conflitti fill conservati, codec/validazione | [test:422](../recovery/recovery_tests/test_feedback_batch_journal.py#L422), [test:444](../recovery/recovery_tests/test_feedback_batch_journal.py#L444), [test:456](../recovery/recovery_tests/test_feedback_batch_journal.py#L456) |
| Legacy/None, intent+feedback, errori originali | [test:474](../recovery/recovery_tests/test_feedback_batch_journal.py#L474), [test:491](../recovery/recovery_tests/test_feedback_batch_journal.py#L491), [test:511](../recovery/recovery_tests/test_feedback_batch_journal.py#L511) |
| Gate, firma, kill reale F04 | [test:527](../recovery/recovery_tests/test_feedback_batch_journal.py#L527), [test:546](../recovery/recovery_tests/test_feedback_batch_journal.py#L546), [test:576](../recovery/recovery_tests/test_feedback_batch_journal.py#L576) |

Serializzazione proporzionale al numero di risposte/eventi e alla dimensione
del payload, memoria O(payload), un append per batch. Nessuna scansione dei
record precedenti sul percorso append; restano costo indice SQLite e I/O
durevole. Il nuovo serializer riusa il codec numerico R1-D senza duplicarlo;
nessun framework, registry, lock/process management o nuova logica di matching.

[Misure:553](../recovery/recovery_tests/test_feedback_batch_journal.py#L553)
informative nel run Recovery finale, stesso host, Python 3.14.7, SQLite 3.50.4,
DELETE/EXTRA. Cinque runtime nuovi per caso; misurato solo il callback reale,
inclusi serializzazione/append/COMMIT, esclusi quoting/advance/applicazione.
Database esclusivamente temporaneo; nessuna soglia temporale nei test.

| Caso | Byte JSON UTF-8 per payload, cinque campioni uguali | Costo medio callback+COMMIT, ms |
| --- | --- | --- |
| Idle, zero eventi/risposte | 217 | 3.205 |
| Quattro eventi mercato, zero risposte | 973 | 3.216 |
| Due ACK | 1435 | 3.186 |
| Due fill + ACK | 2266 | 3.270 |

Dimensioni dipendono dai metadati/ID dei campioni; il costo descrive questa
misura locale e non è una garanzia di performance o durabilità hardware.

## Validazione finale R1-E

Recovery: **79 metodi OK, 6.790 s**, inclusi 21 nuovi R1-E. Frozen pertinenti:
**1139 passed, 624 subtests passed, 1.79 s**, stessi comandi/ordine R1-D.1.
`python -B run_tests.py`: **2815 test, 149.161 s**; **79 Recovery OK,
ciascuno eseguito esattamente una volta**. Solo **2 failure + 6 error Research**,
stessi otto ID del checkpoint R1-D.1 e della baseline R1-D, nessuna regressione
nuova. Nessun test escluso, pin modificato o runner cambiato.

Problemi Research già noti, registrati separatamente dall'acceptance Recovery:

| File sotto research/research_tests/ | Esito | ID |
| --- | --- | --- |
| test_mexc_book_coverage_runner.py | ERROR | test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop |
| stesso file | ERROR | test_failed_trials_retained_without_replacement_exactly_two_rounds |
| stesso file | ERROR | test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator |
| stesso file | ERROR | test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial |
| stesso file | ERROR | test_repeated_deep_error_has_precedence_over_coverage_evidence |
| stesso file | ERROR | test_smoke_runs_exactly_two_fresh_instances_not_evidence |
| stesso file | FAIL | test_source_pins_checked_before_exchange_factory |
| test_mexc_reconnect_lifecycle.py | FAIL | test_config_rejects_changed_source_and_hidden_snapshot_retries |

Tutti riferiti al pin `Windows-11-10.0.26200-SP0` rispetto all'host
`Windows-11-10.0.26300-SP0`. La suite globale rimane rossa, senza mascheramento.

Verifica task-local: **385 tracked** del checkpoint fuori dai cinque file
esistenti modificati invariati nella copia testata. Sottratti soltanto il nuovo
parametro, chiamata, forwarding e righe doc del hook, l'AST di entrambi i
boundary coincide con quello del checkpoint. Journal/schema, Gate, Coordinator
di produzione e tutti gli altri frozen non cambiano in R1-E.

## Protezione, dipendenze e gap residui

Baseline iniziale: **389 tracked**, **135 runtime**, **493 percorsi distinti**
protetti mediante hash; checkpoint R1-D.1: **390 tracked**. Esecuzione nella
copia isolata, database/benchmark temporanei e log esterni al repository.
I sei tracked originali interessati dai due incrementi sono gli unici sorgenti/
test esistenti cambiati; gli altri **383 tracked originali** restano invariati.
Le due modifiche utente iniziali (`run_tests.py` e selector), set/hash di tutti
i 135 runtime, hook post-commit e assenza di override restano preservati.
I file trasferiti sono confrontati con i byte realmente testati. Gli indici dei
commit contengono soltanto i file enumerati; nessun dato runtime o segreto.

Produzione R1-E: **+95 / -0 righe**: 85 del nuovo modulo e 10 sui boundary
autorizzati. Test R1-E: 637 righe nuove e adeguamenti di due test di firma;
nessuna modifica al runner, SQL schema, algoritmo o componente frozen ulteriore.
Il diff di ciascun incremento è controllato prima del relativo commit con
hook attivo; SHA finale e conferma della pubblicazione sono nella consegna,
evitando un riferimento autoreferenziale del secondo commit.

Dipendenze riusate: DurableJournal v1 e codec R1-D, contratti AdvanceResult/
ExecutionResponse/ScheduledEvent, fail-stop e risoluzione audit Integration.
RUNNING richiede ancora restore autorevole, reconciliation, ownership e sessione
Risk originale verificata; nessuna di queste prove viene fabbricata dal record.

Restano aperti stato Paper completo e F02, input/posizione replay completi,
atomicità durevole fra OMS/audit/dedup/Accounting/Risk, confronto globale dei
fill incompatibili, application checkpoint, latch/config/baseline originali,
ambiguità di routing/COMMIT e enforcement sugli entry point diretti. Nessun
restore, reconciliation, CANCEL-only, apertura RUNNING o safe restart viene
implementato. Un runtime parziale deve restare inutilizzabile fino a futura
ricostruzione coerente; i P0 dell'audit R0-B non sono chiusi da questi incrementi.

R1-D.1 e R1-E si fermano rispettivamente alla rimozione del callback pubblico
e alla registrazione durevole del feedback restituito. **Nessuna certificazione
crash-safe, restart-safe o production-ready.**

## Limiti

Nessuna garanzia di ownership fra processi, restore, reconciliation, CANCEL-only,
Accounting exactly-once, atomicità fra SQLite e owner volatili o crash-safety.
Runner, modifiche utente, dati runtime e hook Git sono preservati.
