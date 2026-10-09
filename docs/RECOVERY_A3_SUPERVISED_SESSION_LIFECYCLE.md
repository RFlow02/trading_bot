# Recovery A.3 — Supervised Fresh-Session Lifecycle

Baseline `04ebb5e012dacf30acf1ab9e6216e53322509618`, master, 2026-10-09.
Paper offline, Windows locale, seriale, single-writer. Un solo incremento.

## Risultato e perimetro dell’acceptance

Il Coordinator può autorizzare una **nuova sessione Paper posseduta**, mantenendo
invariati tutti i frozen, e possiede il percorso durevole fino al checkpoint.
Non adotta HistoricalCandidate o owner esterni. Non riprende la stessa sessione
dopo crash. Nessuna dichiarazione di crash-safety, safe restart, exactly-once,
live readiness o production readiness.

La prova riguarda il percorso pubblico del Coordinator e un unico dominio
Paper configurato tramite session_root persistente. Integration/OMS/Paper
diretti restano invocabili fuori da questo confine. Non è un interlock globale
contro codice che usa API legacy o manomette attributi privati/filesystem.

## Architecture preflight: contratti reali e gap

Letti AGENTS, acceptance OMS/Paper e Risk, audit R0-B e report Recovery fino A.2.
Le istruzioni storiche nei documenti descrivono i loro incrementi; questa
specifica A.3 autorizza solo lifecycle fresh e modifiche Recovery additive.

| Fonte effettiva | Contratto riutilizzato / limite |
| --- | --- |
| `recovery/recovery_files/durable_journal.py:95` — `DurableJournal` | SQLite schema v1, DELETE/EXTRA, append confermato solo dopo COMMIT, errori storage chiudono, nessun retry; il lock della transazione non è ownership. |
| `recovery/recovery_files/state_bridge.py:110` — `record_session_genesis` | Richiede journal vuoto e OMS/audit/dedup vuoti; conserva config Risk, fee, Decimal context, owner iniziali e riferimento originale. |
| `recovery/recovery_files/state_bridge.py:254` — `begin_recovery_cycle` | Verifica genesis e storia prima del record START; rifiuta tail incompatibile senza nuovi effetti. |
| `recovery/recovery_files/prepared_batch_journal.py:51` — `make_journal_before_route` | Callback sincrono reale R1-D: batch prepared e RiskDecision confermati prima del primo route, anche batch vuoto. |
| `recovery/recovery_files/feedback_batch_journal.py:36` — `make_journal_before_apply_feedback` | Callback sincrono reale R1-E: batch restituito da advance, valori esatti e metadati causali, COMMIT prima del primo OMS apply, anche batch vuoto. |
| `recovery/recovery_files/state_bridge.py:375` — `record_state_checkpoint` | Richiede risultato completo e identità dei tre snapshot carried; verifica proiezione frozen, config/context/prefix/digest e fill consistency. A.3 usa versione 1 completa. |
| `integration/integration_files/risk_session_state.py:17` — `RiskSessionState` | Config/latch/baseline frozen; start_risk_session misura baseline originarie, validate_risk_mode richiede coppia session/control esplicita. |
| `risk/risk_files/risk_models.py:260` — `RiskLatch` | Monotono. NORMAL non può cancellare un precedente HARD_STOP; il Coordinator non crea latch né esegue drain successivo all’arresto. |
| `risk/risk_files/risk_models.py:177` — `ControlInputs` | Manual kill esplicito e validato; una conferma di controllo non costituisce autorità di apertura. |
| `integration/integration_files/risk_inputs_builder.py:62` — `build_health_inputs` | Tutte e tre le fonti health sono UNAVAILABLE(NOT_WIRED); non c’è un canale autorevole live da usare in A.3. |
| `paper_execution/paper_files/paper_exchange.py:67` — `PaperExchange` | API pubbliche A.2: identità, inventario completo, risposte originali e completezza. Memory only, nessun import/export completo di clock, queue, book. |
| `integration/integration_files/paper_closed_loop.py:34` — `PaperClosedLoopStepResult` | Restituisce decision, feedback e next_risk_session; latch carry esiste soltanto a successo. Nessuna atomicità interna OMS/Accounting. |

Gap iniziale: run_paper_step delegava senza possedere journal/hook. Ora quella
firma rimane un confine di rifiuto; il nuovo run_cycle costruisce internamente
il percorso reale con le factory R1-D/R1-E. Non c’è delega operativa alternativa.

Health autorevole live, Paper restoration completo e risoluzione delle vecchie
sessioni incerte non sono disponibili. Non sono simulati. Nel solo profilo
offline la policy PAPER_V1 documentata consente i tre NOT_WIRED RECORD_ONLY
(`docs/RISK_ENGINE_V1_SPEC.md:179`; `docs/RISK_V1_ACCEPTANCE.md:287`).
Una configurazione che li renda critici rifiuta l’inizializzazione.

## API e lifecycle

| API / fonte | Comportamento |
| --- | --- |
| `recovery/recovery_files/recovery_coordinator.py:61` — `initialize_fresh_session` | Unica inizializzazione operativa: argomenti espliciti Risk/Accounting/config/market/root, nessun owner mutabile, callback, session ID o flag fornito dal caller. |
| `recovery/recovery_files/recovery_coordinator.py:90` — `run_cycle` | Unico ciclo posseduto: market, ControlInputs, tempi espliciti, tuple eventi. ID e callback reali sono generati internamente. |
| `recovery/recovery_files/recovery_coordinator.py:117` — `halt` | HALTED prima del rilascio: verifica arresto pulito oppure quarantena e errore; nessun CANCEL aggiuntivo. |
| `recovery/recovery_files/recovery_coordinator.py:57` — `session_snapshot` | Osservazioni immutabili; JSON owner, tuple DTO frozen, tempi e ultimo checkpoint. Dopo fault sono osservazioni incerte, non restoration state. |
| `recovery/recovery_files/recovery_coordinator.py:123` — `run_paper_step` | Firma preesistente conservata: rifiuto prima di toccare owner esterni, anche con gate RUNNING; nessuna delega legacy senza journal. |
| `recovery/recovery_files/recovery_gate.py:82` — `transition_to` | Marcatori storici chiusi; RUNNING pubblico sempre rifiutato senza mutazione. INITIALIZING non è una transizione pubblica. |
| `recovery/recovery_files/recovery_gate.py:56` — `_fresh_transition` | Percorso privato legato al Coordinator: INITIALIZING → READY_BLOCKED → RUNNING solo dopo verifiche concrete; non accetta autorità caller. |
| `recovery/recovery_files/fresh_session.py:218` — `require_operational` | Lease/identità Paper, prefix ID/genesis, marker feedback, Paper.failed, latch NORMAL e policy health applicabili. |
| `recovery/recovery_files/session_ownership.py:11` — `SessionLease` | Lease byte-range Windows mantenuto per tutta la sessione e descriptor non ereditabile; verifica fstat/path prima dell’uso. |
| `recovery/recovery_files/fresh_session.py:45` — `SessionSnapshot` | DTO frozen di osservazione; nessun accesso al PaperExchange, SQLite connection, store, audit, guard o generator operativo. |

| Da | A | Condizione / effetto |
| --- | --- | --- |
| BOOT_SAFE | INITIALIZING | Solo initialize_fresh_session; resta chiuso. |
| INITIALIZING | READY_BLOCKED | Owner nuovi, health/Risk offline validati, lease OS, genesis COMMIT confermata da connessione indipendente. |
| READY_BLOCKED | RUNNING | Solo percorso privato del Coordinator che possiede quel runtime/journal/lease; nessuna conferma caller. |
| Stato non HALTED | HALTED | Stop esplicito o errore. Nessun rollback o CANCEL d’emergenza. |
| RUNNING | RUNNING | Ciclo completato e CP confermato con latch NORMAL. |
| RUNNING | HALTED | HARD_STOP carried o qualunque BaseException/uncertezza. |
| HALTED | Qualsiasi | Rifiuto senza cambiamento. Istanza terminale. |

Transizioni illegali e target non enum sono rifiutati senza mutare il Gate.
Rimane il percorso pubblico storico chiuso BOOT_SAFE → RESTORING → RECONCILING
→ READY_BLOCKED: registra fasi, non apre il Gate e non inizializza una sessione.
INITIALIZING non significa restoration. Lo stato/is_open è una vista della
fase, non un certificato live di health; ogni operazione riesamina gli owner.
La capability privata indirizza il Coordinator; da sola non prova persistenza.
Il codice locale fidato non deve invocare/manomettere i metodi privati.

## Condizioni effettive di startup

Accounting e RiskSession/ControlInputs sono espliciti, del tipo frozen e
rivalidati. Il latch deve essere NORMAL senza precedente valutazione.
La baseline deve coincidere con start_risk_session sullo stato iniziale;
equity disponibile, vincoli Quote/OMS coincidenti e config/fee/latency valide.
Una valutazione pura del Risk reale sugli owner inizialmente vuoti deve avere
azione inferiore a VETO e latch NORMAL. È un preflight, non un ciclo o un nuovo
latch carry: sessione e baseline fornite rimangono originali, nessun reset.

Dopo il lease viene verificato tutto lo storico presente nel dominio, poi
mkdir esclusivo session-UUID. Nessun retry su collisione, nessuna scrittura nei
vecchi owner. Prefix client-ID, session_id SQLite e execution_session_id Paper
sono legati al nuovo UUID. Paper costruito internamente con clock/queue nuovi,
inventario/ledger vuoti, evidenza completa e failed=False. Store, audit e dedup
nuovi e vuoti; generator alla prima sequenza, guard non inizializzato.
Journal nuovo schema v1; riferimento SESSION_GENESIS originale trattenuto e
verificato da un secondo reader SQLite prima di aprire il Gate.

Nessuna API accetta PaperExchange, store, audit, generator, guard, journal,
callback, session UUID, owner token, candidato o report come autorità fresh.
Le configurazioni frozen sono immutabili; MarketState è copiato per il ciclo.

## Ownership: prova e condizioni d’impiego

SessionLease risolve il root canonico e mantiene aperto un descriptor Windows
non ereditabile su .ownership.lock, con lock esclusivo byte-range non bloccante
`msvcrt.LK_NBLCK`, fino a stop/quarantena. Le semantiche della primitiva sono
documentate da [Python msvcrt.locking](https://docs.python.org/3/library/msvcrt.html#msvcrt.locking).
I test sono eseguiti realmente su Windows, incluso un secondo Coordinator
in un altro processo. Nessun lock SQLite è usato come prova di ownership.

Il lock precede la costruzione degli owner e rimane durante tutti i cicli.
Il runtime mutabile non viene esposto: ownership del dominio e possesso del
PaperExchange coincidono nel Coordinator che lo ha costruito. require_owned
verifica descriptor e identità fstat/path; il lock non viene volontariamente
rilasciato mentre RUNNING. Rilascio reale iniettato prima/dopo START blocca.
Morte del processo rilascia il lock OS, **non** risolve la sessione.

Contratto necessario: root locale fidato, stabile per quel dominio; accesso
seriale, nessuna cancellazione/sostituzione delle evidenze, nessun accesso
privato. Root diversi rappresentano domini Paper indipendenti; cambiare root
non è una procedura per risolvere esposizioni del precedente dominio.
Non garantisce ownership machine-wide su ogni Paper possibile, distribuita,
su network filesystem, tra chiamate multi-thread o contro un attore ostile.
Su OS diverso da Windows lo startup fallisce chiuso.

## Provenienza health, clock e Risk

Il percorso fresh dichiara un unico clock virtuale offline: MarketState.local
e decision_processed_at coincidono con Paper.current_time; feedback_processed
coincide con target_exchange. Ticker exchange non futuro, simbolo coerente,
book consumabile e reading critici valutabili sono preflight prima di START.
Le soglie numeriche stale e le regole economiche rimangono del Risk frozen.
Uno snapshot riusato con local time vecchio viene rifiutato; non vengono
aggiornati artificialmente i timestamp dei dati ricevuti dal chiamante.

stream_health, reconciliation, exchange_clock_skew restano UNAVAILABLE con
causa NOT_WIRED nel vero RiskInputs. PAPER_V1 può registrarli RECORD_ONLY;
non significa OK, GREEN o reconciliation autorevole. Config critica su queste
fonti = startup negato. Per MEXC serviranno provenienza stream e clock reali,
receipt affidabili e health wiring autorizzato; nessuna prova offline li attesta.

Ogni ciclo esegue il Risk esistente, non una copia. Baseline/config carried
rimangono originali, next_latch esatto viene conservato prima di CP. HARD_STOP
può applicare il CANCEL ordinario previsto dal ciclo frozen; poi HALTED/Q.
Non si prosegue con False per cancellare il latch né si drena dopo HALTED.

## Sequenza durevole e confine di pubblicazione

`recovery/recovery_files/fresh_session.py:227` — `execute`:

1. Gate RUNNING, lease/session binding/Paper/latch, config health e input puri.
2. ID ciclo e record interni stabili; COMMIT RECOVERY_CYCLE_STARTED prima di
   scheduling, LocalTimeGuard.accept, preparazione OMS o consumo ID.
3. Riesame ownership/operatività; installazione delle due factory reali.
4. Event scheduling validato, ciclo frozen Risk-enabled.
5. OMS prepara; callback R1-D committa OMS_PREPARED_BATCH prima del routing.
6. Paper.advance_to restituisce; callback R1-E committa PAPER_FEEDBACK_OBSERVED
   prima di qualsiasi applicazione OMS/audit/dedup/Accounting, anche batch vuoto.
7. Dopo successo: carry esatto di Accounting, dedup e next RiskSession.
8. Lease ancora posseduto, checkpoint completo v1 verificato e COMMIT.
9. Incremento completed_cycles, restituzione PaperClosedLoopStepResult;
   session_snapshot osserva gli owner carried e l’ultimo CP confermato.

Il reader indipendente nel test end-to-end osserva START prima del primo OMS,
prepared prima del primo route e feedback prima di ciascuna applicazione,
con Paper/SQLite reali. Iniezioni di errore in entrambi i confini impediscono
rispettivamente routing e applicazione, anche dopo COMMIT ambiguo.
Un risultato restituito dopo HARD_STOP è un ciclo completato con arresto;
non è permesso di eseguire un ciclo successivo.

## Crash window e quarantena

| Finestra | Stato possibile / comportamento A.3 |
| --- | --- |
| Prima di START | Nessun effetto di ciclo; input/ownership invalidi terminano l’istanza. Se owner già creati, Q. |
| START senza prepared | Nessuna prova di preparazione/route; tail conservata, Q e nessun replay/retry. |
| Prepared, routing parziale/incerto | ID/store/audit possibili effetti, Paper anche parziale; record intenti non equivale a ordine accettato. Q. |
| F02 dentro advance | Paper può avere fill, clock/queue e risposte non restituite/non registrate. Ledger incompleto non diventa risposta inventata; Q, non recuperabile qui. |
| Errore feedback journal dopo advance | Paper modificato, zero OMS/Accounting apply; invalidato, errore originale rilanciato. |
| Feedback COMMIT, prima/durante apply | Batch durevole, store/audit/dedup/Accounting volatili possono essere parziali. Nessun CP coerente; Q. |
| Errore CP dopo carry | Owner già cambiati; completed_cycles e riferimento CP non dichiarati nuovi. Q, nessun tentativo di ripetere il ciclo. |
| COMMIT ambiguo / interruzione | Record eventualmente presente ispezionabile per ID stabile. Nessun successo fittizio o retry; gate HALTED, nuova sessione negata. |
| Morte dopo CP ma prima di clean halt | Il CP non risolve queue/book/Paper non persistiti. Assenza clean_halt = unresolved anche se storia senza tail. |
| Paper.failed / ledger incomplete / ownership persa | Rifiuto prima di START oppure prima degli effetti successivi al riesame; nessuna riapertura. |
| Tail pregressa / marker o certificate corrotti | Startup negato prima di creare nuovi owner; vecchio journal preservato. |

quarantine.json è un esito esplicito (version=1, session_id, stage, reason)
scritto esclusivamente e fsyncato; Paper invalidato, journal e lease chiusi.
Niente delete, rollback artificiale, nuovi fill, reset failed o CANCEL speciale.
Gli errori originali Exception/KeyboardInterrupt/SystemExit restano gli stessi.
Se la scrittura Q/cleanup fallisce, il vecchio errore è preservato; directory
senza clean certificate resta comunque bloccata, non è dichiarata risolta.

Crash veri testati dopo tutti e cinque i COMMIT. I test preesistenti
`recovery/recovery_tests/test_durable_journal.py:400` verificano anche processo
ucciso fra INSERT e COMMIT; `test_state_bridge.py:476` i lati del CP. Non sono
prove di ogni istante macchina, power loss/hardware/filesystem o live exchange.
Un feedback durevole non dimostra accounting già applicato. Dopo un apply
parziale session_snapshot mostra gli ultimi snapshot pubblicati e gli owner
mutabili osservabili; il motivo Q ne impedisce l’uso come stato coerente.
Se un indice volatile strutturalmente incoerente non supera il validator del
codec, anche la lettura session_snapshot può rifiutare: Gate HALTED e file
evidenza restano consultabili, senza inventare uno snapshot corretto.

## Arresto pulito, successione e mancato resume

| Caso | Esito |
| --- | --- |
| A: dominio inizialmente pulito | Owner nuovi verificati + lease + genesis → fresh RUNNING. |
| B: vecchio HALTED pulito | Nuovo Coordinator, nuova identità dopo verifiche conservative di tutte le sessioni del root. |
| B: HARD_STOP, active/exposure, tail, crash, Paper.failed | Startup negato. Non esiste override, reset o procedura manuale fittizia. |
| C: stessa sessione interrotta | Nessuna API di adozione/resume; sempre fuori scope. |

`recovery/recovery_files/fresh_session.py:284` — `halt` e `recovery/recovery_files/fresh_session.py:97` — `_verify_previous`:
clean halt richiede latch NORMAL, base zero, nessun ordine OMS attivo,
EventQueue vuota e Paper sano/completo. Senza cicli: owner uguali a genesis,
nessun ledger/ordine e clock iniziale. Dopo cicli: ultimo CP completo, live
owner esattamente uguali al candidato e reconciliation A.2 MATCH. MATCH è
un controllo aggiuntivo, non l’unica autorità. Il root lease rimane posseduto.

clean_halt.json (version=1, session_id, genesis originale, last_record originale)
è scritto solo dopo HALTED e verifiche. Il nuovo startup apre SQLite read-only,
controlla schema/integrità, record estremi immutati, storia verificata senza
tail, nessun ordine non terminale, baseline/config valida e NORMAL/base zero.
Il nuovo Accounting esplicito deve conservare esattamente i saldi precedenti,
fee e configurazione Risk devono essere compatibili. Per conservatività questi
controlli valgono su **tutte** le sessioni pulite del dominio: successioni con
saldi diversi nello storico sono rifiutate, non aggregate o migrate qui.

Non si adotta il Paper vecchio. Clean certificate è evidenza locale del
Coordinator sotto lease e filesystem fidato, non un DTO accettato dal caller.
Scrittura esclusiva/file fsync; certificate mancante/parziale o journal cambiato
nega startup. Non attesta power-loss durability delle directory; non è firmato
contro manomissioni. Nessuna equivalenza con la futura risoluzione dell’exchange
reale, dove ordini/esposizioni sopravvivono al processo e servono fonti esterne.

## Test e risultati reali

| Fase (ordine della specifica) | Risultato |
| --- | --- |
| A.3 — unittest.TestCase/subTest | 29 OK, 6.000 s |
| Recovery completa A.0–A.3 | 246 OK, 48.523 s |
| Frozen OMS/Paper/Accounting/Integration/Risk/Quote | 1289 passed + 631 subtests, 1.97 s |
| python -B run_tests.py | 2993, 173.811 s; 2 FAIL + 6 ERROR Research preesistenti, nessuna nuova regressione |
| Crash/fault finale | 6 OK, 1.551 s; contiene otto confini START/intent/feedback/CP prima/dopo COMMIT |
| Cross-process ownership e crash veri | 2 OK, 2.901 s; secondo supervisor e cinque os._exit dopo COMMIT |
| SQLite reader indipendente | 3 OK, 0.168 s |

Esecuzione nella copia isolata dei byte reali del working tree, incluse le due
modifiche utente iniziali, con tempdir per journal/domain. Nessun network/live
test, pin modificato, test saltato o runner cambiato. Log integrali locali
`recovery_a3_specific.log`, `recovery_a3_recovery_suite.log`, `recovery_a3_frozen_suite.log`,
`recovery_a3_full_suite.log`, `recovery_a3_final_faults.log`, `recovery_a3_cross_process.log`,
`recovery_a3_sqlite_cross_check.log`; non inclusi nel repository.

Gli otto header FAIL/ERROR coincidono esattamente con la baseline A.2, pin
Windows 26200 contro host 26300. Elenco separato:

- `test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop`
- `test_failed_trials_retained_without_replacement_exactly_two_rounds`
- `test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator`
- `test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial`
- `test_repeated_deep_error_has_precedence_over_coverage_evidence`
- `test_smoke_runs_exactly_two_fresh_instances_not_evidence`
- `test_source_pins_checked_before_exchange_factory`
- `test_config_rejects_changed_source_and_hidden_snapshot_retries`

## Matrice acceptance / prove e limiti

| Acceptance | Test reale e riga | Prova delimitata |
| --- | --- | --- |
| 1–2 | `recovery/recovery_tests/test_supervised_session.py:101` — `test_fresh_owned_graph_genesis_and_immutable_boundary` | Owner nuovi e genesis osservabile da connessione SQLite indipendente prima dei cicli. |
| 3 | `recovery/recovery_tests/test_supervised_session.py:164` — `test_second_actual_supervisor_refused_without_creating_second_session` | Secondo Coordinator reale rifiutato nello stesso processo; niente nuova directory o genesis. |
| 3,18 | `recovery/recovery_tests/test_supervised_session.py:609` — `test_lifetime_os_lease_actual_second_process_then_release` | Processo separato rifiuta sia lease sia Coordinator mentre attivo; acquisizione e nuova sessione dopo clean halt. |
| 4–5 | `recovery/recovery_tests/test_supervised_session.py:204` — `test_paper_wrong_identity_nonempty_failed_or_incomplete_refused` | Paper reale alterato via fault: session mismatch, ordine, ledger, failed, incomplete, clock/queue. |
| 4,20–21 | `recovery/recovery_tests/test_supervised_session.py:380` — `test_uuid_collision_refuses_without_touching_previous_session_evidence` | UUID riusato: mkdir esclusivo rifiuta senza scrivere quarantena nel vecchio owner. |
| 6 | `recovery/recovery_tests/test_supervised_session.py:174` — `test_initial_risk_baseline_latch_and_missing_critical_health_refused` | Baseline errate, latch non fresco, kill iniziale, Risk assente, health critica NOT_WIRED rifiutati. |
| 7 | `recovery/recovery_tests/test_supervised_session.py:233` — `test_unusable_domain_or_journal_never_opens_gate` | Root/file non utilizzabile e journal storage failure lasciano gate HALTED. |
| 8–11,14 | `recovery/recovery_tests/test_supervised_session.py:265` — `test_start_intent_feedback_and_checkpoint_actual_independent_commits` | Primo route e ogni OMS apply verificano SQLite indipendente; entrambe factory reali installate; CP dopo tre identity carry. |
| 12–14 | `recovery/recovery_tests/test_supervised_session.py:313` — `test_partial_fill_carry_no_duplicate_accounting_then_latched_cancel_halts` | PLACE/fill prima ACK, Accounting .4, carry, CANCEL normale, latch hard-stop conservato, baseline fissa. |
| 13–14 | `recovery/recovery_tests/test_supervised_session.py:392` — `test_hard_stop_active_order_uses_existing_cancel_then_terminal_quarantine` | Solo CANCEL frozen nel ciclo con kill; checkpoint carried, HALTED senza drain o reset. |
| 14,20 | `recovery/recovery_tests/test_supervised_session.py:333` — `test_empty_cycles_commit_feedback_and_clean_halt_allows_distinct_new_session` | Due batch vuoti durevoli; clock carried; clean halt e nuova identità dopo verifiche. |
| 15 | `recovery/recovery_tests/test_supervised_session.py:481` — `test_fault_before_and_after_each_real_commit_boundary_no_retry_original_error` | Otto fault: prima/dopo COMMIT START, intenti, feedback e checkpoint; errore originale, zero retry e nuova sessione negata. |
| 15 | `recovery/recovery_tests/test_supervised_session.py:463` — `test_real_sqlite_writer_lock_start_failure_consumes_no_ids_or_cycle_effects` | Lock writer SQLite reale impedisce START: nessun ID, store/audit/clock/queue modificato; Paper invalidato come esito fail-stop. |
| 15 | `recovery/recovery_tests/test_supervised_session.py:246` — `test_initial_genesis_commit_ambiguity_is_quarantined_without_retry` | GENESIS realmente committata poi SystemExit: record esiste ma non viene dichiarato startup riuscito. |
| 15,20 | `recovery/recovery_tests/test_supervised_session.py:653` — `test_real_process_death_each_commit_preserves_tail_denies_same_or_fresh_resume` | Cinque processi terminati con os._exit(73) dopo COMMIT, incluso CP finale; lease OS rilasciato, sessione irrisolta e nessun resume. |
| 16 | `recovery/recovery_tests/test_supervised_session.py:545` — `test_f02_real_paper_fill_mutation_before_response_registration_quarantines` | Quantità reale .4 scritta dentro advance, nessun fill ledger/feedback e zero Accounting; marker incompleto e Q. |
| 17–18 | `recovery/recovery_tests/test_supervised_session.py:565` — `test_failed_paper_or_released_real_lease_denies_before_start` | Paper.failed e descriptor realmente chiuso: zero START/effetti, HALTED. |
| 18 | `recovery/recovery_tests/test_supervised_session.py:419` — `test_actual_lease_loss_after_start_commit_denies_before_scheduling_and_oms` | Rilascio reale subito dopo START: rifiuto prima di event scheduling/preparazione. |
| 19 | `recovery/recovery_tests/test_supervised_session.py:370` — `test_halted_instance_cannot_reinitialize_or_be_reconstructed` | Transizioni, __init__, halt, ciclo e inizializzazione rifiutati su istanza terminale. |
| 20 | `recovery/recovery_tests/test_supervised_session.py:436` — `test_clean_halt_denies_active_exposure_and_new_session` | Ordine aperto: halt non certifica pulizia; preserva journal e rifiuta nuova sessione. |
| 20 | `recovery/recovery_tests/test_supervised_session.py:446` — `test_clean_succession_preserves_balances_configuration_and_immutable_history` | Accounting/fee/Risk alterati o tail append dopo clean halt rifiutati; nessuna adozione. |
| 21 | `recovery/recovery_tests/test_supervised_session.py:352` — `test_no_client_id_reuse_across_successive_clean_sessions` | VETO Risk numerico → CANCEL → clean halt; due sessioni reali generano suffisso 1 con prefix distinti. |
| 22 | `recovery/recovery_tests/test_supervised_session.py:403` — `test_duplicate_delivered_fill_reuses_real_oms_dedup_without_second_accounting` | Redelivery compatibile fault-injected in AdvanceResult reale; tre applicazioni, un solo fill contabile .4, dedup frozen. |
| 23–24 | `recovery/recovery_tests/test_supervised_session.py:122` — `test_default_deny_and_no_boolean_dto_or_callback_authority` | Gate default-deny, flags/DTO/hooks non accettati; nessun frozen loop raggiunto prima dell’autorità posseduta. |
| 23–24 | `recovery/recovery_tests/test_supervised_session.py:149` — `test_external_owner_signature_stays_refusal_even_while_running` | API vecchia non permette percorso senza callback; owner esterni invariati. |
| Health | `recovery/recovery_tests/test_supervised_session.py:194` — `test_health_not_wired_is_retained_not_fabricated_green` | Valori originali UNAVAILABLE e causa NOT_WIRED nel Risk effettivo; nessun GREEN. |
| Health | `recovery/recovery_tests/test_supervised_session.py:581` — `test_stale_clock_or_unavailable_critical_market_denies_without_start` | Tempi incoerenti, receipt critico assente, book invalido, ControlInputs assente, eventi malformati: nessun START. |
| Partial apply | `recovery/recovery_tests/test_supervised_session.py:522` — `test_feedback_confirmed_then_partial_oms_application_never_accepted_as_coherent` | Fill applicato in store, Accounting temporaneo non pubblicato, ACK non applicato: feedback durevole, nessun CP. |
| 25 | `recovery/recovery_tests/test_supervised_session.py:141` — `test_closed_phase_history_cannot_initialize_fresh_or_adopt_candidates` | Phases storiche chiuse non possono inizializzare fresh; compatibilità A.0–A.2 nella suite Recovery completa. |

Le iniezioni alterano soltanto confini reali/observations e non sostituiscono
Paper, SQLite, OMS, Risk o Accounting con implementazioni permissive. Il test
duplica la consegna di un fill reale per esercitare dedup esistente, non crea
un secondo algoritmo. La consistenza globale payload/ownership continua a
essere validata da state bridge/A.1/A.2; incompatibilità non autorizzano resume
o un nuovo accounting. Atomicità interna degli owner e exactly-once restano
non dimostrate; anche un errore CP successivo agli effetti deve arrestare.

## File, diff audit e complessità

Aggiunti fresh_session.py, session_ownership.py, test_supervised_session.py e
questo report. Modificati solo recovery_coordinator.py e recovery_gate.py.
Nessun altro codice Recovery precedente, DurableJournal, factory R1-D/R1-E,
state bridge, history inspection o reconciler modificato. Nessun frozen,
Discovery Gate, QuoteEngine, formula, strategia, config pin o run_tests modificato.

| File sorgente / test | Righe finali |
| --- | --- |
| `recovery/recovery_files/recovery_coordinator.py` | 156 |
| `recovery/recovery_files/recovery_gate.py` | 109 |
| `recovery/recovery_files/fresh_session.py` | 336 |
| `recovery/recovery_files/session_ownership.py` | 68 |
| `recovery/recovery_tests/test_supervised_session.py` | 690 |

Una classe privata di owner graph, un lease OS, un DTO di osservazione: nessun
framework, registry, ORM, event bus, dipendenza nuova o process manager.
La programmazione dei tre tipi di market event usa EventQueue pubblico e il
validator simulation esistente; nessuna copia degli algoritmi frozen.

SQLite schema v1 invariato: GENESIS + quattro record per ciclo. UUID identifica
sessione; cycle index identifica START/intent/feedback/CP, senza retry. CP v1
conserva tutti gli owner logici e audit; cresce con la storia, con il costo di
validazione ereditato dal bridge. Il certificate conserva riferimenti completi
genesis/ultimo record (duplica quel payload); Q è piccolo. Nessun benchmark
o ottimizzazione nuova; policy v2/performance già disponibili non cambiano.

Diff delimitato ai sei file; controllo hash su 517 percorsi protetti (413
tracked e runtime, sovrapposizioni incluse). Preservati byte delle modifiche
utente `pair_selection/selector_files/market_universe_updated.py` e `run_tests.py`,
135 file runtime, hook post-commit SHA256
`633278B81BF0B3F6B088BCA53333CD82656D58F85ED6A00D8B5B1004AF40D5B7`.
Staging esclusivo dei sei file, git diff --check e byte staged verificati
prima dell’unico commit. Hook attivo/invariato, nessun --no-verify.

## Gap residui e dipendenze

Acceptance A.3 soddisfatta per fresh offline supervisionato alle condizioni
esplicite sopra. Restano aperti: same-session resume, restoration Paper completa,
F02 non registrato durevolmente, risoluzione automatica tail/quarantena,
session succession con esposizioni/saldi storici diversi o HARD_STOP,
ownership live exchange/multi-writer e protezione globale delle API legacy,
health/clock/provenienza MEXC, atomicità locale degli owner ed exactly-once.
Un’estensione a fonti health live o ad adoption/ripresa richiede nuova specifica
e autorizzazione frozen se necessaria; nessuna capacità è simulata in A.3.
