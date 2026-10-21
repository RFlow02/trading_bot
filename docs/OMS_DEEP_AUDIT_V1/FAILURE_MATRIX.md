# Evidenze di test e matrice dei guasti

## Esecuzione comune

Baseline pulita `9dcc77d3777784d240b1c481b1817c9f5c64120f`; Python 3.14.7, SQLite 3.54.0, CCXT 4.5.78. Comando effettivo `python -B -s -m tools.run_suite FULL --jobs 8 --output DIR_ESTERNA`, dalla copia OMS. È **un'unica suite completa condivisa** fra i due audit, non due esecuzioni indipendenti. [FULL_RUN](evidence/FULL_RUN.json), [console](evidence/full_suite_console.log), [report con tutte le identità](evidence/SUITE_REPORT.json).

Risultato: **4.386 ok, 3 skip, 0 failure/fixture error/identity problem**, 255 moduli, 292,41 s. I tre skip ereditati sono:

- `recovery.recovery_tests.test_g2_bounded_checkpoint.V3IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay`
- `recovery.recovery_tests.test_long_run_bounded_v4.V4IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay`
- `recovery.recovery_tests.test_long_run_bounded_v4.V4TrialDiagnosticsTests.test_v3_rows_equal_v2_rows_except_the_declared_state_commitment`

Nessun test modificato per ottenere il risultato. Nessuna percentuale coverage: strumento non installato, nessuna branch coverage misurata. I 3 skip restano limiti, non PASS.

I motivi registrati sono, rispettivamente: API di accelerazione V2 coperta separatamente da V3MutationTests; API V2 coperta separatamente da TwinDifferentialTests V4; diagnostics V2 intenzionalmente rifiutata su sessioni V4. Questo spiega gli skip senza sostituirli con copertura equivalente presunta. [Dettaglio raw dei fault test e skip](evidence/NATIVE_FAULT_TEST_DETAILS.json).

L'ambiente dei subprocess è una allowlist di variabili di sistema, senza variabili di credenziali del caller. Audit hook blocca connessioni esterne, DNS e sendto e permette solo socket loopback di supporto asyncio Windows. I figli `-E` ignorano PYTHONPATH e quindi questo hook: limite esplicito della guardia, non prova di isolamento di rete del sistema operativo. I test selezionati sono offline e i test live non sono stati attivati. Nessun file credenziali è stato letto per l'audit.

## Sonde nuove

[oms_probe.py](evidence/oms_probe.py) invoca le API native con FakeVenue in RAM, nessuna firma o socket. [Risultato](evidence/oms_probe.json). Il driver [run_diagnostics.py](evidence/run_diagnostics.py) esegue sia sonde OMS sia QE con PYTHONHASHSEED 0 e 12345: output JSON identico byte per byte per ciascuna sonda, [hash e log](evidence/determinism/determinism.json). Non è una prova di determinismo di ogni percorso del repository o di Python su altri sistemi.

Il fake venue assegna oid, conserva termini e stato remoto, rende idempotente il retry con stesso client ID/termini e rigetta conflitti. Gli scenari di restart vuoto e snapshot incompleto mostrano requisiti mancanti, non implementano un adapter né un recovery operativo. La sua semplificazione non prova exactly-once su una rete distribuita.

| Guasto richiesto | Esecuzione / evidenza | Esito osservato e limite |
| --- | --- | --- |
| Disconnect prima send | Nuovo `before_send` | Remoto vuoto, locale pending; nessun duplicate, riserva 100 mantenuta |
| Disconnect dopo send / ACK perso | Nuovo `lost_ack` | Remoto OPEN, stesso pending locale; ri-ciclo non duplica, ma non riconcilia |
| Timeout ambiguo | Confronto due righe precedenti | Silenzio indistinguibile; cancel-all aspetta oid; manca protocollo live |
| Cancel eseguito, risposta persa | `cancel_ack_lost`, 10 cicli | Remoto CANCELLED, locale pending cancel, zero nuovi cancel, riserva non rilasciata |
| Fill prima ACK, ACK tardivo | `fill_before_ack_and_duplicate` + test adapter nativo | PARTIAL 0.25; late ACK stesso oid no-op; residuo riservato 75 |
| Fill duplicato | Stessa sonda | Una applicazione, applied_fill=None sulle ripetizioni; payload incompatibile core O10 |
| Reorder cancel/fill | `fill_then_cancel_ack`, `cancel_ack_then_fill` | CANCELLED con filled=0.4 in entrambi, nessuna riapertura |
| Full fill vince cancel | Test nativo `test_full_fill_during_pending_cancel_is_answered_cancel_rejected_once` | Esito terminale senza falso cancel-fill; PASS nella suite |
| Reject duplicato | `duplicate_reject` | Eccezione O02; non trasformata in un PASS di idempotenza |
| Vecchio cancel reject dopo nuovo tentativo | `stale_cancel_rejection` | Pending liberato, nuovo CANCEL O03 |
| Crash prima commit | Native `test_process_killed_after_insert_before_commit_has_no_confirmed_record` e WAL kill matrix | Nessun record non committato promosso a confermato; PASS |
| Crash dopo commit, prima primo route | Native `test_process_killed_after_commit_before_first_route_preserves_complete_intent` | Intento recuperabile; nessuna presunzione di invio; PASS |
| COMMIT riuscito, risposta locale persa | Native WAL `test_commit_succeeded_but_response_lost_is_never_assumed_absent` | Riapertura vede record, duplicate record_id rifiutato; PASS |
| SQLite pieno / readonly | Native `test_real_sqlite_full_and_readonly_fail_closed` | PRAGMA max_page_count / query_only su DB temporaneo, chiusura instance e prefisso preservato; PASS; nessun disco utente riempito |
| Errore journal prima route | Native `test_real_journal_storage_failure_prevents_every_route_and_feedback` | Zero submissions, Paper failed, pending diagnostici conservati; PASS |
| Batch routing parziale | Native `test_routing_partial_failure_keeps_complete_intent_without_fictitious_outcome` | Batch intero durevole, esiti non inventati; fail-stop; PASS |
| Preparazione interrotta | Nuovo `partial_prepare_failure` | Un pending/sequence consumata; wrapper deve arrestarsi, nessun rollback nel core |
| Crash con cancel pending | Native `test_crash_restart_and_halt_during_pending_claim_no_continuity` | Nessuna continuità falsamente autorizzata; PASS |
| Restart con ordine remoto incerto | Nuovo controesempio fuori Coordinator | Due ordini se si inventa store vuoto; live resume non disponibile e non testato come garanzia |
| Snapshot remoto incoerente/incompleto | Nuovo `external_activity_inconsistent_snapshot` + paper mismatch tests | Fake espone tre ordini e vista che ne omette due; nessun reconciler live che certifichi completezza |
| Attività esterna / ordine non posseduto | Nuovo fake + `unknown_remote_event` | Ordine non adottato, handler rifiuta client ID ignoto; una policy autorevole live manca |
| Fill/accounting interrupt | Native boundary/feedback interrupt tests | Runtime invalido dopo mutazione; nessuna continuazione o P&L certificato; PASS |
| Riserve durante cancel pending | Native capital snapshot/reservation tests + probe | Pending trattato attivo; nessun rilascio al semplice send del cancel |

Tutti i test nativi nominati sono rintracciabili per identità nel SUITE_REPORT. Fonti per guasti storage: [recovery/recovery_tests/test_wal_durability.py:61–124](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_tests/test_wal_durability.py#L61-L124), [recovery/recovery_tests/test_prepared_batch_journal.py:231–332](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_tests/test_prepared_batch_journal.py#L231-L332), [recovery/recovery_tests/test_prepared_batch_journal.py:451–509](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/recovery/recovery_tests/test_prepared_batch_journal.py#L451-L509). Nessun processo produttivo è stato terminato: solo child di test e database temporanei.

## Riproduzione

Con checkout sullo SHA della baseline e runtime qualificato:

```powershell
python -B -s -m tools.run_suite FULL --jobs 8 --output C:\audit-output\suite
python -B -s docs/OMS_DEEP_AUDIT_V1/evidence/run_diagnostics.py --repo . --out C:\audit-output\diagnostics
python -B -s docs/OMS_DEEP_AUDIT_V1/evidence/hyperliquid_probe.py C:\audit-output\hl.json
python -B -s docs/OMS_DEEP_AUDIT_V1/evidence/benchmark.py . C:\audit-output\benchmark.json
```

Le cartelle d'output vanno tenute fuori dal repository. Il primo comando non installa la guardia: applicare una sandbox di rete per la ripetizione; gli script guardia e runner originali sono conservati `.py.txt` con i path della sessione reale. Le sonde applicano autonomamente il divieto di socket e non leggono credenziali. Non eseguire l'applicazione live per riprodurre questi risultati.

Durante la costruzione dei soli harness sono stati corretti tre errori di harness (argomento diff come tuple invece di DesiredOrderSet, confronto testuale Decimal `100.0`/`100.00`, stampa di una stringa come dict). Sono distinti dai difetti produttivi; i file pubblicati sono la versione rieseguita con successo. Nessuna aspettativa dei test di repository è stata cambiata.

## Non eseguito

Nessun invio o cancel su testnet/mainnet, test di firma, creazione/revoca agente, fault di rete reale, saldo reale, latenza end-to-end o backfill remoto. Nessun modello di consenso/finalità, fuzz esaustivo, race multithread supportata, power-loss hardware o storage bit rot reale. Non disponibili ledger autenticati di incidenti storici: nessuna RCA finanziaria conclusiva.
