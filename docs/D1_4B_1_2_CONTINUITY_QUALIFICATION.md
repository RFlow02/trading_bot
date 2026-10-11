# STARK — D1.4B-1/2 / Execution Continuity & Causal Qualification

**Decisione: Gate 1 (continuità) superato; qualificazione del trial `UNQUALIFIED`. Massimo autorizzabile: 0 cicli live Paper.** La continuità di un CANCEL legittimamente pendente è ora risolta nel perimetro dei contratti nativi. Il candidato da 10 cicli resta non autorizzato: oltre ai gate Clock/P/feature/execution ancora aperti, la nuova aritmetica nativa mostra che con i parametri candidati un effetto instradato diventa osservabile solo 8 cicli (1.600 ms) dopo il routing, mentre i deadline Risk candidati di PENDING_NEW e CANCEL sono 100 ms. D1.4B non è stata avviata.

Baseline verificata `8dd8dcda86559ec97c4f37ebf3021f2b64aef6b4`, master, RFlow02/trading_bot. Prove locali del 2026-10-11. Nessuna credenziale privata, nessun ordine reale, nessuna richiesta di rete in questo task: tutte le misure sono deterministiche con Clock e feed sintetici e owner nativi su SQLite reale.

## Fase 0 — Diagnosi contrattuale

Catena che impediva il progresso (codice baseline):

1. `paper_reconciliation._compare_order` aggiungeva per ogni ordine storico `cancel_pending` il check `PREPARED_CANCEL_OUTCOME_UNKNOWN` sempre UNRESOLVED, senza distinguere un esito già schedulato in Paper da un esito ignoto. È il contratto frozen A1 (`RECOVERY_A1_PAPER_RECONCILIATION.md`: "CANCEL preparato/pending mantiene l'esito UNRESOLVED").
2. `_FreshPaperSession._reconciliation_health` traduceva il report in `UNAVAILABLE / RECONCILIATION_UNRESOLVED`.
3. `_timed_preflight` su Health non OK valuta Risk in modo puro e ammette soltanto lo skip effect-free (`_can_skip_health_veto`, che richiede nessun ordine né evento pendente); altrimenti carica il latch e solleva. `RecoveryCoordinator.run_timed_cycle` mette in quarantena `CYCLE_FAILED`.
4. Paper avanza soltanto dentro un ciclo avviato: lo skip non muove il frontier. Il cancel non può mai raggiungere `CANCEL_EFFECTIVE`: deadlock causale, non un problema di CPU.

Il contratto era asimmetrico: `PENDING_NEW` asincrono è già MATCH (`PENDING_NEW_ASYNC`) e un ordine FILLED con `CANCEL_REJECTED` ancora schedulato è già MATCH (OMS azzera `cancel_pending` al fill completo). Solo il cancel pendente su OPEN/PARTIAL bloccava.

**Il contratto frozen non consente l'operazione**: con un ordine attivo qualsiasi Health non OK termina la sessione. Serve una modifica semantica limitata a `fresh_session`; il report di riconciliazione resta semanticamente invariato (stesso stato globale in ogni caso). Alternative scartate perché non sicure: dichiarare MATCH il pending (inventerebbe una riconciliazione e riaprirebbe i PLACE); aumentare P/B o sopprimere i CANCEL (non risolve, sposta il problema); avanzamento o drain fuori ciclo (secondo execution engine, nessun journal/Clock); skip ripetuti (Paper non avanza).

## A. Continuity

### Soluzione implementata (diff minimo)

| File | Modifica |
| --- | --- |
| `paper_execution/paper_files/event_queue.py` | `pending_events()`: snapshot read-only della coda nell'ordine di processamento. Nessun cambio di scheduling. |
| `recovery/recovery_files/paper_reconciliation.py` | Check additivo `CANCEL_CONFIRMATION_SCHEDULED` accanto a `PREPARED_CANCEL_OUTCOME_UNKNOWN` (che resta UNRESOLVED): MATCH solo se OMS OPEN/PARTIAL, Paper `CANCEL_PENDING`, `cancel_submitted_at <= now`, nessun effective, esattamente un `CANCEL_EFFECTIVE` futuro (`> now`) e un `CANCEL_ARRIVAL` coerente (futuro e non oltre l'effective, oppure già arrivato `<= now`). Funzione pura `verified_pending_cancels(report)`: restituisce gli ID solo se il report è UNRESOLVED e **ogni** evidenza aperta è `PREPARED_CANCEL_OUTCOME_UNKNOWN` instradato (observed=True) su ordini altrimenti MATCH con schedulazione verificata; qualsiasi altro check non MATCH (anche globale o di risposta) restituisce `()`. |
| `recovery/recovery_files/fresh_session.py` | Health: `UNAVAILABLE / RECONCILIATION_CANCEL_PENDING` (mai OK, mai MATCH). Percorso ristretto `_can_observe_pending_cancels` e guard pre-PREPARED in `_cycle`. |
| `recovery/recovery_files/recovery_coordinator.py` | Solo docstring. |

Il ciclo ristretto è il normale ciclo timed nativo (START → QuoteEngine/Risk/OMS → PREPARED → route → advance → FEEDBACK → Accounting → CHECKPOINT → completion), ammesso solo se tutte le condizioni valgono:

- riconciliazione corrente UNAVAILABLE con causa esatta `RECONCILIATION_CANCEL_PENDING` (non sovrascritta dal cutoff di `compose_health`);
- stream e Clock Health OK; sorgente feed non fallita né chiusa; nessuna sessione Shadow;
- valutazione Risk nativa pura esattamente `VETO_NEW_ORDERS`, latch NORMAL prima e dopo (kill manuale, mismatch, HARD_STOP esclusi);
- deadline nativo `cancel_pending_timeout` abilitato con limite, e assenza di `CANCEL_PENDING_TIMEOUT` e `CANCEL_PENDING_AGE_UNAVAILABLE`.

Nel ciclo la stessa Health entra nel Risk del loop, che produce il VETO nativo (PlaceGate su entrambi i lati). Prima del journal PREPARED, il guard richiede la decisione Risk legata al ciclo con azione `>= VETO_NEW_ORDERS` e un batch composto solo da CANCEL; altrimenti `FreshSessionError` prima di qualunque PREPARED/route → quarantena. Il frontier resta `min(L(D)-P, F+max_step)`, compensazione una sola volta, availability/LATE/DEFER, deadline di routing e feedback invariati. Nessun timestamp futuro è usato come esito: la schedulazione Paper prova solo che l'esito *esiste ed è atteso*; la conferma è il `CANCEL_CONFIRMED` generato da Paper all'avanzamento e osservato nel journal.

### Invarianti preservati

Riconciliazione mai MATCH con un cancel pendente; Health mai OK; nessun PLACE nel percorso ristretto (VETO nativo più guard strutturale); stessi owner, stesso Clock, stesso journal (schema 1, nessun nuovo tipo di record), stessa durability e stessa quarantena; HARD_STOP, kill manuale, mismatch, fill non osservati, owner divergenti, eventi tardivi/causalmente invalidi e fault di storage restano terminali; `halt()` invariato (flat/coda vuota/MATCH). Nessuna modifica a QuoteEngine, Risk, OMS, Accounting, fill model, soglie, source pin CCXT o schema del journal.

Distinzione richiesta, verificata nei test:

| Classe | Evidenza | Esito |
| --- | --- | --- |
| Pending atteso | Check schedulato MATCH, unico open check, deadline nativo valido | `RECONCILIATION_CANCEL_PENDING`, ciclo ristretto VETO/CANCEL-only |
| Pending scaduto o senza deadline | `CANCEL_PENDING_TIMEOUT` oppure regola disabilitata | Diniego Risk nativo, quarantena, Paper e journal immutati |
| Owner divergenti | `CURRENT_OWNERS_DIFFER` (BAD) | HARD_STOP nativo, quarantena |
| Fill non osservato | `PAPER_FILL_NOT_OBSERVED_DURABLY` (UNRESOLVED aggiuntivo) | `RECONCILIATION_UNRESOLVED`, quarantena |
| Evento mancante | Nessun `CANCEL_EFFECTIVE` schedulato | `RECONCILIATION_UNRESOLVED`, quarantena |
| Violazione causale | Evento prima del frontier (`PENDING_EVENT_BEFORE_CLOCK`), evento LATE, evento nel frontier non disponibile al cutoff | MISMATCH/ValueError/FreshSessionError, quarantena |
| Fault storage/journal | Errore su PREPARED, FEEDBACK o CHECKPOINT | Quarantena; evidenze Paper generate conservate nel marker |
| HARD_STOP terminale | Kill manuale durante il pending | Latch `HARD_STOP_CANCELLING`, quarantena, nessun avanzamento |

### Test

Nuovo modulo `recovery/recovery_tests/test_pending_cancel_continuity.py` (10 test, sottocasi inclusi), owner nativi, SQLite reale, driver MEXC pinned con wire sintetico, Clock di fixture. Il deadline sintetico dichiarato è 1.000 ms (la fixture nativa resta 100 ms); non è un parametro live.

| # richiesto | Test | Verifica |
| --- | --- | --- |
| 1 | `test_scheduled_cancel_is_an_expected_pending_never_a_confirmation` | Report UNRESOLVED; per ordine OUTCOME_UNKNOWN UNRESOLVED + SCHEDULED MATCH; coda 1547/1577; Health `RECONCILIATION_CANCEL_PENDING`; riconciliazione read-only; nessun CANCEL_CONFIRMED. |
| 2 | `test_restricted_cycle_observes_confirmation_without_new_orders_then_resumes` | VETO con `RECONCILIATION_UNAVAILABLE`, quote calcolate ma 0 PLACE, PREPARED vuoto, 2 CANCEL_CONFIRMED a 1577, Accounting invariato, 17 record; poi MATCH e ripresa con 2 PLACE. |
| 3 | `test_full_fill_during_pending_cancel_is_answered_cancel_rejected_once` | Fill completo prima e dopo CANCEL_ARRIVAL: 1 FILL, 1 CANCEL_REJECTED, ASK CANCELLED, coda vuota. |
| 4 | `test_partial_fill_while_cancel_pending_keeps_explicit_residual` | Partial osservato prima della riconciliazione pendente e dentro il ciclo ristretto; residuo 0,4 esplicito; halt non pulito. |
| 5–6 | `assert_coherent` (in 2–4) | Fill ID unici, nessuna risposta duplicata nei FEEDBACK journal, conteggio journal = risposte Paper, filled OMS = Paper, Accounting = somma fill, MATCH finale. |
| 7 | `test_expired_or_undeclared_cancel_deadline_is_denied_without_advance` | Deadline 100 ms scaduto e regola disabilitata: diniego, journal/Paper/coda immutati, quarantena con eventi pendenti. |
| 8 | `test_missing_late_or_causally_invalid_evidence_denies_continuity` | Evento mancante, evento prima del clock, evento LATE, evento non disponibile al cutoff, feed non sano. |
| 8b | `test_divergent_owners_or_unobserved_fill_deny_continuity` | Owner divergenti (HARD_STOP) e fill Paper non osservato. |
| 9 | `test_hard_stop_and_persistence_faults_during_pending_cancel_are_terminal` | Kill manuale; fault PREPARED/FEEDBACK/CHECKPOINT con conteggi record e risposte generate nel marker. |
| 9b | `test_restricted_path_structurally_refuses_place_before_prepared` | Risk del loop forzato permissivo: errore prima del PREPARED, solo START aggiunto, nessun PLACE instradato, Paper fermo. |
| 10 | `test_crash_restart_and_halt_during_pending_claim_no_continuity` | `halt()` → HALT_NOT_CLEAN; crash senza marker → restart negato; Paper sostitutivo non eredita il pending (`verified_pending_cancels == ()`). |

Mutation check eseguito: disabilitando il percorso ristretto falliscono 9 dei 10 test; rimuovendo il guard PLACE fallisce il test strutturale; ignorando il deadline falliscono entrambi i sottocasi di scadenza.

Test preesistente aggiornato (cambio di comportamento richiesto, non indebolimento): `test_paper_qualification.test_timed_cancel_is_not_confirmation_and_next_cutoff_denies_unresolved_reconciliation` riproduce ancora il blocco D1.4B-0 con la fixture nativa (100 ms) — 3 cicli, 13 record, 2 CANCEL, 0 conferme, CYCLE_FAILED — ma la causa Health è ora `RECONCILIATION_CANCEL_PENDING` e l'assert aggiunge `CANCEL_PENDING_TIMEOUT`: il pending è identificato come atteso ma il suo deadline nativo è scaduto. Due nuovi test di qualificazione: churn timed con cicli ristretti e riproduzione aritmetica dell'orizzonte.

### Limiti residui

- La continuità dipende dal deadline nativo `cancel_pending_timeout`: è il proprietario della scadenza, ma deve essere dichiarato coerente con l'orizzonte causale (vedi B). Con 100 ms ogni CANCEL timed termina in quarantena al ciclo successivo.
- Nel ciclo ristretto QuoteEngine calcola comunque le proposte (vetate da Risk); OMS può preparare ulteriori CANCEL ordinari (riduzione dell'esposizione), mai PLACE.
- Il report di riconciliazione mantiene lo stato UNRESOLVED; i consumer diversi da `fresh_session` (halt, ispezione post-crash) non cambiano comportamento.
- La causa Health `RECONCILIATION_CANCEL_PENDING` è una nuova stringa; il journal registra la decisione Risk con `RECONCILIATION_UNAVAILABLE`, non la causa Health (schema invariato).

## B. Qualification

### Orizzonte causale di conferma (nuovo blocker)

`confirmation_horizon` (benchmark opt-in) usa soltanto `ClockQualification.exchange_interval`, il target nativo `min(L(D)-P, F+max_step)` e la compensazione una tantum di `CycleClock`, con osservazioni a larghezza zero e cadenza fissa. Riproduce esattamente il caso nativo della fixture (compensazione 304 ms, CANCEL_EFFECTIVE a F+364 = 1577, osservato al ciclo successivo; verificato da test).

| Profilo | Larghezza intervallo al routing | Compensazione C | ACK dopo F | CANCEL_EFFECTIVE dopo F | Osservabile dopo |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixture (RTT 20, u=6, P=50) | 34 ms | 304 ms | 374 ms | 364 ms | 1 ciclo/i = 200 ms |
| Candidato (RTT 280,87, u=51, P=1.000) | 385 ms | 1605 ms | 1675 ms | 1665 ms | 8 ciclo/i = 1600 ms |

Con i parametri candidati (RTT 280,87 ms dell'unico campione D1.4A, quantizzazione 1, skew 50, drift 100 ppm, P=1.000, Broute=20, step e cadenza 200 ms, latenze 40/70/30/60) ogni ACK e ogni conferma di cancel diventano osservabili **8 cicli = 1.600 ms dopo il routing**. È un limite inferiore sotto assunzioni non qualificate, non un budget. Conseguenze dirette con la configurazione Risk candidata (D1.4A, invariata):

- `pending_new_timeout=100 ms`: dopo ogni PLACE `PENDING_NEW_TIMEOUT` (VETO nativo, nessun nuovo ordine) fino all'ACK osservato, circa 8 cicli.
- `cancel_pending_timeout=100 ms`: ogni CANCEL viene classificato atteso ma scaduto al ciclo successivo → diniego e quarantena.
- In 10 cicli un PLACE al ciclo 0 diventa ACK osservabile al ciclo 8; un CANCEL successivo non può essere confermato prima del ciclo 16. Il trial da 10 cicli non può completare un ciclo PLACE→CANCEL→conferma e termina con esposizione/pending, quindi con quarantena.

Risolvere richiede una decisione esplicita (deadline coerenti con P e incertezza Clock, oppure P/incertezza qualificate più piccole, oppure accettare la quarantena come esito atteso). Non aumento soglie per ottenere READY.

### Clock

Verificato nel codice e nei test esistenti (`integration/integration_tests/test_causal_clock.py`): intervallo exchange outward con quantizzazione+skew e drift su entrambi i lati, anchor fisso, rifiuto di regressioni e disaccordo wall/monotonic, scadenza applicata a decisione, routing, feedback e completion. Questo prova l'aritmetica, non i parametri. Evidenza originale disponibile: un solo ClockSample D1.4A (RTT 280,87 ms; offset midpoint ≈ −200,5 ms solo stima), scaduto. Non esistono campione e anchor freschi che coprano startup, warmup, trial e shutdown, né prova di server/event skew 50 ms, drift 100 ppm o tolleranza 5 ms. Con RTT 280,87 ms la larghezza dell'intervallo al routing è 385 ms: un singolo RTT non è una bound. **UNQUALIFIED.**

### Publication delay P

Nessuna nuova acquisizione pubblica: una Shadow aggiuntiva fornirebbe altri percentili osservati, che per contratto non possono sostituire un upper bound, e non cambierebbe alcun gate. Evidenza D1.4A invariata: bootstrap REST 5.526 ms, receipt→availability sull'intero periodo max 8.228,66 ms, regime ACTIVE (1.643 frame) p50/p95/p99/max 0,20/2,84/3,38/5,12 ms. Event time (sendtime/trade time), receive e availability restano domini distinti; il cutoff D usa solo availability ≤ D. P=1.000 ms resta un'assunzione: mancano bound exchange→receive multi-canale, separazione qualificata bootstrap/ACTIVE e completezza del prefix necessario alla Paper. **UNQUALIFIED.**

### Budget B — progressione dei checkpoint

28 traiettorie indipendenti (7 per profilo, ordine ruotato), 101 cicli ciascuna; misure a 0/10/25/50/100 checkpoint **prima** del ciclo (n=7 per cella; riconciliazione n=49 = 7 scansioni × 7 sessioni). Con n=7 p95=p99=massimo (nearest rank): non sono stime robuste delle code. Nuovo profilo `timed_churn`: percorso timed completo con Clock/Health/riconciliazione, CANCEL e cicli ristretti (deadline sintetico 1.000 ms). Gli altri tre profili sono gli stessi di D1.4B-0 e ne permettono il confronto.

p50 / p95 / p99 / max in ms; n=7 per cella (riconciliazione n=49). "> budget" conta i campioni oltre 20 ms (D→route), 100 ms (D→completion) e 100 ms (blocco loop).

| Profilo | Checkpoint prima | Riconciliazione | D→route end | > 20 | D→completion | > 100 | End-to-end owner | Blocco loop | > 100 |
| --- | ---: | --- | --- | ---: | --- | ---: | --- | --- | ---: |
| timed_flat | 0 | 0,3591 / 0,5165 / 0,5486 / 0,5486 | 7,7367 / 8,0536 / 8,0536 / 8,0536 | 0 | 15,4508 / 16,0927 / 16,0927 / 16,0927 | 0 | 15,8798 / 16,6193 / 16,6193 / 16,6193 | 15,9060 / 16,6745 / 16,6745 / 16,6745 | 0 |
| timed_flat | 10 | 7,1229 / 7,8487 / 8,1575 / 8,1575 | 11,2928 / 11,9659 / 11,9659 / 11,9659 | 0 | 22,4956 / 23,4923 / 23,4923 / 23,4923 | 0 | 30,0091 / 31,0966 / 31,0966 / 31,0966 | 30,0333 / 31,1230 / 31,1230 / 31,1230 | 0 |
| timed_flat | 25 | 15,3271 / 16,2795 / 16,3710 / 16,3710 | 15,8852 / 18,7398 / 18,7398 / 18,7398 | 0 | 32,4354 / 34,7420 / 34,7420 / 34,7420 | 0 | 47,4713 / 50,1720 / 50,1720 / 50,1720 | 47,4958 / 50,1902 / 50,1902 / 50,1902 | 0 |
| timed_flat | 50 | 28,1599 / 30,7000 / 33,6581 / 33,6581 | 24,4344 / 26,3115 / 26,3115 / 26,3115 | 7 | 49,1695 / 51,4968 / 51,4968 / 51,4968 | 0 | 77,1870 / 80,5058 / 80,5058 / 80,5058 | 77,2007 / 80,5350 / 80,5350 / 80,5350 | 0 |
| timed_flat | 100 | 54,2730 / 59,7062 / 62,7483 / 62,7483 | 39,0898 / 41,6809 / 41,6809 / 41,6809 | 7 | 81,1390 / 86,7644 / 86,7644 / 86,7644 | 0 | 137,0091 / 159,8851 / 159,8851 / 159,8851 | 137,0369 / 159,9092 / 159,9092 / 159,9092 | 7 |
| timed_fills | 0 | 0,3297 / 0,4893 / 0,6211 / 0,6211 | 8,1591 / 8,5575 / 8,5575 / 8,5575 | 0 | 16,6823 / 17,3306 / 17,3306 / 17,3306 | 0 | 17,1102 / 17,7555 / 17,7555 / 17,7555 | 17,1378 / 17,7961 / 17,7961 / 17,7961 | 0 |
| timed_fills | 10 | 18,8453 / 22,8611 / 25,1080 / 25,1080 | 13,7710 / 17,8963 / 17,8963 / 17,8963 | 0 | 30,7565 / 36,0640 / 36,0640 / 36,0640 | 0 | 50,0306 / 59,4968 / 59,4968 / 59,4968 | 50,0492 / 59,5142 / 59,5142 / 59,5142 | 0 |
| timed_fills | 25 | 43,6437 / 47,0834 / 67,0693 / 67,0693 | 22,4888 / 23,1878 / 23,1878 / 23,1878 | 7 | 52,5748 / 53,5344 / 53,5344 / 53,5344 | 0 | 96,1869 / 98,1193 / 98,1193 / 98,1193 | 96,2129 / 98,1417 / 98,1417 / 98,1417 | 0 |
| timed_fills | 50 | 86,2022 / 117,3286 / 145,6320 / 145,6320 | 36,8978 / 39,8948 / 39,8948 / 39,8948 | 7 | 89,3171 / 90,1356 / 90,1356 / 90,1356 | 0 | 174,7608 / 181,3111 / 181,3111 / 181,3111 | 174,7882 / 181,3346 / 181,3346 / 181,3346 | 7 |
| timed_fills | 100 | 169,7489 / 201,7401 / 233,7590 / 233,7590 | 63,1539 / 73,0374 / 73,0374 / 73,0374 | 7 | 159,8033 / 167,0516 / 167,0516 / 167,0516 | 7 | 338,9848 / 357,7675 / 357,7675 / 357,7675 | 339,0143 / 357,7929 / 357,7929 / 357,7929 | 7 |
| timed_churn | 0 | 0,3495 / 0,5016 / 0,6057 / 0,6057 | 8,2119 / 39,7832 / 39,7832 / 39,7832 | 1 | 16,6878 / 48,7476 / 48,7476 / 48,7476 | 0 | 17,1190 / 49,2008 / 49,2008 / 49,2008 | 17,1500 / 49,2315 / 49,2315 / 49,2315 | 0 |
| timed_churn | 10 | 21,8014 / 28,2764 / 43,6042 / 43,6042 | 14,6897 / 15,9316 / 15,9316 / 15,9316 | 0 | 33,9136 / 38,1026 / 38,1026 / 38,1026 | 0 | 55,6010 / 59,5261 / 59,5261 / 59,5261 | 55,6184 / 59,5522 / 59,5522 / 59,5522 | 0 |
| timed_churn | 25 | 50,3604 / 60,0112 / 74,9675 / 74,9675 | 25,1195 / 48,0559 / 48,0559 / 48,0559 | 7 | 59,3765 / 80,9328 / 80,9328 / 80,9328 | 0 | 110,0215 / 129,5885 / 129,5885 / 129,5885 | 110,0458 / 129,6097 / 129,6097 / 129,6097 | 7 |
| timed_churn | 50 | 99,4667 / 127,4344 / 133,7259 / 133,7259 | 40,1298 / 73,7462 / 73,7462 / 73,7462 | 7 | 97,5871 / 133,5583 / 133,5583 / 133,5583 | 2 | 193,7606 / 233,7867 / 233,7867 / 233,7867 | 193,7845 / 233,8127 / 233,8127 / 233,8127 | 7 |
| timed_churn | 100 | 209,7215 / 241,4141 / 265,2483 / 265,2483 | 73,3120 / 77,0349 / 77,0349 / 77,0349 | 7 | 190,5383 / 220,3374 / 220,3374 / 220,3374 | 7 | 407,8622 / 446,6522 / 446,6522 / 446,6522 | 407,8880 / 446,6831 / 446,6831 / 446,6831 | 7 |
| offline_churn | 0 | 0,3470 / 0,4820 / 0,5733 / 0,5733 | — | — | — | — | 16,9073 / 18,1164 / 18,1164 / 18,1164 | 16,9405 / 18,1628 / 18,1628 / 18,1628 | 0 |
| offline_churn | 10 | 26,5686 / 34,2142 / 34,6478 / 34,6478 | — | — | — | — | 36,6618 / 40,8395 / 40,8395 / 40,8395 | 36,6885 / 40,8682 / 40,8682 / 40,8682 | 0 |
| offline_churn | 25 | 64,9695 / 85,6793 / 91,9343 / 91,9343 | — | — | — | — | 66,8485 / 75,2387 / 75,2387 / 75,2387 | 66,8739 / 75,2710 / 75,2710 / 75,2710 | 0 |
| offline_churn | 50 | 129,3942 / 162,7612 / 189,4832 / 189,4832 | — | — | — | — | 122,3432 / 145,6784 / 145,6784 / 145,6784 | 122,3736 / 145,7049 / 145,7049 / 145,7049 | 7 |
| offline_churn | 100 | 263,1013 / 294,9852 / 314,3408 / 314,3408 | — | — | — | — | 223,4023 / 233,7935 / 233,7935 / 233,7935 | 223,4253 / 233,8222 / 233,8222 / 233,8222 | 7 |

`offline_churn` non ha Clock/Health: D→route/D→completion non esistono e il suo end-to-end esclude la riconciliazione. START e checkpoint inclusivi, COMMIT e stage per livello sono nel [benchmark JSON](D1_4B_1_2_BENCHMARK.json).

| Profilo | Traiettorie | Cicli | Record journal | PLACE | ACK | CANCEL | CANCEL_CONFIRMED | Fill | Cicli ristretti | Esito halt |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| timed_flat | 7 | 707 | 2835 | 0 | 0 | 0 | 0 | 0 | 0 | CLEAN×7 |
| timed_fills | 7 | 707 | 2835 | 140 | 133 | 0 | 0 | 1260 | 0 | HALT_NOT_CLEAN×7 |
| timed_churn | 7 | 707 | 2835 | 364 | 350 | 350 | 350 | 882 | 175 | HALT_NOT_CLEAN×7 |
| offline_churn | 7 | 707 | 2835 | 700 | 700 | 700 | 700 | 700 | 0 | HALT_NOT_CLEAN×7 |

### Budget B — orizzonte candidato (cicli 0–10, ogni ciclo misurato)

7 ripetizioni × 11 cicli per profilo (n=77 per profilo; riconciliazione n=539), strumentazione attiva su tutti i cicli. Il budget D→route è 20 ms, D→completion (feedback) 100 ms, blocco loop confrontato con 100 ms e con la cadenza 200 ms.

p50 / p95 / p99 / max in ms sui cicli 0–10.

| Profilo / cicli | n | Riconciliazione | D→route end | > 20 | D→completion | > 100 | End-to-end | Blocco loop | > 100 |
| --- | ---: | --- | --- | ---: | --- | ---: | --- | --- | ---: |
| timed_flat / all | 77 | 4,4877 / 7,4372 / 8,7091 / 10,6731 | 14,8332 / 17,8560 / 48,3758 / 48,3758 | 1 | 29,8568 / 36,3819 / 68,7461 / 68,7461 | 0 | 33,9199 / 43,8376 / 73,8149 / 73,8149 | 33,9362 / 43,8562 / 73,8332 / 73,8332 | 0 |
| timed_fills / all | 77 | 11,9432 / 24,7299 / 35,5787 / 39,2541 | 16,7750 / 27,3756 / 30,4831 / 30,4831 | 14 | 35,7059 / 61,1202 / 66,0405 / 66,0405 | 0 | 47,2810 / 72,8034 / 101,3721 / 101,3721 | 47,3008 / 72,8360 / 101,4154 / 101,4154 | 1 |
| timed_churn / all | 77 | 12,8480 / 25,4158 / 31,2172 / 45,5231 | 17,1799 / 24,4065 / 62,2322 / 62,2322 | 15 | 36,1020 / 55,5264 / 84,1275 / 84,1275 | 0 | 50,8104 / 84,2711 / 105,3660 / 105,3660 | 50,8419 / 84,3029 / 105,3997 / 105,3997 | 3 |
| timed_churn / normal | 63 | 12,3188 / 25,4158 / 31,3657 / 45,5231 | 16,6534 / 24,4065 / 62,2322 / 62,2322 | 13 | 36,1020 / 55,5264 / 84,1275 / 84,1275 | 0 | 50,5957 / 84,2711 / 105,3660 / 105,3660 | 50,6211 / 84,3029 / 105,3997 / 105,3997 | 3 |
| timed_churn / restricted | 14 | 15,8055 / 24,9897 / 26,6837 / 26,6837 | 17,2046 / 23,7362 / 23,7362 / 23,7362 | 2 | 35,2334 / 49,2599 / 49,2599 / 49,2599 | 0 | 51,8954 / 65,5183 / 65,5183 / 65,5183 | 51,9241 / 65,5605 / 65,5605 / 65,5605 | 0 |
| offline_churn / all | 77 | 14,5999 / 36,7356 / 49,7096 / 60,4292 | — | — | — | — | 38,0138 / 74,0508 / 139,1402 / 139,1402 | 38,0470 / 74,0939 / 139,1743 / 139,1743 | 2 |

Il percorso completo è misurato: riconciliazione (prima di D), START, decisione QuoteEngine/Risk/OMS, PREPARED, routing, FEEDBACK con Paper.advance e Accounting, CHECKPOINT e completion. Il Clock di fixture non segue il tempo CPU: i test timed passano anche quando il CPU supera i budget, quindi il superamento è misurato separatamente e non dimostrato dai test. Non sono inclusi ingestion/decoding del feed, copia di MarketState, jitter di un feed concorrente, backlog sotto carico reale, bootstrap e drain: il backlog del feed durante il blocco non è misurato.

### Health e feature

Health: la continuità non indebolisce nessun segnale; gli OK Shadow D1.4A restano condizionali a Clock/P non qualificati. **UNQUALIFIED per execution.**

Feature: MarketState, top/depth e volatilità nativi restano costruiti dal driver pinned senza retiming (warmup volatilità a 60 campioni). Non esiste in produzione alcun adapter da frame/trade pubblici del driver a `TimedMarketEvent` (la classe esiste solo in `causal_clock.py` e nei test): identity, dedup, ordine causale, availability e bound di memoria della conversione non sono implementati. Senza di esso un trial live non passerebbe a Paper alcun trade o aggiornamento di book (nessun fill possibile, queue UNKNOWN). Costruirlo è un nuovo sottosistema non richiesto: **blocker architetturale, UNQUALIFIED.**

### Execution

Percorso nativo PLACE/ACK/fill/partial/CANCEL/CONFIRMED/REJECTED verificato in simulazione timed con continuità. Mancano: runner live Paper (non esiste, per scelta D1.4B-0), adapter eventi, admission bounded verso la coda Paper (cap candidato 10.000 non implementato), filtri venue non modellati (PERCENT_PRICE_BY_SIDE 0,005, max notional), deadline coerenti con l'orizzonte causale. **UNQUALIFIED.**

### Costi al crescere dei checkpoint e orizzonte sostenibile

- Riconciliazione, START e checkpoint scansionano o serializzano l'intera storia: la riconciliazione cresce in modo circa lineare (p50 `timed_churn` 0,35 → 21,8 → 50,4 → 99,5 → 209,7 ms a 0/10/25/50/100 checkpoint). È il termine dominante prima di D, e blocca il loop.
- D→route supera 20 ms in 7/7 campioni da N=25 in tutti i profili timed (da N=50 nel flat), come in D1.4B-0; D→completion supera 100 ms a N=100 in `timed_fills` e `timed_churn` (7/7) e a N=50 in 2/7 per `timed_churn`.
- End-to-end/blocco loop p50 `timed_churn` a N=100: 408 ms, oltre il doppio della cadenza di 200 ms: con 100 cicli il loop non può mantenere la cadenza nominale.
- **Anche entro l'orizzonte candidato** (cicli 0–10, ogni ciclo misurato) D→route supera 20 ms in 1/77 (`timed_flat`), 14/77 (`timed_fills`) e 15/77 (`timed_churn`) cicli; il blocco loop supera 100 ms in 1/77 e 3/77. La strumentazione su ogni ciclo aggiunge overhead non isolato, ma un budget superato in circa un ciclo su cinque non è un margine: il confronto D1.4B-0 (massimo 19,05 ms a N=10 con n=7) non era rappresentativo dei singoli cicli.
- I cicli ristretti costano come quelli normali (end-to-end p50 51,9 contro 50,6 ms; D→route p50 17,2 contro 16,7 ms, 2/14 oltre 20 ms): la continuità non introduce un costo significativo.
- Orizzonte sostenibile: **nessuno qualificato**. Con Broute=20 ms nessun orizzonte, neppure 10 cicli, rispetta il budget con margine nelle misure deterministiche; la scelta è fra ottimizzare il percorso pre-route (riconciliazione/START incrementali), ridurre il lavoro sincrono o dichiarare un Broute diverso con giustificazione. Questa decisione non spetta a questo task, che non ottimizza la riconciliazione: la misura indica che l'ottimizzazione diventa necessaria per qualsiasi trial con budget di 20 ms.

## Fase 3 — Parametri fissati per il candidato (non autorizzati)

Fissati prima di qualsiasi prova in [D1_4B_1_2_TRIAL_PLAN.json](D1_4B_1_2_TRIAL_PLAN.json), senza modifiche rispetto a D1.4B-0 salvo il limite cicli: massimo 10 cicli operativi e 10 checkpoint oltre genesis; ACTIVE nominale 2 s (cadenza 200 ms), startup 15 s, warmup ≤ 90 s; capitale Paper 0 ETH / 1.000 USDT; un livello, 100 notional per lato, coefficienti nativi; tick 0,01, amount step 0,00001, minimo 0,0001, min notional 1 USDT (exchangeInfo pubblico del 2026-10-11, da ricontrollare prima della run); fee scenario maker 0 / taker 0,0005 pubblico, non privato; latenze 40/70/30/60 ms; ClockQualification assente (null); P=1.000, Broute=20, Bfeedback=100, step 200, expiry margin 10 ms come assunzioni; buffer driver 512 frame / 8 MiB, evidence 10.000 / 32 MiB, trade 10.000; stop: qualsiasi gate mancante prima dell'execution, Clock expiry/anomalia, Health/Risk nativi, deadline nativi, loop block misurato > 100 ms, limite cicli; quarantena nativa con inventario/pending residui conservati, nessun flatten o conferma forzata. RiskConfig D1.4A copiata identica (deadline 100 ms inclusi): il piano registra l'incoerenza invece di correggerla.

## C. Decisione finale

**`UNQUALIFIED`** — 0 cicli live Paper autorizzati. Prove mancanti, in ordine:

1. ClockQualification fresca (campione e anchor originali) che copra startup→shutdown, con giustificazione di skew server/event, quantizzazione, drift e tolleranza wall/monotonic.
2. Upper bound P per il prefix multi-canale necessario alla Paper, con boundary bootstrap/ACTIVE qualificato e completezza a ogni frontier.
3. Deadline Risk `pending_new_timeout`/`cancel_pending_timeout` coerenti con l'orizzonte causale (oggi 100 ms contro ≥ 1.600 ms), per decisione esplicita.
4. Adapter causale pubblico → `TimedMarketEvent` (identity, dedup, ordine, availability, bound) e admission bounded verso la coda Paper.
5. Runner live Paper supervisionato che usi gli owner esistenti, con misura end-to-end inclusi ingestion, backlog del feed e shutdown sul candidato.
6. Budget B con margine sul percorso completo reale: oggi D→route supera 20 ms in circa 1 ciclo su 5 già entro 10 cicli sotto carico; ottimizzazione pre-route o Broute giustificato, più filtri venue non modellati gestiti o rifiutati.
7. Autorizzazione esplicita e separata di D1.4B.

Il trial da 10 cicli non è autorizzato; con i parametri attuali non potrebbe nemmeno completare un ciclo PLACE→CANCEL→conferma. Un limite assunto non diventa qualificato perché i test passano.

## Regressione, audit e consegna

- Test mirati: `test_pending_cancel_continuity` 10/10 e `test_paper_qualification` 6/6 (4 preesistenti, di cui uno aggiornato, più 2 nuovi). Mutation check descritto in A.
- Regressione Recovery/Clock/Health/Risk/OMS/Paper/Accounting/Integration (cartelle `oms`, `paper_execution`, `accounting`, `integration`, `risk`, `recovery`): 930/930 OK in 97,8 s.
- Suite completa `python -B run_tests.py`: 3.265 test (baseline 3.253 + 12 nuovi) in 289,4 s; 3.257 passati, 2 FAIL + 6 ERROR. Sono gli otto problemi Research storici, con stesso tipo, identità, causa (`environment differs from frozen pin`) e traceback identico alla baseline eseguita in questo task su `8dd8dcd` prima delle modifiche (sei ERROR nei test frozen campaign/round/smoke; FAIL `test_source_pins_checked_before_exchange_factory` e `test_config_rejects_changed_source_and_hidden_snapshot_retries`). Il runner mantiene exit 1. Nessun test è stato saltato o indebolito.
- Benchmark finale: 28 traiettorie di progressione (2.828 cicli, 11.340 record SQLite verificati come 1 + 4 per ciclo) e 28 traiettorie dell'orizzonte candidato (308 cicli), tutte senza abort; hash dei 56 journal nel [benchmark JSON](D1_4B_1_2_BENCHMARK.json). Evidenze integrali fuori dalla repository in `stark_evidence/d1_4b12` (summary, result per traiettoria, journal, marker, log della baseline e della suite completa, analisi).
- Diff audit: modificati `event_queue.py` (+4), `paper_reconciliation.py`, `fresh_session.py`, `recovery_coordinator.py` (docstring), il benchmark opt-in e `test_paper_qualification.py`; aggiunti il nuovo test, questo report, il piano e il benchmark JSON. Nessuna modifica a QuoteEngine, Risk, OMS, Accounting, PaperExchange, fill model, soglie, source pin CCXT o schema del journal.
- Git: unico hook attivo `post-commit` (push verso origin), nessun pre-commit. Le modifiche locali dell'utente (`pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`) e la cartella non tracciata `Claude outputs/` sono conservate ed escluse dal commit. Un solo commit; SHA e verifica di origin/master sono riportati nella consegna, senza auto-riferimento in questo file.
