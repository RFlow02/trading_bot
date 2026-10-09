# Recovery A.2 — Authoritative Paper Evidence

Baseline `56a5242ec957b81ac3203ed9636ee58db9d42df9`, master, 2026-10-09.
Paper offline, seriale, single-writer. Un incremento e un solo commit finale.

## Risultato e significato di MATCH

Paper espone identità dichiarata, inventario completo degli ordini trattenuti
e ledger delle risposte originali generate. Recovery verifica questi dati
pubblici contro HistoricalCandidate e tail, senza routing o applicazioni.
Il candidato esporta ora il final_time_ms dell'ultimo feedback durevole
coperto dal checkpoint, anche per batch vuoti. Record SQLite e checkpoint
v1/v2 non cambiano.

Le coperture prima sempre mancanti in A.1 possono ora essere soddisfatte.
Nei casi completi e coerenti verificati si ottiene MATCH globale di evidenza.
MATCH attesta solo i confronti disponibili in questo report: non certifica
l'intera EventQueue/book state, provenienza arbitraria degli input, adozione
degli owner, accounting futuro, ripresa o assenza di crash window.
Il report non autorizza operazioni; RUNNING resta irraggiungibile.

Un effetto F02 con risposta già registrata conserva il vero DTO nell'istanza
Paper sopravvissuta. Il gap dopo mutazione ma prima della registrazione è
rilevato conservativamente dal marker e resta UNRESOLVED. Nessuna atomicità,
exactly-once, crash-safety o safe restart del bot viene dichiarata.

## Architecture preflight e autorizzazione frozen

Il diff concreto è stato presentato prima di applicarlo e autorizzato con
la risposta dell'utente: «Autorizzo il diff proposto».
La patch approvata tocca soltanto
`paper_execution/paper_files/paper_exchange.py`: **+50 / -4**.
SHA-256 della patch unificata presentata:
`B04460556DC37C6C0C52637BE61346F3899040D3C9BF69746CA3D297D5141CB6`.
Il confronto finale verifica uguaglianza esatta con quella patch, non solo
uguaglianza del numero di linee.

Gli unici metodi preesistenti con AST diverso sono __init__,
_process_order_ack, _process_cancel_effective e _apply_fill. Le nuove API
sono additive. Nessun riordinamento delle istruzioni preesistenti di
matching, scrittura ordine o allocazione fill-ID; il nuovo begin/record
circonda quei confini. advance_to/_advance_to, trade matching, causalità,
EventQueue e contratti DTO rimangono invariati. Un errore nel nuovo confine
segue il fail-stop pubblico preesistente.

| API pubblica e riferimento corrente | Contratto |
| --- | --- |
| `paper_execution/paper_files/paper_exchange.py:126`, `execution_session_id` | Property read-only: identità originale stringa o None; nessun alias dal formato degli ID. |
| `paper_execution/paper_files/paper_exchange.py:130`, `orders_snapshot` | Tuple completa dei PaperOrder frozen trattenuti, ordinata per client_order_id, inclusi terminali e orfani. |
| `paper_execution/paper_files/paper_exchange.py:134`, `execution_responses_snapshot` | Tuple degli oggetti ExecutionResponse originali, in ordine di generazione; disponibile anche dopo fail-stop. |
| `paper_execution/paper_files/paper_exchange.py:144`, `execution_evidence_complete` | Property read-only: nessun produttore di risposta ha lasciato aperto il proprio confine mutazione/registrazione. |

| Punto esatto e riferimento corrente | Intervento |
| --- | --- |
| `paper_execution/paper_files/paper_exchange.py:86`, `__init__` | Lista di riferimenti alle risposte originali e marker privato inizialmente chiuso. |
| `paper_execution/paper_files/paper_exchange.py:152`, `_begin_execution_response` | Rifiuta un confine già incompleto; apre il marker prima della possibile scrittura ordine. |
| `paper_execution/paper_files/paper_exchange.py:157`, `_record_execution_response` | Append del DTO originale, chiusura marker solo dopo append, return dello stesso oggetto. |
| `paper_execution/paper_files/paper_exchange.py:438`, `_process_order_ack` | Marker prima della scrittura acknowledged_at_ms; registra ORDER_ACCEPTED prima del return. |
| `paper_execution/paper_files/paper_exchange.py:594`, `_process_cancel_effective` | Registra CANCEL_REJECTED nel ramo FILLED e CANCEL_CONFIRMED dopo la scrittura REMOVED. |
| `paper_execution/paper_files/paper_exchange.py:619`, `_apply_fill` | Marker prima di filled_quantity/status; conservato ordine preesistente: scrittura ordine, fill ID, DTO, registrazione. |

Le tuple copiano riferimenti a DTO frozen; vecchi snapshot non crescono dopo
altre generazioni. Non esportano owner mutabili né setter del marker. Ordini
e risposte restano leggibili dopo fail-stop, sotto accesso seriale del caller.
Paper genera ORDER_ACCEPTED, CANCEL_CONFIRMED, CANCEL_REJECTED e FILL_RECEIVED
nei produttori registrati. Un submit_place che solleva non genera un
ORDER_REJECTED nativo: nessuna risposta sintetica è aggiunta al ledger.

## Confine del registro e crash windows

| Finestra | Evidenza reale e classificazione |
| --- | --- |
| Prima del marker/effetto del produttore | Nessuna nuova scrittura di risposta da quel produttore; clock, queue o book possono già essere cambiati dal batch. failed e contesto restano controlli separati. |
| Dopo marker, prima della scrittura ordine | complete=False in modo conservativo, anche se la nuova scrittura non è avvenuta. |
| Dopo scrittura ordine, prima di fill-ID/DTO/append | Ordine può essere cambiato senza DTO registrato. complete=False; cumulative e payload mancanti restano UNRESOLVED, mai riempiti artificialmente. |
| Durante append / dopo append prima della chiusura marker | DTO può essere presente; complete=False fino alla chiusura. Il test appende realmente e poi interrompe. |
| Dopo registrazione, prima del return dell'evento/AdvanceResult: F02 | Originale trattenuto; complete può essere True per il ledger, ma failed=True e tail non applicata mantengono UNRESOLVED. Nessun AdvanceResult di successo o feedback SQLite inventato. |
| Altri errori di clock, queue, book o trade bookkeeping dentro advance_to | Ledger non rappresenta tutto Paper. Il fail-stop resta efficace; nessuna ricostruzione delle mutazioni di simulazione mancanti. |
| AdvanceResult restituito, journal fallito: F03 | Risposte generate presenti ma non osservate durevolmente; OMS/Accounting non ricevono il batch e Paper è invalidato dal boundary R1-E invariato. |
| Feedback COMMIT, applicazione interrotta: F04/F05 | La durevolezza del batch non prova applicazione dei fill. Il candidato coperto e la tail restano distinti; nessuna applicazione/adoption automatica. |
| COMMIT ambiguo: F06 | Si riusano identità stabili e ispezione A.0.1; il ledger non risolve la perdita dell'ack del caller e non introduce retry. |
| Process death | Questo ledger e Paper sono in memoria e non sopravvivono. La stessa istanza Paper sopravvissuta è una precondizione, non una proprietà dimostrata da una stringa. |

Il marker descrive solo i confini dei produttori registrati. True non significa
batch riuscito, consegna completa, stato completo Paper o persistenza.
Un confine incompleto non può essere cancellato da un successivo begin:
il helper lo rifiuta. Nessun reset/recovery del failed flag viene introdotto.
La copertura parte dal costruttore A.2, non è retroattiva e non può essere
fabbricata per un Paper vecchio reinizializzandolo dal journal.

## Recovery: cutoff e API

`recovery/recovery_files/history_inspection.py:182`, `inspect_recovery_history` seleziona il feedback
`history[len(checkpoints) - 1][2]["final_time_ms"]` della porzione coperta,
dopo validazione di schema, causalità, monotonicità e checkpoint. Non usa
previous_final_time, che può includere la tail; non usa il clock locale OMS.

`recovery/recovery_files/history_inspection.py:59`, `HistoricalCandidate` mantiene i cinque campi
del costruttore e accetta sia il precedente JSON a tre chiavi sia l'export
nuovo con last_confirmed_final_time_ms, controllato nel digest del candidato.
`recovery/recovery_files/history_inspection.py:102`, `last_confirmed_final_time_ms` ritorna il cutoff o None
per un vecchio snapshot in memoria; None lascia la relativa prova UNRESOLVED.
Nuovo metadato presente: solo int non negativo, escluso bool. Nessuna
modifica dei payload persistenti, schema SQLite, codec o checksum preesistenti.

`recovery/recovery_files/paper_reconciliation.py:257`, `reconcile_paper_state` conserva la firma
`reconcile_paper_state(inspection, paper_exchange) -> ReconciliationReport`.
Richiede l'ispezione A.0.1 verificata e il Paper sopravvissuto. Non legge
attributi privati Paper; una sola enumerazione pubblica completa sostituisce
le query get_order degli ID noti. Nessuna scansione SQLite dentro il reconciler.
L'ispezione del journal resta il boundary di verifica della storia, non
un'operazione sostituita dalla fiducia in un DTO costruito arbitrariamente.

`recovery/recovery_files/paper_reconciliation.py:60`, `ReconciliationReport` aggiunge a fine struttura:
paper_execution_session_id, paper_execution_evidence_complete,
last_confirmed_final_time_ms, orphan_order_ids e paper_responses.
`recovery/recovery_files/paper_reconciliation.py:50`, `PaperResponseComparison` conserva il DTO Paper
originale, le osservazioni durevoli corrispondenti, checks e status.
Tutte queste strutture restano profondamente immutabili e prive di autorità.

## Sessione, fill e risposte

SESSION_GENESIS contiene la sessione journal ma nessun alias Paper separato.
Il contratto locale supportato usa esplicitamente lo stesso ID nei due domini.
Uguaglianza non None soddisfa SESSION_ID_MATCH solo sotto le precondizioni
di origine fidata e istanza sopravvissuta. None o etichette legacy diverse
producono SESSION_BINDING_NOT_ATTESTED/UNRESOLVED: non viene inventato un
alias dal client-order-ID generator, dal prefisso fill o da un flag.
Le fixture legacy r1f-session/r36 rimangono compatibili e non certificano
questo binding. Non si migra o riscrive il genesis.
Un Paper ricreato con la stessa etichetta non è distinguibile tramite questa
property; per questo la sopravvivenza resta una precondizione del caller.

Recovery riusa `state_bridge.py:281`, _fill_registry, per verificare identità,
ownership e payload sia dentro i due insiemi sia fra essi. Stesso fill_id con
client/exchange ID, quantità, prezzo, exchange timestamp o reason incompatibili
solleva RecoveryStateError, senza modifica degli owner. Non c'è una seconda
dedup OMS. Le quantità cumulative vengono confrontate con i fill ID unici.

Il registry preesistente esclude processed_at_ms dall'identità del fill,
perché è tempo di osservazione; A.2 conserva comunque il campo originale.
Una discordanza fra tempi raw osservati e generati viene esposta separatamente
e resta UNRESOLVED per il fill. Per ACK/CANCEL raw è contraddizione MISMATCH.
Le risposte non-fill del prefisso provengono dall'audit con processed_at_ms
locale rimappato; quel timestamp non è confrontato come clock exchange.
I nove campi originali restano nel ledger Paper; i fill raw e la tail
mantengono la rappresentazione numerica preesistente, senza conversioni.

`recovery/recovery_files/paper_reconciliation.py:225`, `_compare_responses` abbina per payload
canonico senza il tempo di osservazione. Le redelivery fill compatibili
possono riferirsi a un unico fill generato. Per non-fill, un'osservazione
viene consumata una sola volta nel confronto: non copre due generazioni.
Il ledger mantiene sempre l'ordine originale; il confronto non applica
dedup, feedback o accounting.

PAPER_GENERATED_NOT_DURABLY_OBSERVED distingue un DTO presente in Paper da
una risposta presente nella storia durevole. Non equivale automaticamente
a «non consegnata»: F03 può aver restituito AdvanceResult prima del fallimento
journal. Solo le prove F02 controllate dimostrano mancato ritorno del batch.
Un record confermato non equivale a un fill contabilizzato.

## Classificazioni risolte e residue

| Situazione | Classificazione effettiva |
| --- | --- |
| Stessa identità esplicita, inventario completo, ledger completo, cutoff verificato e confronti coerenti senza tail | MATCH dei controlli e globale di evidenza; provato prima/dopo ACK, partial/full fill e cancel confermato/rifiutato. |
| Inventario prima non enumerabile | PAPER_ORDER_INVENTORY_COMPLETE può essere MATCH; tutti gli ordini trattenuti sono comparati, inclusi terminali. |
| Orfano rispetto agli ID noti nella storia/tail | PAPER_ORPHAN/UNRESOLVED e ORDER_CONTEXT_MISSING; inventario visibile, nessuna adozione in OMS. |
| ID noto solo nei metadati eventi tail | Ordine comunque confrontato; contesto mancante resta UNRESOLVED, nessuna attribuzione alla decisione corrente. |
| Fill Paper generato e conservato ma assente dal durevole | Payload ora disponibile; PAPER_FILL_NOT_OBSERVED_DURABLY e risposta UNRESOLVED, anziché affermare sempre payload mancante. |
| Effetto Paper senza record completo | PAPER_RESPONSE_RECORDING_COMPLETE e PAPER_GENERATED_CUMULATIVE UNRESOLVED; FILL_PAYLOAD_MISSING dove il DTO manca. |
| Risposta durevole assente dal ledger completo | DURABLE_RESPONSE_NOT_IN_PAPER/MISMATCH; se ledger incompleto, assenza non attesta contraddizione e resta UNRESOLVED. |
| Fill incompatibile globale | RecoveryStateError fail-closed. |
| Quantità, termini, ID o tempi che contraddicono le prove | MISMATCH conserva precedenza su UNRESOLVED. |
| Tail, effetti post-checkpoint, clock avanzato dopo feedback o Paper failed | UNRESOLVED salvo contraddizioni già sufficienti per MISMATCH; nessuna ripresa automatica. |
| Sessione legacy non attestata o cutoff di vecchio candidato assente | UNRESOLVED; nessuna nuova dichiarazione ottenuta da dati mancanti. |

## Test reali e differenziale

Eseguiti nell'ordine richiesto su copia isolata dei file correnti del repository,
incluse le due modifiche utente preesistenti. Dati di prova SQLite in directory
temporanee; niente test live. Runner, pin e test frozen preesistenti invariati.

| Validazione | Risultato reale |
| --- | --- |
| A.2 specifici: due moduli nuovi unittest | 35 OK, 1.780s (11 Paper + 24 Recovery). |
| Recovery completa: unittest discovery recovery/recovery_tests, top-level . | 217 OK, 48.478s. |
| Frozen OMS/Paper/Accounting/Risk/Integration, più QuoteEngine: pytest senza cache | 1.289 OK + 631 subtest, 2.70s. |
| python -B run_tests.py, senza modifiche | 2.964 test, 219.626s; 2 FAIL + 6 ERROR, gli stessi otto problemi Research baseline. Nessuna nuova regressione. |
| F02 e fault mirati dopo runner | 8 OK, 0.173s; effetti reali prima dell'interruzione e gap mutazione/registrazione. |
| Cross-check SQLite mirato dopo fault | 3 OK, 0.165s; connessione indipendente, v1/v2 e cutoff coperto contro tail. |
| Differenziale baseline/A.2 in processi separati | 4 scenari e 10 cicli: output frozen, stato Paper preesistente e record persistenti identici. |

Il differenziale confronta anche tutti i nove campi risposta, eventi ordinati,
ID e contatori, book/queue/lifecycle/quantità, decisioni quote/Risk, latch,
Accounting, store, audit, dedup e clock locale. I soli due nuovi campi privati
di evidenza sono esclusi dal fingerprint Paper, essendo aggiunte intenzionali.
Scenari: partial/cancel, full/cancel race, più ordini con trade di lati diversi,
trade diretto attraversante due prezzi. Dati canonici confrontati: 332.978 byte;
SHA-256 `426e0e63d707e2832ead1d150b74424e37dde453f74f817604ca28e7674c1b40`.
Questa prova copre quei casi; non dimostra equivalenza per ogni input possibile.

Le iniezioni F02 usano KeyboardInterrupt/BaseException dentro il vero percorso
Paper, dopo il produttore reale. I gap usano fault al generatore/registrar e
append reale seguito da interruzione. Non sono prove di persistenza dopo
terminazione del processo: process death distruggerebbe Paper e il ledger.
Mock servono per quei fault e per osservazioni pubbliche contraddittorie,
non sostituiscono Paper, OMS, Accounting, Risk o SQLite nelle fixture.

| Test e riferimento esatto | Evidenza |
| --- | --- |
| `paper_execution/paper_tests/test_execution_evidence.py:55`, `test_response_generation_order_and_original_object_identity` | FILL prima di ACK, poi CANCEL_CONFIRMED; identità oggetti e tutti i nove campi preservati. |
| `paper_execution/paper_tests/test_execution_evidence.py:85`, `test_direct_trade_and_multiple_crossed_orders_register_each_fill_once` | Trade diretto attraversa due ordini: stessa priorità prezzi, un record per fill e ID distinti. |
| `paper_execution/paper_tests/test_execution_evidence.py:97`, `test_f02_after_real_registration_before_advance_return_retains_response` | ACK/FILL/CANCEL prodotti realmente prima di KeyboardInterrupt, senza AdvanceResult restituito. |
| `paper_execution/paper_tests/test_execution_evidence.py:128`, `test_fault_between_fill_state_write_and_id_generation_is_incomplete` | Scrittura reale quantità .4 prima del fault nel generatore fill-ID: ledger vuoto e marker incompleto. |
| `paper_execution/paper_tests/test_execution_evidence.py:144`, `test_ack_and_cancel_effect_without_registration_are_incomplete` | ACK e cancel cambiano lo stato reale; fault al registrar non certifica completezza. |
| `paper_execution/paper_tests/test_execution_evidence.py:164`, `test_fault_after_append_before_marker_close_remains_conservatively_incomplete` | Append reale completato prima del fault: DTO presente, marker ancora incompleto. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:61`, `test_sufficient_complete_evidence_resolves_global_match_before_and_after_ack` | MATCH globale su evidenze complete, a 1040 senza risposta e 1070 dopo ACK. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:75`, `test_partial_full_and_cancel_race_ledgers_match_verified_history` | Partial/full fill e CANCEL_REJECTED coerenti con journal e owner; MATCH globale. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:99`, `test_session_none_or_legacy_different_labels_cannot_create_binding` | None ed etichette diverse restano UNRESOLVED; nessuna inferenza dal client-ID. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:135`, `test_confirmed_cutoff_is_covered_feedback_not_later_tail_or_local_clock` | Cutoff candidato 1040; tail 1070; clock OMS 5001: domini conservati. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:290`, `test_independent_sqlite_cross_check_preserves_all_nine_raw_response_fields` | Connessione SQLite indipendente: nove campi raw equivalenti ad AdvanceResult, ledger e report. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:150`, `test_v1_v2_cutoff_and_sqlite_records_remain_unchanged_by_inspection` | Checkpoint v1/v2 accettati; stessi record prima/dopo; cutoff verificato e MATCH. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:207`, `test_f02_real_fill_retained_without_sqlite_feedback_and_without_accounting` | Fill reale .4 conservato in Paper senza feedback SQLite né accounting; report UNRESOLVED. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:239`, `test_real_mutation_before_recording_is_explicitly_incomplete` | Effetto senza ID/DTO: completezza e cumulative UNRESOLVED, nessun fill inventato. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:303`, `test_global_fill_payload_and_ownership_conflicts_with_paper_are_rejected` | Sei contraddizioni di payload/ownership su componenti reali e osservazione pubblica alterata: RecoveryStateError. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:314`, `test_compatible_delivery_duplicates_match_one_generated_fill` | Redelivery compatibile: tre osservazioni, un fill generato e quantità unica; tail non adottata. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:122`, `test_one_cancel_observation_cannot_cover_two_generated_responses` | Secondo CANCEL_REJECTED generato realmente allo stesso cutoff: una osservazione non copre due generazioni. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:270`, `test_journal_failure_after_advance_is_not_mislabelled_as_undelivered` | F03 dopo advance riuscito: generata/non osservata, senza falsa ricevuta di mancata consegna. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:332`, `test_orphan_inventory_complete_including_terminal_with_no_adoption` | Orfano terminale enumerato, contesto assente, nessuna aggiunta a OrderStore. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:385`, `test_even_global_match_cannot_authorize_coordinator_and_preserves_owners` | MATCH/report/True/RUNNING non aprono il Gate; operazione supervisionata rifiutata senza mutazioni. |
| `recovery/recovery_tests/test_authoritative_paper_evidence.py:399`, `test_no_routing_recording_advance_journal_io_or_owner_mutation` | Trap di tutte le mutazioni, snapshot owner e SHA SQLite invariati dopo reconciliation. |

Gli otto problemi Research rimangono distinti: pin Windows 26200 contro
host 26300. Confrontati gli otto header FAIL/ERROR con la suite baseline A.1,
senza cambiare pin, escludere test o mascherare nuove regressioni.
Sei ERROR in test_mexc_book_coverage_runner: campaign_bookkeeping,
failed_trials, round_rule_insufficient, round_rule_unaligned,
repeated_deep_error e smoke; FAIL source_pins_checked_before_exchange_factory
nello stesso modulo e config_rejects_changed_source_and_hidden_snapshot_retries
in test_mexc_reconnect_lifecycle. Gli header completi sono nei log di validazione.

## File e protezioni

Set di consegna, sette file:

- paper_execution/paper_files/paper_exchange.py: unico sorgente frozen modificato,
  esattamente il diff approvato.
- paper_execution/paper_tests/test_execution_evidence.py: nuovo, 11 test.
- recovery/recovery_files/history_inspection.py: cutoff nel candidato in memoria.
- recovery/recovery_files/paper_reconciliation.py: confronti con API pubbliche.
- recovery/recovery_tests/test_paper_reconciliation.py: tutte le 30 funzioni test
  A.1 conservate; aggiornate solo aspettative intenzionalmente superate su
  inventario, payload disponibili, clock cutoff e copertura. Controlli sulle
  contraddizioni, immutabilità, no-routing e no-mutazioni conservati.
- recovery/recovery_tests/test_authoritative_paper_evidence.py: nuovo, 24 test.
- docs/RECOVERY_A2_AUTHORITATIVE_PAPER_EVIDENCE.md: questo report.

Prima del trasferimento: verifica hash dei 514 percorsi originali protetti,
410 tracked e 135 runtime con sovrapposizioni; indice Git vuoto e HEAD baseline.
Nella copia di lavoro: tutti i tracked fuori dai quattro file esistenti sopra
rimangono identici. Patch Paper identica a quella approvata; AST del reconciler
senza attributi privati. Nessuna modifica OMS, Accounting, Risk, QuoteEngine,
Discovery, Integration R1-E, DurableJournal, state_bridge, state_codec,
acceptance frozen o run_tests.py. Modifiche utente a market_universe_updated.py
e run_tests.py preservate ed escluse dal commit. Runtime e hook invariati.

Commit unico e push master autorizzati dalla specifica A.2 §8 e subordinati
all'acceptance; hook post-commit mantenuto attivo. Verifica finale del diff,
byte staged, parent baseline e SHA remoto; nessun --no-verify, commit parziale
o riscrittura della storia. Lo SHA della consegna viene riportato nella risposta
finale, evitando un riferimento circolare dentro questo stesso commit.

## Costi e limiti

Paper trattiene un riferimento per ogni risposta originale per l'intera
sessione: append ammortizzato O(1), memoria O(R). Snapshot risposte O(R),
snapshot ordini O(N log N) per ordinamento e O(N) riferimenti. Nessuna
troncatura/retention che falserebbe l'inventario o la completezza del ledger.
Reconciliation legge snapshot, audit del candidato e tail, raggruppa risposte
e riusa il registry; il report contiene i confronti e riferimenti ai DTO.
Il costo cresce con storia, ordini e risposte; non viene dichiarato costante
o garantito lineare per cardinalità arbitrarie di osservazioni compatibili.
Nessun benchmark oneroso, framework, registry nuovo, database o event bus.

Restano aperti: persistenza dello stato completo Paper, interruzioni con
marker incompleto, provenienza/sopravvivenza dell'istanza, mapping legacy di
sessione, autenticità della tail non ancora sigillata da un checkpoint,
adozione coerente degli owner e apertura operativa del Gate. L'identità di
sessione dichiarata non dimostra ownership esclusiva fra processi indipendenti.

## Requisiti per futura adozione controllata — non implementati

Servono provenienza fidata del journal/genesis/config e della stessa istanza
Paper, accesso seriale esclusivo documentato e binding esplicito di identità
senza alias inferiti. Un eventuale mapping legacy durevole richiede un nuovo
contratto autorizzato, non una modifica silenziosa degli attuali record.

L'adozione dovrà separare costruzione/verifica degli owner dalla loro
pubblicazione coerente nel runtime: OrderStore, AuditTrail, dedup,
Accounting, RiskSession/RiskLatch/baseline, ID generator e LocalTimeGuard
devono riferirsi allo stesso confine verificato. Nessuna ricreazione silenziosa
Risk o applicazione doppia dei fill. I requisiti di health e del Gate richiedono
un successivo incremento esplicito; MATCH da solo non li soddisfa.

Tail, orfani, effetti generati non osservati durevolmente e failed Paper
devono essere risolti mediante un protocollo autorizzato che preservi le prove.
I gap senza risposta non sono recuperabili inventando ID/payload; il fail-stop
attuale non può essere aggirato azzerando un flag. Lo stato completo di
simulazione e la morte del processo restano fuori dalla garanzia di A.2.

Acceptance A.2 soddisfatta nei confini sopra e con gli otto problemi baseline
esplicitamente separati. Nessun impedimento nuovo residuo alla consegna A.2;
nessuna adozione, restart o autorizzazione RUNNING viene effettuata.
