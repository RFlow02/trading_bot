# Multi-Epoch Clock — B0, freeze del contratto implementativo

**Data:** 2026-10-16.
**Baseline:** `master` = `0bf9ecda1269c06230b00bbd25f74f9f3be05797`.
**Branch / worktree:** `multi-epoch-clock` / `trading_bot_mec`.

**Approvazione.** Il messaggio dell'utente del 2026-10-16 ("Procedi con l'implementazione e la qualificazione del Clock Multi-Epoch […] partendo dalla proposta architetturale già preparata") approva come insieme D-MEC-1…7 di `PHASE_A/CONTRACT_CHANGE_PROPOSAL.md`, con soluzione C e milestone B0–B6/C. La proposta è copiata **senza modifiche** in `PHASE_A/` (4 file, SHA256 identici all'originale nel worktree Codex `multi_epoch_clock_design`, che resta intatto).

**Vincoli invariati:**
- E3B-4 (`f84c827d…c625a`, verificato);
- FWD_L_SAFETY_V1 e FWD_L_TIMING_V1;
- Risk Engine, modello Paper, strategia;
- nessuna operazione live, nessun merge su master.

## 1. Versioni e nomi riservati (D-MEC-2)

| Oggetto | Valore |
|---|---|
| Contratto | `clock_contract = "STARK_MULTI_EPOCH_CLOCK_V1"` in GENESIS |
| Contenitore SQLite | `user_version = 4`, stessa DDL dello schema 3 (indice con `TRADE`); solo journal nuovi; dispatch esplicito 1 / 3 / 4 |
| GENESIS | payload `version = 2` (configuration: `clock_contract`, `local_clock`, `clock_policy`, `q0`, `clock_root`, `checkpoint_version = 4`) |
| START / FEEDBACK | payload `version = 3` (v2 + `epoch_index`, `epoch_id`, `clock_chain`; il primo START dopo una barriera aggiunge `barrier`) |
| Barriera | `CLOCK_EPOCH_TRANSITION`, payload `version = 1`, solo fra cicli; nessuna riga d'indice |
| CHECKPOINT | invariato: payload 4 / stato V3 (il prefisso copre anche le barriere) |
| Trial evidence | `STARK_TRIAL_EVIDENCE_V2` (righe con epoch e catena); diagnostica `STARK_EXECUTION_DIAGNOSTICS_V3` invariata |
| Halt | certificato `version = 4`, seal `STARK_JOURNAL_SEAL_V2` (separatore di dominio nuovo) |
| Domini hash | `STARK/CLOCK/ROOT/V1`, `STARK/CLOCK/EPOCH/V1`, `STARK/CLOCK/CHAIN/V1`, `STARK/CLOCK/MANIFEST/V1` |

## 2. Tipi (D-MEC-1) — `integration/integration_files/epoch_clock.py`

| Tipo | Contenuto | Note |
|---|---|---|
| `SessionLocalClock` | anchor A0, `wall_monotonic_tolerance_ns`, `local_drift_ppm` (obbligatorio), `horizon_monotonic_ns` | `local_ms` e `local_anomalies` con le **stesse formule** di `ClockQualification` |
| `ExchangeEpoch` | indice k, `ClockQualification` Qk così come acquisita (sample + proprio anchor di selezione + expiry + assunzioni), `campaign_sha256`, `previous_epoch_id` | `exchange_interval` è esattamente quello di Qk |
| `EpochQualification` | (SessionLocalClock, ExchangeEpoch): la vista del ciclo | stessa interfaccia letta da CycleClock / Health / venue; locale sempre A0, exchange Qk |
| `ClockAuthority` | epoch attivo, catena, timeline delle installazioni, cache bounded dei descriptor | mutabile solo dalla barriera della sessione |
| `EpochCycleClock` | logica di `CycleClock` condivisa in una base privata; ammette solo `EpochQualification` | `CycleClock` resta il tipo esatto legacy; nessun sottotipo di `CycleClock` |
| `EpochTimedProfile` | local clock, Q0, policy, budget, sampler | `TimedProfile` invariato |

**Equivalenza Q0-only.** Con A0 = anchor di Q0, `EpochQualification(Q0)` produce gli stessi `local_ms`, intervalli, anomalie ed expiry di Q0: è verificato da test su input casuali.

**Gate di tipo.** Il ciclo chiuso e il feedback accettano `EpochCycleClock` solo dal ramo privato (`_run_paper_closed_loop_step(..., clock_type=EpochCycleClock)`). Le firme pubbliche e i controlli `type(clock) is CycleClock` restano invariati.

## 3. Precisazioni di implementazione (dentro D-MEC, non nuove deviazioni)

1. **Binding di ricevuta e availability (D-MEC-5).**
   - **Derivazione.** Il binding di un'osservazione è l'epoch la cui finestra di installazione la contiene: `[complete_k.after, ready_{k+1}.before)`. È derivato dalla timeline durevole delle barriere: stesso risultato online e al replay.
   - **Ambiguità.** Un'osservazione che cade dentro la finestra `[ready.before, complete.after]` di una barriera è ambigua e viene rifiutata.
   - **Dove non si salva.** Il binding non è salvato nel `TimedMarketEvent`: `inputs_digest` lo serializza per intero, e il digest legacy cambierebbe.
   - **Dove si salva.** È registrato nelle certificazioni del manifest della barriera (eventi deferred) e nell'evidenza V2.
   - **Controllo.** Sul percorso nuovo ogni evento verifica `exchange_ms <= upper_Q(receipt)(receipt.after)` con l'epoch della ricevuta.
2. **Acquisizione.** Offline, la campagna del candidato usa la selezione nativa (`select_clock`: punto comune, nessuna media, disaccordo terminale) su osservazioni sintetiche dichiarate, raccolte un passo alla volta fra i cicli (mai dentro D→completion). Nessuna HTTP reale: il livello D resta escluso.
3. **Riconciliazione bounded.** Il controllo `prefix.last == last_checkpoint` diventa: ultimo record = ultimo checkpoint, oppure l'ultima barriera verificata la cui prova copre quel checkpoint, con soli record di controllo contigui dopo di esso. Ogni altro record dopo il checkpoint resta `RECONCILIATION_UNRESOLVED`.

## 4. Capacità e limiti (D-MEC-6), congelati nel piano `STARK_MULTI_EPOCH_OFFLINE_PLAN_V1`

- `max_epochs`, `max_total_cycles` e `max_session_duration_ms` sono finiti e persistiti in GENESIS; Qn non li incrementa.
- Il manifest della barriera è limitato a `max_manifest_orders` / `max_manifest_events` / `max_transition_bytes`, verificati prima dell'append.
- Il catalogo dei descriptor è limitato a `max_epochs`; non esistono mappe per epoch o per ciclo storico.
- La riserva di stop è `S = drain_bound + halt_replay_bound + shutdown + closure + margin`, con valori dichiarati nel piano prima della campagna C.

## 5. Mutazioni congelate (protocollo §5)

install-before-COMMIT; skip della prova completion; retry su COMMIT ambiguo; epoch rimosso da START; record di controllo sconosciuto ignorato; reset di A0 / età / chain V3 / dedup; upper della ricevuta calcolato con l'epoch corrente; MATCH reso UNAVAILABLE; PLACE ammesso in G3; expiry o closure ignorati; limite RAM o riserva di stop bypassati; witness ricalcolato senza clock root; schema ignoto accettato.

## 6. Ordine dei lavori

B1 tipi e identità → B2 persistenza e reader → B3 barriera senza pendenti → B4 carry → B5 piano, forecast e acquisizione → B6 evidenza → C qualifica. Ogni milestone ha test propri e la suite completa. Il profilo FWD-L V4 + V3 (`FWD_L_SAFETY_V2`) è un branch separato (`fwd-l-v4-profile`). L'integrazione avviene in un terzo branch solo dopo entrambe le qualifiche.
