# CLOCK_RENEWAL_DEPENDENCY — prerequisito separato per sessioni live lunghe

Baseline `595f1200bda1d2e3d2f6463c1dc7503d87e3a0d9`. Questa è soltanto una nota di dipendenza: niente di quanto descritto è implementato in questo task.

## Perché è un prerequisito

Una sessione temporizzata supervisionata è autorizzata da **una sola** qualifica Clock Q0 (`ClockQualification`), per tutta la sua durata. Il codice lo impone in due punti:

- `fresh_session._timed_preflight` controlla prima di ogni decisione che `decision.monotonic_after_ns + (feedback_budget_ms + expiry_margin_ms)` non superi `qualification.expires_monotonic_ns`. Se lo supera, l'esito è `QUALIFICATION_EXPIRING`: il ciclo viene saltato o la sessione si ferma.
- Prima dell'avvio, `supervised_trial.TrialTiming.required_q0_ms` esige che la validità residua di Q0 copra:
  - finestra di apertura e drain;
  - feedback e margine di expiry;
  - shutdown e closure;
  - un margine di sicurezza.

Una volta esaurita Q0, una sessione non può proseguire. Il rinnovo attivo multi-epoch (Q0→Q1→…) è stato valutato in `docs/D1_4B_6_DURABILITY_ADAPTIVE_CLOCK_REPORT.md` come **opzione C** ed è stato **rifiutato**. Era stata scelta l'opzione B: un candidato preventivo che non estende l'autorità della sessione.

La conseguenza è indipendente da qualsiasi lavoro sulla memoria. Anche con un costo per ciclo perfettamente limitato, una sessione **temporizzata** non può superare la validità di una singola Q0 e del suo envelope di deriva.

## Cosa manca (dal rifiuto dell'opzione C)

1. **Identità di epoch durevole.** Ogni record di ciclo dovrebbe dichiarare l'epoch Clock che lo autorizza (Q0, Q1, …), versionata e legata al GENESIS e alla lineage della sessione.
2. **Barriera atomica di transizione.** Il passaggio Qk→Qk+1 deve avvenire tra due cicli riconciliati, con un record durevole (WAL/FULL COMMIT) che sia l'unico punto da cui il nuovo epoch diventa autorevole. Non basta un overlap di intervalli né un reanchor implicito.
3. **Binding degli eventi deferred.** Gli eventi DEFER ammessi sotto Qk e consumati sotto Qk+1 devono restare legati al Clock che ne ha certificato la disponibilità (`available ≤ D`). Un nuovo candidato non deve poter reinterpretare ricevute anteriori; i test D1.4B-6 lo verificano già.
4. **Intenti e ordini pendenti.** PLACE/CANCEL emessi sotto Qk con ACK o cancel ancora pendenti al momento della transizione richiedono:
   - una regola esplicita per le età (`pending_new`, `cancel_pending`) e le deadline calcolate su Qk;
   - una regola per la loro continuità sotto Qk+1.
5. **Replay e restart della transizione.** Halt, crash e restart a cavallo della barriera devono:
   - ricostruire senza ambiguità quale epoch governava ciascun ciclo;
   - rifiutare una transizione incompleta, fail-closed.
6. **Prove multi-epoch.** Servono mutazioni e test avversariali specifici:
   - transizione tardiva, anticipata o fallita;
   - candidato disgiunto;
   - deriva oltre il modello;
   - crash tra il COMMIT della barriera e il primo ciclo del nuovo epoch.

## Contratti toccati (quando verrà progettato)

- `ClockQualification`, `CycleClock`, `TimedProfile` e la logica `QUALIFICATION_EXPIRING`.
- `TrialTiming.required_q0_ms` e il piano `FWD_L_TIMING_V1`, che oggi deriva l'intero orizzonte da una sola Q0.
- Schema dei record START (clock della decisione) e GENESIS (dichiarazione di epoch). Servirebbe una nuova versione di payload; nessuna migrazione silenziosa.
- Envelope dei timeout Risk derivati da forecast (`pending_new_timeout_ms`, `cancel_pending_timeout_ms`).
- Health (`clock_health`, skew exchange) per la transizione.
- Evidenza del trial: `trial_evidence` deve registrare l'epoch per ogni riga.

## Relazione con questo task

- `ER05_LONG_RUN_BOUNDED_MEMORY` riguarda soltanto memoria, latenza e restart di STARK nel tempo, ed è misurato con **cicli accelerati non temporizzati**.
- Un verdetto `LONG_RUN_OFFLINE_QUALIFIED` attesterebbe che il costo ordinario non cresce con la storia nel workload dichiarato. **Non** attesterebbe l'idoneità a sessioni live o Paper temporizzate più lunghe della validità di una singola Q0.
- Finché questa dipendenza resta aperta, nessun documento di questa directory deve presentare la scalabilità della memoria come idoneità a sessioni lunghe in tempo reale.

## Stato

**APERTA.** Richiede un task dedicato, con:

- una propria decisione di contratto;
- una propria qualificazione: acquisizione pubblica, closure, test multi-epoch;
- un'autorizzazione esplicita prima di qualsiasi sessione su dati live.
