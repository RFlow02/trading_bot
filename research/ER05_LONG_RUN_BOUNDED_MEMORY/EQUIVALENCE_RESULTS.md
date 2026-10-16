# EQUIVALENCE_RESULTS — Fase D

> **Riqualificazione temporizzata** (`TIMED_REQUALIFICATION.md`):
> - 10/10 gemelli v3_V3 / v4_V3 EQUIVALENT sulla fixture nativa G3;
> - 8/8 scenari v3_V2 identici all'archivio G3;
> - 8/8 tagli di crash con witness identici fra v3 e v4;
> - suite 3850 test con i soli 8 problemi noti di pin OS; 28/28 traiettorie; 42/42 scenari legacy.
>
> **Campagna rieseguita dopo D-LR-6 e D-LR-8** (`results/PHASE_C6_SUMMARY.json`, `phase_c6_runs.sh`, dati in `phase_c6/`):
> - suite completa: 3847 test (i 3838 di prima più 9 nuovi); falliscono solo gli 8 noti di pin OS, con gli stessi ID; 4 skip come prima;
> - 28/28 traiettorie EQUIVALENT;
> - 42/42 scenari legacy con esiti identici in default, v3 e v4;
> - benchmark a 9000 cicli e soak da 100 000 con conteggi e motivi Risk **identici** alle campagne precedenti (245 457 ordini, 300 000 fill, 13 635 reject, 9090 veto REJECT_BURST);
> - sigillo calcolato dal replay all'halt **identico** a quello ricalcolato dal successore in tutte e 6 le coppie di probe (9000, 25 000, 50 000, 75 000, 100 000 cicli).
>
> D-LR-6 non introduce differenze: duplicati di trade ID rifiutati agli stessi cicli con lo stesso errore (test gemelli). D-LR-8 sposta una verifica, vedi il punto 7 dell'elenco delle differenze dichiarate.

> **Campagna rieseguita dopo l'approvazione di D-LR-5** (`results/PHASE_C5_SUMMARY.json`, `phase_c5_runs.sh`). La suite completa conta 3838 test e fallisce solo per gli 8 noti di pin OS; le 28 traiettorie sono tutte EQUIVALENT (input Risk confrontati sull'intervallo dei reject che conta, decisioni identiche); i 42 scenari legacy passano con esiti identici in default, v3 e v4; il benchmark a 9000 cicli e il soak da 100 000 hanno conteggi e motivi Risk identici alle run senza D-LR-5. Le righe sotto valgono per entrambe le campagne, salvo dove indicato.

Branch `long-run-bounded-memory`, con merge di `e612785`. Requisiti: `EQUIVALENCE_REQUIREMENTS.md`. Sintesi e SHA256 dei dati grezzi: `results/PHASE_C_SUMMARY.json`.

## Esito per requisito

| Requisito | Prova eseguita | Esito |
|---|---|---|
| Suite completa | `run_tests.py`: 3836 test | **solo gli 8 fallimenti noti di pin OS** (2 FAIL + 6 ERROR, stessi ID della baseline). 4 skip: 2 preesistenti, 2 dichiarati (API di accelerazione v2 non applicabile a v4; confronto V2/V3 impossibile su v4) |
| 28 traiettorie differenziali | `lr_differential.py`: 4 profili × orizzonti 0, 1, 2, 10, 25, 50, 100, ciascuna in v3 e in v4 con la stessa identità di sessione | **28/28 EQUIVALENT** (dettaglio sotto) |
| 42 scenari legacy | `lr_legacy42.py`: harness invariato in default, v3, v4 | default **42/42**, v3 **42/42**, v4 **42/42**; esiti (stop, halt, invarianti) **identici** nelle tre modalità |
| Diagnostica V2 byte-identica (D-LR-1a) | cache contro `orders_digest` su traiettorie Paper casuali; suite di osservabilità e integrità V2 invariate | **identica** |
| Diagnostica V3 (E3) | il fold delle delta riproduce lo SHA256 completo a ogni ciclo; le righe V3 contengono anche il digest V2 completo, verificato dal replay nativo; owner e journal identici con diagnostica V2, V3 o spenta | **verificata** (41 test) |
| v4 contro v3 (E1) | test gemelli su 8 traiettorie casuali con seed fissi + 28 differenziali | per ciclo identici: `RiskInputs`, `RiskDecision`, quote, desired order, comandi, ordini instradati, risposte, Accounting, fill applicati, latch, verdetto Health. Journal byte-identico salvo i campi di versione dichiarati |
| Replay | streaming v4 contro completo v3 contro streaming v3 | witness e Accounting uguali in tutti i casi; set dei fill residenti uguale al sottoinsieme del set completo |
| Suite esistenti rieseguite in v4 | supervised, timed, pending-cancel (incluso il fix G3), incremental | **passano** (oracoli adattati, sotto) |
| Crash | morte reale del processo dopo ogni tipo di COMMIT di un ciclo v4 (START, PREPARED, FEEDBACK, CHECKPOINT) | tail coerente, indice coerente con i record (stessa transazione), replay incompleto rifiutato senza `allow_incomplete`, nuova sessione rifiutata |
| Indice e journal manomessi | riga d'indice mancante, extra, modificata, spostata; payload di un record alterato; tabella estranea nello schema | tutto **rilevato** (fail-closed); in sessione live la scrittura esterna ferma il ciclo successivo (prefisso invalidato) |
| Percorso a freddo | fill duplicato su ordine ritirato; fill tardivo su CANCELLED ritirato; ACK tardivo; ID sconosciuto; riuso di un fill ID fra ordini ritirati | identici a v3: no-op, REOPEN con Accounting identico, stesso errore, `incompatible global fill identity`. **Una divergenza dichiarata** (sotto) |
| Residenza in memoria | `gc.get_referrers` sugli oggetti ordine OMS/Paper ritirati, con controllo negativo | nessun contenitore della sessione li trattiene; il controllo negativo rileva un riferimento tenuto apposta |
| Halt e successione v4 | sessione con storia effettivamente tagliata, flat, poi halt e nuova sessione nello stesso dominio | halt pulito; nessuna lettura completa del journal (massimo 1 record materializzato); successore accettato; indice del predecessore manomesso: successore rifiutato |
| Trial supervisionato su v4 | tutte le fixture native di osservabilità con diagnostica V3 su sessioni v4; V2 o digest completo su v4 rifiutati; validazione del piano del runner | **passano** |

**Dettaglio delle 28 traiettorie.**
- Eviction per caso fino a 98, per esempio `offline_churn@100`: 100 ordini residenti in v3 contro 2 in v4.
- Verdetti Health osservati: `FRESH_OWNERS_VERIFIED`, `CURRENT_RECONCILIATION_MATCH`, `RECONCILIATION_CANCEL_PENDING` (`timed_churn`).
- Nessuna differenza fuori dai campi dichiarati.

## Differenze dichiarate (non sono byte-uguaglianze)

0. **D-LR-5 (E2), solo v4.** `RiskInputs.recent_reject_timestamps_ms` è una sottosequenza ordinata di quella v3 e contiene tutti i rifiuti con tempo ≥ valutazione − max(cooldown OMS di 5000 ms, finestra REJECT_BURST). Lo verificano i test `RejectWindowTests`: su 300 cicli la sottosequenza è strettamente più corta in oltre 50 valutazioni, mentre `RiskDecision`, piano OMS (cooldown compreso), comandi, risposte, Accounting e journal restano identici a v3.

   La prima versione considerava solo la finestra Risk: il test gemello ha mostrato un PLACE che v3 non emetteva, perché il cooldown OMS legge anch'esso i REJECTED. La regola è stata corretta prima di qualunque misura qualificante.

1. **Campi di versione.** GENESIS (`checkpoint_version` 3 → 4 e il suo fingerprint); checkpoint (`version`, `configuration_fingerprint`, `covered_prefix_sha256`). Lo `state` del checkpoint è byte-identico.
2. **`processed_fill_ids`** in v4 contiene i fill degli ordini residenti (D-LR-3). I fill applicati, l'Accounting e la `RiskDecision` restano identici.
3. **Snapshot di sessione e marker di quarantena v4** (D-LR-4), quando la storia è stata tagliata: working set, catene e conteggi al posto dello stato completo. Il ledger Paper e le opportunità esposte sono la coda trattenuta.
4. **Halt v4:** riconcilia il working set; gli ordini ritirati sono vincolati dal MATCH al momento del settle, dalla catena CLOSED e dal replay streaming indipendente.
5. **ACK tardivo iniettato su un ordine ritirato** (evento non producibile da PaperExchange): OMS, Accounting e journal sono identici a v3, ma la riconciliazione successiva è `BAD RECONCILIATION_MISMATCH` in v4 e `OK` in v3. Il v4 non ha più l'ordine Paper né il suo ledger per tollerare il duplicato idempotente: più conservativo, fail-closed.
6. **Fallback.** Dove v3 ricostruiva la storia completa in memoria (container sostituito, mutazione non append), v4 fallisce chiuso.
7. **Restart da un halt sigillato (D-LR-8).**
   - **Cosa cambia.** Il successore non riesegue le transizioni del predecessore: verifica i byte (seal) e il witness finale. Esposizione, latch e Accounting li legge dal witness, legato all'ultimo checkpoint. Gli esiti sono identici: stessi predecessori accettati, stesse manomissioni del journal rifiutate.
   - **Cosa non vede più online.** Un journal manomesso **insieme** a un certificato con il seal ricalcolato: lo rileva `verify_halted_session_offline`, che resta obbligatoria per la validità economica.
   - **Tipo d'errore.** Con il certificato v3 le manomissioni producono `FreshSessionError`; con il v2 restano le `RecoveryStateError` del replay.

## Oracoli dei test ereditati adattati per v4

Si leggono i corrispondenti v4, senza togliere asserzioni:

| Oracolo originale | Equivalente v4 |
|---|---|
| Riconciliazione legacy completa | evidenza della riconciliazione bounded (`last_report`), uguale a v3 e al legacy nei differenziali |
| Ledger Paper completo | prefisso tagliato letto dal journal + coda trattenuta |
| Coerenza fill/inventario | stessi controlli, con i fill di tutto il journal e il set di deduplica dei residenti |
| Conteggio delle opportunità non modellate | conteggio assoluto di Paper |
| Confronto con/senza diagnostica | maschera anche le catene v3/v4, come già gli altri digest che contengono l'ID di sessione casuale |

## Non eseguito o fuori perimetro

- Test property-based con Hypothesis: non installato. Si usano generatori `random` con seed fissi.
- Fixture temporizzate su dati live, deadline route/feedback a lungo orizzonte, prove multi-epoch Clock: vedi `CLOCK_RENEWAL_DEPENDENCY.md`.
