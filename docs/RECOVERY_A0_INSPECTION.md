# Recovery A.0 — Historical Candidate & Unresolved Tail Inspection

Baseline `ab0138adcf7e12904609a4c667d295dd73b5d9a7`, `master`, 2026-10-09.
Perimetro: Recovery, Paper offline, seriale, single-writer. La specifica A.0
è la richiesta corrente; acceptance e report storici sono riferimenti, non
autorizzazioni a modificare frozen, R1-D/E, Gate o formati persistenti.

## Risultato e architecture preflight

Nuova API di ispezione: candidato dell'ultimo checkpoint verificato e tail
successiva conservata integralmente, senza incorporarla negli owner e senza
autorizzazione operativa. `restore_owners()` conserva firma, corpo e rifiuto
delle tail. Il corpo di tutte le altre funzioni/classi esistenti del bridge
è identico alla baseline, verificato tramite AST.

Scelta minima: estensione privata `_history(..., allow_incomplete=False)` e
un modulo inspector. Il default resta false; writer e restore non passano
questa opzione. L'inspector continua tutte le verifiche di `_history` e
disattiva soltanto il rifiuto finale della tail incompleta. Non crea una
seconda macchina OMS, un simulatore Paper, un database o un nuovo protocollo.

Due limiti della specifica richiedono una lettura basata sulle evidenze:

1. **T04 non è deducibile dal journal.** L'incertezza dell'ACK è conoscenza
   del caller, non un evento persistito. Il risultato riflette i record
   effettivamente visibili alla riapertura: T00 se il checkpoint c'è,
   T03/T02/T01/T05 secondo i record presenti se manca. Nessun flag o evento
   fittizio trasforma un esito incerto in confermato; T04 rimane un elemento
   del catalogo, non un valore restituito automaticamente da questa API.
2. **La tail R1-D/E non ha checksum autonomi.** Strutture corrotte, correlazioni
   incoerenti, identità fill incompatibili e alterazioni del prefisso coperto
   sono rifiutate. Una modifica semanticamente valida di un record non ancora
   coperto da checkpoint, che non contraddica altri dati disponibili, non è
   rilevabile dal formato attuale. Il test con reason modificato in un fill
   della tail dimostra il limite: dato esposto come evidenza, mai applicato al
   candidato o dichiarato verità Paper. La garanzia letterale di rilevare
   **qualsiasi** alterazione della tail resta aperta; non viene dichiarata
   soddisfatta né introdotta cambiando silenziosamente R1-D/E.

## API e strutture

`recovery/recovery_files/history_inspection.py:133`:

```python
inspect_recovery_history(journal_path, verified_config, *, verified_genesis) -> RecoveryInspection
```

Unica entry point. Config è il RiskConfig verificato del caller; genesis è
il JournalRecord originale conservato fuori dal database da una fonte fidata.
Non ricavare automaticamente la fiducia dal primo record del file stesso.

| Campo RecoveryInspection | Contratto |
| --- | --- |
| candidate | RestoredOwners isolati del checkpoint più recente, oppure None. Nessun owner Paper. |
| checkpoint_id | ID del checkpoint verificato, None quando assente. |
| covered_sequence | Sequenza immediatamente precedente al checkpoint, None quando assente. |
| tail_records | Tuple di JournalRecord originali dopo il checkpoint; senza checkpoint, record dopo genesis. Nessuna trasformazione del JSON o perdita di ordine/metadati. |
| tail_status | Catalogo T00–T05, con le condizioni osservabili riportate sotto. |
| unresolved_evidence | Tuple vuota o un UnresolvedCycleEvidence, perché il protocollo esistente ammette al massimo un ciclo incompleto finale. |

`RecoveryInspection`, `UnresolvedCycleEvidence` e JournalRecord sono frozen;
PreparedCommand, ExecutionCommand, OrderState ed ExecutionResponse sono DTO
frozen. Gli owner interni al candidato, ad esempio OrderStore/AuditTrail/
generator/guard, mantengono i contratti mutable esistenti e sono **nuovi**:
modificare un candidato non modifica runtime originali o risultati successivi.
Nessun campo safe_to_run, authorized o equivalente.

UnresolvedCycleEvidence contiene:

- stage effettivo T01/T02/T03, anche quando lo stato generale è T05;
- cycle_id, intent_record_id e feedback_record_id dichiarati da START;
- decision_processed_at_ms e feedback_processed_at_ms dichiarati da START;
- tuple dei PLACE/CANCEL preparati come DTO frozen completi, senza prepararli;
- tuple delle risposte osservate, con tutti i nove campi e numeri esatti;
- final_time_ms soltanto se un feedback lo registra.

I batch ID presenti nel marker non attestano che i batch siano stati confermati.
I DTO mantengono client/exchange ID, tipo comando/risposta, fill ID/quantity/
price/reason e timestamp originali. Correlation ID, sequence, record ID,
risk decision completa e causal metadata degli eventi restano nei tail_records
immutabili. Non si ricostruiscono payload di mercato non registrati.
L'ultimo checkpoint precedente è identificato dai campi dell'envelope.
Il ciclo del feedback è quello **osservatore**, non automaticamente l'origine
di ogni risposta: il test principale osserva nel ciclo 1 il fill dell'ordine
preparato nel ciclo 0 e conserva entrambi i riferimenti disponibili.

## Classificazioni e finestre di crash

| Stato | Evidenza richiesta / significato | Candidato e incertezza |
| --- | --- | --- |
| T00 COMPLETE_HISTORY | Fine con checkpoint valido, tail vuota. | Candidato storico; non prova lo stato corrente Paper né assenza di eventi pending. |
| T01 CYCLE_STARTED | START, nessun prepared batch visibile. | Ultimo candidato se presente; non presume assenza di effetti o preparazioni volatile. |
| T02 INTENT_PREPARED | START + prepared batch, nessun feedback visibile. | Routing non attestato; può essere assente, completo o parziale. F02 con fill non restituiti resta possibile. |
| T03 FEEDBACK_OBSERVED | START + prepared + feedback durevole, manca checkpoint. | Risposte osservate; applicazione OMS/Accounting e carry completo non attestati. Nessuna applicazione alla candidate. |
| T04 COMMIT_AMBIGUOUS | Condizione esterna del caller, non deducibile dalle righe. | Riapertura e verifica degli ID effettivi producono uno degli altri stati. Nessun retry. |
| T05 NO_COMPLETE_CHECKPOINT | Genesis verificata, nessun checkpoint completo. | candidate/checkpoint/coverage=None. Genesis-only: tail vuota; primo ciclo incompleto: tail ed evidence.stage conservati. |

T05 ha priorità quando manca il checkpoint, senza perdere il punto di
interruzione T01/T02/T03 in evidence.stage. Genesis-only non viene convertita
in un falso runtime operativo: `_restore_state` attestava un ciclo completato,
non un bootstrap/restart. La genesis verificata già fornita dal caller rimane
il contesto disponibile; nessuna sessione/latch/Accounting nuova di default.

F02 reale: un fault dopo `_process_event` modifica il PaperOrder con fill 0.4,
invalida Paper e non restituisce feedback. Inspection restituisce T02, candidato
antecedente e nessuna risposta osservata, senza affermare che il fill non esista.
È indistinguibile da altre interruzioni prima di un feedback confermato.

COMMIT checkpoint reale con ACK perso: l'append solleva JournalStorageError,
ma alla riapertura il checkpoint visibile produce T00 e il nuovo candidato.
COMMIT negato tramite authorizer SQLite: nessuna riga checkpoint, T03 e il
candidato precedente; restore continua a rifiutare. L'inspector non inventa
un record T04 e non opera retry. Controllo ID con connessione SQLite indipendente.

## Validazione e invarianti

1. Connessione SQLite `mode=ro`, transazione di lettura, nessuna creazione del
   file, append, COMMIT di scrittura o modifica journal_mode. Usa il controllo
   schema/integrity/record già esistente in DurableJournal._read_checked.
2. Un passaggio R1-F.1 verifica genesis esterna/configurazione, sequenze
   contigue, sessione, ciclo/correlazioni, tempi locali, progressione Risk,
   versioni v1/v2, digest/coperture/config e manifest di **ogni** checkpoint.
   I delta v2 vengono concatenati e solo l'ultimo candidato viene espanso.
3. Le evidenze di esecuzione sono controllate anche nella tail: envelope
   esatto, versioni non booleane, round-trip dei DTO reali, aggiornamento del
   prepared coerente col ciclo, risposta entro final_time, priorità e ordine
   causale degli eventi registrati. I final_time_ms dei feedback osservati
   non regrediscono nel dominio del clock Paper, anche nei batch vuoti.
   Record ID dichiarati da START distinti
   e mai usati precedentemente. Nessun generatore/OMS viene usato per la tail.
4. `_fill_registry` esistente verifica tutti i fill osservati, compresa tail:
   stessa identità/ownership/payload, escluso il solo tempo di osservazione.
   Nessuna seconda dedup. Duplicati identici restano evidenze; payload
   incompatibili falliscono prima della restituzione del candidato.
5. `_restore_state` esistente proietta soltanto la storia coperta dall'ultimo
   checkpoint su owner nuovi e verifica snapshot v1 o witness completo v2:
   OrderStore/indici, AuditTrail completo, Accounting/cost basis, dedup/registro
   fill, RiskSession/latch/baseline, ID generator e LocalTimeGuard.
6. I record della tail non vengono passati alla proiezione. Nessun fill della
   tail viene applicato; il ripristino **storico del prefisso** usa normalmente
   le primitive frozen su owner isolati, come già in R1-F.

Non si riproietta ogni checkpoint da zero: i checkpoint precedenti ricevono
le verifiche di integrità/copertura/manifest R1-F.1 e l'intero prefisso dell'ultimo
è proiettato una sola volta. SHA-256 non autentica un attaccante che riscriva
storia e tutti i digest; nessuna nuova garanzia crittografica viene dichiarata.

Record sconosciuto, gap, sessione estranea, schema/versione non compatibile,
JSON non canonico, checkpoint/hash/delta alterato o incoerenza DTO/fill causano
un errore esplicito. Nessun fallback che ignori la prova corrotta. Errori storage
usano JournalStorageError, formato DB JournalIntegrityError/CompatibilityError,
coerenza RecoveryStateError; un file assente non viene creato.
Un fill di client sconosciuto con identità non contraddittoria può essere
evidenza valida di un errore post-advance: viene conservato senza adoption,
applicazione o modifica al candidato. Servirà una policy di reconciliation.

## Test e risultati reali

22 test unittest.TestCase nuovi, con subTest, SQLite reale e componenti reali.
Mock/fault injection limitati ai confini: interrompono dopo effetti native,
simulano response conflittuali o fanno fallire routing/append inattesi.
Non sostituiscono OMS, Risk, Accounting, Paper o persistenza.

| Prova | Evidenza nel test_history_inspection.py |
| --- | --- |
| Storia completa v1 e v2 | test_complete_v1_and_v2_equal_original_restore_with_no_tail |
| START/PREPARED/FEEDBACK, v1/v2 | test_each_tail_stage_retains_exact_records_and_does_not_affect_candidate |
| Caso principale | test_main_historical_candidate_uncertain_tail_and_closed_gate_coexist: candidato con base/dedup 0, tail con fill 0.4 e ACK, gate chiuso e zero applicazioni tail. |
| PLACE/CANCEL e metadata | test_prepared_place_and_cancel_evidence_preserve_exact_terms_and_ids |
| F02 effetti senza risposte | test_f02_real_effects_without_returned_feedback_are_not_claimed_absent |
| COMMIT negato / ACK perso | test_checkpoint_commit_denial_and_lost_ack_resolve_only_visible_records |
| Genesis-only e primo ciclo incompleto | test_genesis_only_and_all_first_cycle_tails_never_create_a_candidate |
| Record corrotto/straniero/gap/schema | test_corrupt_or_foreign_tail_never_falls_back_to_valid_checkpoint |
| Checkpoint precedenti / delta | test_all_checkpoint_digests_and_audit_deltas_are_checked_before_return |
| Schema/DTO/versione/timing tail | test_malformed_tail_payloads_and_versions_are_rejected |
| Clock Paper, feedback vuoto | test_empty_feedback_cannot_regress_the_previously_observed_paper_clock |
| Fill globali incompatibili / identici | test_global_fill_conflicts_in_tail_are_rejected_without_application e test_compatible_duplicate_fill_remains_unapplied_tail_evidence |
| Orfano non adottato | test_unknown_client_response_is_retained_as_evidence_without_adoption |
| Cross-process, owner originali distrutti | test_candidate_equivalence_with_tail_cross_process_after_owner_destruction |
| No mutazioni/routing/append/retry | test_no_routing_append_retry_or_original_owner_mutation_on_any_outcome |
| Config/genesis/file assente | test_config_genesis_and_missing_database_are_rejected_without_creation |
| Una scansione / read-only / prefisso | test_inspection_uses_one_streaming_scan_one_prefix_projection_and_read_only_sqlite |
| ID dichiarati | test_start_declared_ids_cannot_reuse_a_previous_record_or_each_other |
| Decimali/baseline/counter >2^53 | test_exact_numbers_original_baselines_and_large_counter_survive_inspection |
| Limite esplicito tail non sealed | test_unsealed_semantically_valid_change_is_not_claimed_authentic_or_applied |

I test su ogni tail verificano anche l'errore RecoveryIncompleteError di
restore_owners. Il caso cross-process confronta tutti gli owner del candidato,
tail JSON integrale, checkpoint ID e classificazione; trappole su submit_place,
submit_cancel, advance_to e route. Snapshot di tutti i campi runtime originali
e byte del file SQLite invariati; envelope/evidence frozen e owner isolati.
RUNNING continua a essere irraggiungibile e la call supervisionata resta negata.

Validazione nell'ordine richiesto, su copia isolata degli stessi byte di lavoro:

| Esecuzione | Risultato |
| --- | --- |
| Tutti Recovery, unittest discovery | 144 OK, 23.918 s. |
| Frozen OMS/Paper/Accounting/Risk/Integration | 1,139 test + 624 subtest OK, 2.71 s. |
| `python -B run_tests.py`, invariato | 2,880 test, 232.987 s, 2 FAIL + 6 ERROR preesistenti. |
| Cross-process e fault injection dopo il runner | 22 OK, 8.670 s. |

Le otto intestazioni ERROR/FAIL coincidono esattamente con il log R1-F.1:
pin Windows 26200 contro host 26300. Nessun nuovo errore, pin cambiato,
test escluso o skip. Il runner generale **non è verde**.

- `ERROR: unittest.case.FunctionTestCase (test_campaign_bookkeeping_frozen_stagger_fresh_instances_and_round_one_stop)`
- `ERROR: unittest.case.FunctionTestCase (test_failed_trials_retained_without_replacement_exactly_two_rounds)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_rejects_insufficient_clean_and_empty_closure_denominator)`
- `ERROR: unittest.case.FunctionTestCase (test_round_rule_does_not_hide_correctness_in_unaligned_clean_input_trial)`
- `ERROR: unittest.case.FunctionTestCase (test_repeated_deep_error_has_precedence_over_coverage_evidence)`
- `ERROR: unittest.case.FunctionTestCase (test_smoke_runs_exactly_two_fresh_instances_not_evidence)`
- `FAIL: unittest.case.FunctionTestCase (test_source_pins_checked_before_exchange_factory)`
- `FAIL: unittest.case.FunctionTestCase (test_config_rejects_changed_source_and_hidden_snapshot_retries)`

I primi sette in research/research_tests/test_mexc_book_coverage_runner.py,
l'ultimo in research/research_tests/test_mexc_reconnect_lifecycle.py.

## Performance limitata allo scopo A.0

40 cicli reali v2 con audit WAIT/NOOP, cambio prezzi, fill e hard stop; copia
del prefisso completo, poi un ciclo senza checkpoint nel secondo file.
Tre riaperture sequenziali per API nello stesso processo, stesso prefisso;
mediana wall time, cache OS non forzata. È un probe informativo, non il benchmark
estensivo R1-F.1 né un requisito temporale di correttezza. Nessun 320/1000.
Misure del test cross-process/fault dopo il runner standard.

| Operazione | Mediana ms | Rapporto / restore | Tre misure ms |
| --- | ---: | ---: | --- |
| Restore prefisso completo | 57.6062 | 1.000× | 57.6062, 59.1659, 57.5183 |
| Inspection stessa storia completa | 40.3241 | 0.700× | 40.3241, 42.233, 39.8879 |
| Inspection prefisso + tail di un ciclo | 42.1547 | 0.732× | 44.0067, 38.079, 42.1547 |

Ambiente verificato: Windows 11 build 26300, Python 3.14.7, SQLite 3.50.4,
Ryzen 7 7800X3D, 8 core / 16 processori logici. Una lettura checked, una
history streaming con hash incrementale, una proiezione del prefisso;
il restore esistente riapre con tre letture checked. Ulteriori passate lineari
validano schema/DTO/identità della tail e dei batch; nessuna scansione annidata
dei digest né copia di tutti gli audit precedenti. Costo osservato non
sproporzionato; le ricerche audit frozen restano quelle preesistenti e non
si promette una complessità lineare universale.

## File, protezione e requisiti A.1

- Modificato `recovery/recovery_files/state_bridge.py`: tre linee aggiunte,
  due rimosse; sola firma/condizione privata _history, tutti i caller invariati.
- Aggiunto `recovery/recovery_files/history_inspection.py`: API e DTO/evidenze.
- Aggiunto `recovery/recovery_tests/test_history_inspection.py`: 22 test.
- Aggiunto `docs/RECOVERY_A0_INSPECTION.md`: questo report.

Nessuna modifica a DurableJournal, state_codec, R1-D/E, schema/record persistenti,
checkpoint per ciclo, Coordinator/Gate, OMS, Paper, Accounting, Risk, strategie,
QuoteEngine, Discovery Gate o runner. Nessuna dipendenza o framework nuovo.
Verificati hash di 400 tracked e 135 runtime, 504 path distinti considerando
sovrapposizioni; unico tracked autorizzato diverso è il bridge consegnato.
market_universe_updated.py e run_tests.py preesistenti preservati byte per byte.
Hook post-commit invariato. HEAD/index restano ab0138a/vuoto; nessun commit/push.

Restano per A.1:

- Fonte Paper autorevole per routing/fill/ordini/eventi non restituiti in F02,
  con ownership e identità verificabili: assenza di feedback non prova assenza
  di fill, completezza del journal non prova stato Paper corrente.
- Reconciliation dei PLACE/CANCEL e dei fill osservati, degli orfani e degli
  ID incompatibili; nessun retry/cancel/applicazione automatico introdotto qui.
- Prova di completamento/applicazione della tail e carry coerente, gestione
  di commit ambiguo con ID stabili; non basta il solo record di feedback.
- Se si pretende rilevare ogni alterazione semanticamente valida della tail,
  serve un nuovo confine di integrità/provenienza autorizzato; gli attuali
  record non permettono quella certificazione. Nessuna modifica frozen è
  stata necessaria o proposta come già autorizzata.
- Persistenza/provenienza fidata della genesis, ownership esclusiva effettiva,
  policy di recovery e fonte health/reconciliation verso Risk; no safe restart,
  exactly-once o autorizzazione RUNNING da questo incremento.

Il confine verificato è **candidato storico coerente + tail strutturalmente
validata e completa + nessuna autorità operativa**. La certificazione più forte
di integrità di qualsiasi modifica della tail è esplicitamente non raggiunta.
