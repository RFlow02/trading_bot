# Multi-Epoch Clock — Implementation Plan

Data: 2026-10-16. Baseline: `0bf9ecda1269c06230b00bbd25f74f9f3be05797`.
Stato: **PIANO SUCCESSIVO AL GATE; NESSUNA IMPLEMENTAZIONE AUTORIZZATA**.

La Fase A termina con i quattro documenti di questa directory. Il piano sotto rende concreta l'approvazione richiesta: soluzione C e decisioni D-MEC-1…7 di `CONTRACT_CHANGE_PROPOSAL.md`. Non include acquisizioni live, dipendenze nuove, merge o modifiche a profili congelati.

## 1. Ordine di lavoro e criteri di uscita

| Milestone | Lavoro proposto | Verifica necessaria per procedere |
|---|---|---|
| B0. Freeze del contratto | Dopo approvazione, verificare baseline e modifiche concorrenti; registrare decisioni/versioni, inventario delle API e golden legacy. Fissare piano offline nuovo, capacità e budget. | Approvazione esplicita D-MEC; differenze consentite nominate; E3B-4 e profili storici hash-identici. |
| B1. Aritmetica e identità | Separare nel percorso opt-in tempo locale A0 ed epoch exchange; descriptor/canonicalizzazione/root; contesto immutabile per ciclo. Nessuna installazione attiva ancora. | Q0-only coincide con la baseline; forward-only dei sample, rounding, expiry, locali e regressioni; test di identità/sessione/dominio. |
| B2. Persistenza e reader prima del writer operativo | Contenitore 4, GENESIS 2, START/FEEDBACK 3, grammatica del record controllo, clock cursor streaming, certificato 4/seal V2. Aggiornare gli strumenti di ispezione e verifica. | Archivi costruiti validi/invalidi, rifiuto su reader vecchio, compatibilità su archivi vecchi; barriera finale senza ciclo e senza CP fittizio. |
| B3. Barriera senza effetti pendenti | Implementare validate→COMMIT→observe completion→install su owner seriale, in fixture piatta senza pending/deferred. Collegare prova completion a START/certificato. | Tagli e COMMIT ambiguo, fail-closed post-COMMIT, nessuna installazione prima del COMMIT, nessuna esecuzione dopo errori. Questa milestone è solo parziale. |
| B4. Carry execution e feed | Manifest bounded ordini/queue; binding receipt e availability; deferred, raw ingress, builder di mercato e venue sul local clock A0. G3 invariato. | Tutta la matrice pending/deferred, timeout, stale, source/generation e deduplica; nessun reset di deadline; oracle full-owners=V4 a ogni CP. |
| B5. Pianificazione e acquisizione | Nuovo piano segmentato, forecast confine+stop dalla frontiera reale, limiti Risk immutabili, raccolta pubblica simulata interleaved, closure indipendente e cancellation cleanup. | Nessuna HTTP dentro un ciclo; lateness/backlog/timeout avversariali; ogni segmento lascia stop reserve senza contare sul rinnovo successivo. |
| B6. Evidenza e diagnostica | Trial evidence V2 con epoch/chain per riga, replay causale Clock e Paper, chain diagnostica V3 continua, integrazione halt/restart. | Alterazione/rimozione di qualsiasi binding rilevata; metadati nuovi non mascherano una differenza economica. Nessun nuovo schema diagnostico V4 inventato. |
| C. Qualificazione offline | Campagne congelate secondo `QUALIFICATION_PROTOCOL.md`, misure fisiche CPU/storage, crash reali di processo, soak multi-epoch, differenziale legacy e mutazioni. | Tutti i criteri offline passati, dati grezzi e limiti riportati, zero nuove regressioni non spiegate. Review del diff e delle formule. |
| D. Gate sperimentale separato | Soltanto se richiesto e autorizzato in seguito: runtime/storage e piano approvati, acquisizione pubblica supervisionata, prove real-time e closure. | Qualifica limitata a quell'ambiente, senza equivalenza automatica a trading live o validità economica. Non autorizzata da B/C. |

Nessuna attivazione di default durante le milestone. In particolare, B3 non permette di dichiarare risolto il problema dei pending, e un soak accelerato di C non chiude D.

## 2. Mappa dei cambiamenti proposti

Questi sono punti da modificare in Fase B, non file modificati nella Fase A.

| Area / file | Responsabilità del cambiamento | Vincolo |
|---|---|---|
| `integration/integration_files/causal_clock.py`; eventuale modulo dedicato `epoch_clock.py` | Tipi opt-in, aritmetica condivisa senza divergere dalle formule native, SessionLocalClock ed EpochCycleContext | Lasciare tipo/comportamento/default legacy intatti; niente seconda coda o frontier. |
| `integration/integration_files/paper_closed_loop.py`, `paper_feedback_cycle.py`, `recovery/recovery_files/feedback_batch_journal.py` | Collegamento privato per il tipo Clock nuovo e FEEDBACK 3, con binding all'owner | Preservare firme pubbliche e gate di tipo legacy; nessuna autorizzazione tramite duck typing. PREPARED resta payload 1 e si lega all'epoch attraverso START. |
| `integration/integration_files/clock_discipline.py`, `public_clock.py` | Riutilizzo di selezione/guard puri; controller candidato separato dalla disciplina locale; raccolta bounded | Non rendere `renewal_check` legacy uno swap implicito; non resettare regimi e fault latch. |
| `recovery/recovery_files/fresh_session.py`, `recovery_coordinator.py` | Unica installazione posseduta, barriera, clock cursor, manifest e limiti, halt nuovo | Nessun setter pubblico di qualification e nessuna adozione di Paper storico. |
| `recovery/recovery_files/durable_journal.py`, `journal_index.py`, `journal_seal.py` | Dispatch contenitori 3/4, transazione unica, no-op dell'indice per controllo, seal V2 | Nessun ALTER di archivi esistenti; schema envelope 1 e vecchia DDL invariati. |
| `recovery/recovery_files/state_bridge.py`, `streaming_replay.py`, `history_inspection.py`, `sqlite_recovery.py` | Versioni nuove, grammatica fra cicli, ricostruzione authority, control tail, validazione prima del resume rifiutato | Non ignorare eventi ignoti; distinguere incomplete execution da control tail; streaming bounded. |
| `recovery/recovery_files/bounded_state.py` | Binding fra ultima proiezione execution e prefisso con soli controlli verificati | Stato/checkpoint V4, RETIRE/REOPEN, reject window e witness economici invariati. Nessun catalogo storico in RAM. |
| `integration/integration_files/market_event_adapter.py`, `shadow_consumer.py`, collegamenti delle osservazioni feed | Binding epoch originale e tempo locale A0 per ricevute, snapshot e availability; manifest pending/ingress | Nessun ritocco ai frame raw, book reducer, trade dedup o timestamp exchange. Auditare il thread effettivo del publisher prima di fidarsi della sezione senza yield. |
| `recovery/recovery_files/health_evidence.py`; collegamenti LastTrade/venue | Scelta esplicita del contesto attivo e guard locale di sessione nel percorso opt-in | Stesse soglie, reason code e cause G3; clock non OK resta terminale secondo policy. Non cambiare il Risk Engine. |
| `integration/integration_files/timing_envelope.py`, `recovery/recovery_files/supervised_trial.py` | Forecast segmentato e fallback, nuova policy di riserva, qk evidence | `required_q0_ms` e vecchio piano invariati; niente allargamenti runtime dei timeout. |
| `research/run_mexc_supervised_paper.py` o entry point opt-in separato | Orchestrazione candidato fra cicli, cancellazione/join, closure, limiti totali | Non introdurre HTTP nell'ACTIVE legacy; nessuna capacità privata; consenso eventuale nuovo legato al piano. |
| `recovery/recovery_files/trial_evidence.py`, `execution_evidence.py`, verifier streaming ricerca | Envelope V2 con chain Clock, ricostruzione degli input causali | Diagnostica V3 e chain degli ordini restano continue per sessione; opportunità non diventano fill. |
| Nuovi test `integration_tests`, `recovery_tests`, `research_tests`; harness dedicato | Oracoli indipendenti, manifest e crash probe offline | Non adattare test per accettare regressioni; nessuna modifica ai dati frozen per farli passare. |

La necessità di toccare un collegamento Health o il publisher non autorizza una modifica delle sue regole. Se la separazione non fosse attuabile senza cambiarle, fermarsi con una proposta aggiornata e un motivo concreto prima di procedere.

## 3. Dipendenze da chiudere prima della qualificazione

1. **Temporalità del publisher.** Dimostrare sul percorso reale dove nascono receipt e availability, come viene acquisito il binding attivo e perché non può apparire un'osservazione non attribuibile mentre il COMMIT blocca il consumer. Una supposizione sul thread non è una prova.
2. **Budget di confine.** Fissare dimensioni massime di working set, deferred/ingress e campagna; misurare il costo della barriera con quelle dimensioni. Un manifest contenente tutta la storia annullerebbe V4.
3. **Halt e storia totale.** Fissare max cicli/byte/epoch e riserva halt per il workload massimo, non solo a 1800 cicli. Se la riserva non entra nel segmento, ridurre l'orizzonte del piano. Non ottimizzare l'halt senza un nuovo gate.
4. **Forecast di stop.** Definire il bound di drain delle operazioni, mantenendo il fatto che inventario residuo può produrre HALT_NOT_CLEAN. Non promettere flat tramite operazioni economiche aggiunte.
5. **Profilo separato.** Il nuovo piano ammette esplicitamente V4+V3 e Clock multi-epoch; non riusa il nome o la validazione FWD_L_SAFETY_V1. Mantiene le policy G3 e tutti i controlli economici approvati; eventuali valori di timeout nuovi devono essere derivati, dichiarati e approvati prima di GENESIS.
6. **Reader e archivi.** Raccolta golden di versioni legacy realmente presenti, inclusi clean seal e archivi quarantinati. Compatibilità significa stessa accettazione/rifiuto, non rendere leggibili formati già rifiutati dalla baseline.

Queste sono obbligazioni per l'implementazione, non domande lasciate necessarie per completare la Fase A. I valori numerici del piano sperimentale non sono inventati dall'audit.

## 4. Sequenza di review

Ogni milestone produce diff circoscritto, test mirati, risultati grezzi e confronto con il freeze precedente. Dopo cambi produttivi rilevanti eseguire `python -B run_tests.py`, mantenendo i test live opt-in e confrontando per identità gli otto problemi storici OS. Ampliare i test quando cambiano rischi o emergono errori; non ripetere campagne identiche senza motivo.

Prima di C congelare hash di sorgenti, piano, runtime, script e input. La review deve coprire in particolare: root senza cicli di hash; version dispatch; COMMIT ambiguo; monotonic non esportato in una nuova autorità; persist-before-install; pending age non decrescente; finestra sticky; coverage di ogni record; bounded ownership e controllo finale post-COMMIT. Registrare se la review è autoreview o indipendente.

## 5. Rollback e criteri di arresto

Il rollback applicativo è disabilitare il nuovo opt-in **per sessioni future** e usare i percorsi legacy già qualificati. Una sessione multi-epoch non si converte in legacy, non perde record, non si reancora e non torna a Qk dopo il COMMIT. Conservare il reader capace di ispezionare gli archivi nuovi anche se il writer è disabilitato.

Fermare e riportare BLOCKED se: serve un reset Risk/latch/deadline, la catena Clock non è ricostruibile senza inferenze, si richiede una cache illimitata, manca una riserva di stop, un reader accetta un archivio nuovo ignorando metadati, un crash produce autorizzazione operativa o una regressione richiede di indebolire test/profili frozen. Il prossimo passo sarebbe un cambio di contratto spiegato e approvato, non una correzione silenziosa.

## 6. Stato della consegna A

Creati soltanto `ARCHITECTURE_AUDIT.md`, `CONTRACT_CHANGE_PROPOSAL.md`, questo piano e `QUALIFICATION_PROTOCOL.md`, nel worktree isolato. Nessun commit/push, merge, installazione o acquisizione live appartiene a questa consegna. Il gate richiesto dall'utente rimane aperto: **attendere approvazione prima di B0/B1**.
