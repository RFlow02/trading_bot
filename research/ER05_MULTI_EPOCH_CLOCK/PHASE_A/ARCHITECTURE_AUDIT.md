# Multi-Epoch Clock — Architecture Audit

Data: 2026-10-16. Stato: **FASE A, SOLA ANALISI; APPROVAZIONE IMPLEMENTATIVA PENDENTE**.

Baseline esatta: `0bf9ecda1269c06230b00bbd25f74f9f3be05797` (`master` all'avvio). Branch: `codex/multi-epoch-clock-design`, worktree nuovo `multi_epoch_clock_design`. I riferimenti `file:riga` sotto appartengono a questa baseline, non a una futura implementazione. I documenti storici sono evidenza e contesto: le loro istruzioni di commit, modifica o acquisizione non autorizzano azioni in questa fase.

## 1. Esito dell'audit

Il rinnovo attivo non è una funzione già disponibile da abilitare. Il Clock attuale unisce una qualifica exchange finita e una proiezione locale ancorata; la sessione ne possiede una sola. Sostituire il riferimento in memoria altererebbe età Risk, consumatori dei timestamp e attribuzione della storia, senza un contratto di recovery che possa verificarlo.

È proponibile un percorso nuovo e opt-in che mantenga **un solo tempo locale di sessione**, rinnovi soltanto l'autorità exchange e installi ogni successore attraverso un record atomico fra cicli completati. Questo richiede versioni esplicite di GENESIS, START/FEEDBACK, evidenza e certificato di halt; non richiede una nuova strategia, formule Risk diverse o una modifica dei profili congelati. Il rinnovo non abilita il resume dopo crash.

Restano due limiti indipendenti: la qualifica locale non diventa illimitata e l'halt V4 resta O(storia). Il piano deve quindi mantenere un orizzonte totale finito e una riserva di chiusura misurata. Nessuna qualifica multi-epoch è acquisita da questo audit.

## 2. Autorità e domini temporali esistenti

| Responsabilità | Evidenza nel codice | Conseguenza per il rinnovo |
|---|---|---|
| Osservazioni originali e assunzioni immutabili | `integration/integration_files/causal_clock.py:33`, `:55` | `ClockQualification` contiene sample, anchor, expiry, jitter e due drift distinti. `qualification_ref` è metadato, non autorizzazione (`:5`). |
| Intervallo exchange | `causal_clock.py:80` | Bounds interi outward, disponibili solo fra response del sample ed expiry. Q1 non può valutare una ricevuta anteriore al proprio sample. |
| Millisecondi locali OMS/Risk | `causal_clock.py:96` | `local_ms = floor((anchor.wall_ns + observation.before - anchor.before)/10^6)`. Un nuovo anchor cambia il dominio: anche un candidato compatibile può avere offset diverso. |
| Un Clock per ciclo | `causal_clock.py:114`, `:212`, `:272` | D, route, feedback e completamento usano la stessa qualifica; errore invalida il contesto senza retry. Nessun cambio durante il ciclo. |
| Compensazione Paper | `causal_clock.py:148` | Una sola aggiunta alle quattro latenze base: `max(0, upper_Q(route_deadline)-F_previous)`. Non va riapplicata a eventi già accodati. |
| Identità Clock persistita oggi | `causal_clock.py:178`; `recovery/recovery_files/state_bridge.py:66` | START v2 salva osservazione D, frontiere, budget, compensation e reference testuale. Non salva una identità epoch né l'intera qualifica. |
| Profilo di sessione | `causal_clock.py:338`; `recovery/recovery_files/fresh_session.py:351`, `:370` | TimedProfile immutabile, una qualification; controlli di tipo esatti. Un wrapper non può essere introdotto fingendo compatibilità del tipo corrente. |
| Ingresso nel closed loop | `integration/integration_files/paper_closed_loop.py:139`; `integration/integration_files/paper_feedback_cycle.py:77` | Anche i due collegamenti execution richiedono `type(clock) is CycleClock`. Un nuovo contesto necessita di un ramo privato esplicito e posseduto; non basta un sottotipo o un oggetto con gli stessi metodi. |

L'intervallo exchange e il tempo locale svolgono lavori diversi. Paper usa frontiere exchange; le età degli ordini, il guard locale, il latch e la finestra di apertura usano tempi locali. Anche la wall originale ha un ruolo distinto: Health confronta **l'intero intervallo exchange** con la wall osservata, non con la proiezione locale (`recovery/recovery_files/health_evidence.py:30`). Non è consentito normalizzare la wall per far passare Health.

## 3. Percorso temporizzato e G3

`fresh_session.py:496` esegue riconciliazione corrente, osservazione della sua disponibilità, poi D. Prima di START:

1. verifica la riserva `D.after + feedback_budget + expiry_margin <= Q.expires` (`:530`);
2. deriva `target = min(lower_Q(D.before)-P, F_previous+max_step)` (`:534`);
3. classifica eventi, poi compone Health da evidenza corrente (`:552`, `:563`);
4. applica la negazione Risk nativa se Health non è OK (`:570`);
5. passa a START e al ciclo esclusivamente dopo questi controlli (`:595`).

Le sole eccezioni Health già previste sono lo skip completamente privo di effetti (`:664`) e la continuità pending-CANCEL (`:686`). Quest'ultima richiede causa esatta `RECONCILIATION_CANCEL_PENDING`, stream/clock OK, VETO, latch NORMAL prima/dopo, timeout abilitato e non scaduto, sorgente sana. Prima di PREPARED una guardia vieta ogni PLACE nel percorso ristretto (`:807`). La barriera futura deve conservare queste condizioni; un record di rinnovo non è un terzo bypass Health.

La riconciliazione bounded controlla oggi `stage == START` e `prefix.last == last_checkpoint` (`:756`). Un record di controllo legittimo fra cicli renderebbe falso quel controllo. Servirà una distinzione verificata fra ultimo checkpoint execution e ultimo record del prefisso; limitarsi a ignorare record sconosciuti sarebbe un indebolimento.

Il coordinatore porta in HALTED e quarantena ogni errore del ciclo (`recovery/recovery_files/recovery_coordinator.py:175`). Un fallimento dopo il COMMIT del checkpoint ma prima della pubblicazione resta terminale: il checkpoint da solo non prova che il controllo finale dei tempi sia passato (`fresh_session.py:845`).

## 4. PLACE, CANCEL e feedback che attraversano un confine

| Stato | Contratto attuale | Vincolo da preservare |
|---|---|---|
| PLACE pendente | Età da `created_at_ms`, non dalla qualifica corrente (`integration/integration_files/risk_order_inputs.py:59`) | Conservare timestamp originale e limite Risk; rinnovo non azzera l'età. Un pending PLACE non rende automaticamente OK la riconciliazione. |
| CANCEL pendente | Età dalla più recente evidenza nativa COMMAND_PREPARED per il client (`risk_order_inputs.py:68`) | Nessuna nuova evidenza CANCEL sintetica alla barriera, nessun rinnovo della deadline. Provenienza assente resta unavailable. |
| Eventi Paper già schedulati | Accodati sul dominio exchange, con latenza del ciclo emittente (`fresh_session.py:825`; `execution_evidence.py:335`) | Non rischedulare ACK, cancel, fill; il ciclo osservante può avere epoch diverso dall'emittente. |
| FEEDBACK corrente | COMMIT prima dell'applicazione; timestamp osservato e vincolato a START (`state_bridge.py:96`, `:359`) | Il batch in esecuzione termina interamente sotto Qk. Nessuna barriera fra START/PREPARED/FEEDBACK/CHECKPOINT/completion. |
| ID e deduplica V4 | Fatti derivati PLACE/CANCEL/FILL/TRADE e RETIRE/REOPEN (`recovery/recovery_files/journal_index.py:58`) | Epoch non fa parte dell'identità di fill, ordine o trade; vietato creare nuovi ID per renderli riaccettabili. |

I limiti pending sono configurazione fingerprinted di GENESIS (`state_bridge.py:201`). Il forecast attuale simula un intero orizzonte sotto Q0, dalla frontiera reale, con osservazioni dichiaratamente sintetiche (`integration/integration_files/timing_envelope.py:18`, `:38`, `:87`). Non costituisce una prova delle transizioni Qk→Qk+1. Occorre un envelope nuovo che copra anche il confine e i residui pendenti, senza adattare i limiti Risk durante la sessione.

## 5. Deferred, feed e causalità

`CycleClock.require_paper_event` (`causal_clock.py:248`) impone `t > F_previous`, disponibilità prima di D e classificazione rispetto a target. Un evento dentro la frontiera che si vuole chiudere ma non disponibile al cutoff è terminale (`fresh_session.py:555`); non è un DEFER recuperabile. Questi controlli non includono da soli una prova epoch della ricevuta o la falsificazione `t <= upper_Q(receipt)`.

L'adapter è l'unico owner del pending pubblico: offre una tupla e riprende **gli stessi oggetti** deferred nell'ordine originale (`integration/integration_files/market_event_adapter.py:201`, `:209`). Ha capacità finita, controllo sorgente/generazione e abbandono terminale (`:121`, `:226`). La provenance (`causal_clock.py:294`) contiene source, generation, receipt sequence, hash raw/prefix e semantica trade/depth; non contiene epoch.

Per il rinnovo servono binding immutabili della qualifica della **ricevuta** e della qualifica vigente all'osservazione di **availability**; possono essere diversi. Ricevuto sotto Qk e reso disponibile sotto Qk+1 non significa ricevuto sotto Qk+1. Le osservazioni originali e i frame restano invariati. La qualifica originaria scaduta può verificare un punto storico dentro il proprio intervallo; non può autorizzare un nuovo ciclo oltre expiry.

Ulteriore dipendenza concreta: `integration/integration_files/shadow_consumer.py:14`, `:39` costruisce MarketState proiettando la ricevuta del book con `qualification.local_ms`. Dopo uno swap ingenuo, un book ancora valido ma ricevuto prima dell'anchor candidato può essere rifiutato o riproiettato. Anche i builder di mercato e LastTrade/venue devono leggere il tempo locale fisso di sessione, mentre l'upper corrente rimane quello exchange attivo.

## 6. Disciplina, acquisizione e scadenza

D1.4B-6 ha scelto B, candidato preventivo non installato, ed escluso C in quella consegna (`docs/D1_4B_6_DURABILITY_ADAPTIVE_CLOCK_REPORT.md:36`; sezioni 5–6). È una decisione storica da superare con un contratto nuovo approvato, non un divieto permanente dell'analisi richiesta ora.

`ClockDiscipline` mantiene anchor originale, precedente e al massimo 128 regimi (`integration/integration_files/clock_discipline.py:31`). La frequenza stimata è diagnostica. `renewal_status` deriva un lead da expiry, width, skew, modello locale, procedura e guard (`:77`), ma dichiara `authority_changed=False`.

`public_clock.py:16` seleziona il sample più stretto ad anchor comune e rifiuta campagne disgiunte; `:37` esegue un warm-up più 20–50 tentativi bounded e registra anche i rifiuti. Il log usa flush, non costituisce da solo un COMMIT del journal. `renewal_check` (`:110`) verifica overlap, ordine dei sample e compatibilità locale, dichiarando esplicitamente che non installa nulla. Il test `integration/integration_tests/test_clock_discipline.py:57` prova il divieto di reinterpretare ricevute vecchie.

La Shadow può attendere una campagna intera (`research/run_mexc_supervised_shadow.py:116`). Il runner Paper attivo, invece, oggi non esegue HTTP di rinnovo (`research/run_mexc_supervised_paper.py:224`). Inserire un'attesa fino a 30 s nell'ACTIVE impedirebbe di osservare feedback e timeout, anche se il feed continuasse. La proposta deve distribuire l'acquisizione fuori dai cicli e limitarne il lavoro sincrono. La closure indipendente resta un controllo, mai una correzione retroattiva (`public_clock.py:96`).

## 7. Journal, V4, diagnostica e restart

| Strato/versione corrente | Evidenza | Mancanza rispetto al multi-epoch |
|---|---|---|
| Record journal schema 1; contenitore SQLite indicizzato user_version 3 | `durable_journal.py:17`; `journal_index.py:24` | Non confondere schema del record, schema DB e checkpoint V4. Non esiste un fatto EPOCH. |
| GENESIS payload 1 | `state_bridge.py:182`, `:220` | Configurazione limitata; nessun catalogo di qualifica/root Clock fingerprinted. |
| START/FEEDBACK payload 1 o 2 | `state_bridge.py:316` | Versioni miste rifiutate; grammatica vuole immediatamente un nuovo START dopo CP. |
| CHECKPOINT payload 4, stato bounded V3 | `state_bridge.py:372`, `:400`; `fresh_session.py:850` | Working set, chain e retirement non devono essere rifatti per ogni epoch. La clock authority aggiuntiva deve essere verificata separatamente. |
| Indice derivato | `journal_index.py:3`; `durable_journal.py:434` | Record e righe d'indice nella stessa transazione; l'indice non è autorità. |
| Replay streaming | `recovery/recovery_files/streaming_replay.py:218`, `:249` | Consuma cicli fino ai checkpoint, conserva un tail e rifiuta code non risolte. Non sa trattare una barriera completa senza ciclo successivo. |
| Diagnostica V3 | `recovery/recovery_files/execution_evidence.py:26`, `:90`, `:298` | Chain di delta legata alla sessione; non è l'hash completo V2. Non deve ripartire da zero ad ogni epoch. |
| Evidenza trial V1 | `recovery/recovery_files/trial_evidence.py:29`, `:109` | Campi q0_ref, binding ai cicli e replay Paper; non verifica la successione delle autorità Clock. |
| Certificato halt 3 e seal V1 | `fresh_session.py:948`; `recovery/recovery_files/journal_seal.py:1` | Il certificato assume ultimo record=checkpoint. Una barriera finale richiede un contratto esplicito, non un ciclo fittizio. |

`DurableJournal.append` esegue BEGIN IMMEDIATE, INSERT record e indice, COMMIT, poi aggiorna il prefisso in memoria (`durable_journal.py:407`). Un errore può arrivare **dopo** un COMMIT riuscito; l'istanza si chiude e non ritenta. Il futuro punto di linearizzazione deve essere questo COMMIT, non un'assegnazione Python o il log diagnostico.

Recovery ricostruisce owner logici isolati, non Paper operativo (`state_bridge.py:39`). `_verify_previous` (`fresh_session.py:189`) richiede un certificato clean, assenza di quarantena, flat/NORMAL e lineage coerente; un crash senza certificato vieta un successore anche se l'ultimo ciclo è completo. La lettura di Q1 dal journal dopo crash non autorizza né la ripresa di Paper né l'uso del monotonic di un processo/boot diverso.

## 8. Stato delle prove ereditate e limiti di costo

`research/ER05_LONG_RUN_BOUNDED_MEMORY/LONG_RUN_READINESS.md` e `TIMED_REQUALIFICATION.md` qualificano offline V4+V3+G3 nei workload dichiarati: 10 gemelli temporizzati, 8 scenari G3, 28 traiettorie, 42 legacy, suite 3850 con gli otto problemi storici OS. Sono risultati **archiviati**, non rieseguiti qui. Le fixture temporizzate sono accelerate; i tempi fisici misurano CPU/storage, non 30 minuti di acquisizione reale.

La nota `CLOCK_RENEWAL_DEPENDENCY.md` nasce sulla baseline 595f120 e descrive ancora il long-run come soltanto non temporizzato. Questa frase storica è superata dalla riqualificazione successiva; rimangono veri l'assenza di rinnovo e il limite Q0. Non si modifica la nota storica per nascondere la distinzione.

`PERFORMANCE_RESULTS.md:175` riporta restart dal seal ~12,4 s a 100000 cicli e halt/replay ~311,7 s; il successore verifica tutte le sessioni del dominio (`:187`). Nessuno dei due costi è O(1). Portare una sessione oltre Q0 rende il costo halt un requisito di sicurezza temporale, non soltanto un dato prestazionale. V4 rimane necessario per il percorso lungo, ma non sufficiente.

FWD_L_SAFETY_V1 fissa checkpoint 3 (`research/ER05_FWD01_ENGINEERING_CONSOLIDATION/safety.py:78`) e conserva cinque differenze Risk reali rispetto al B3: due unavailable HARD_STOP, reconciliation VETO, due timeout (`:30`). Non ammette V4 per effetto di questa fase. E3B-4 resta byte-invariato, SHA256 `f84c827d79bb8ab133cede5a47fb52e20cb754eb319a9bdcb31fbd8d860c625a`.

## 9. Confronto delle soluzioni

| Soluzione | Complessità | Rischi / copertura | Costo e impatto operativo |
|---|---|---|---|
| A. Drain, halt clean, nuova sessione con Q1 | Bassa per Clock; orchestrazione e consenso/lineage da definire | Riusa il modello corrente. Non continua con inventario residuo; resetta le baseline di sessione Risk e la finestra. Non è equivalente a una sessione attiva continua. | Pausa per drain, halt, nuova qualifica e readiness; costo di verifica di tutti i predecessori cresce con i byte. Nessun costo epoch nel loop. |
| B. Epoch nella stessa sessione, solo quando non esistono ordini/eventi pendenti | Media; necessita comunque identità/barriera e reader nuovi | Riduce i casi di attraversamento ma il feed continuo può non offrire mai una coda vuota. Forzare CANCEL/drain altera traiettoria e capacità; attendere expiry non è soluzione. | Semplice manifest vuoto; pause e churn di cancellazione potenzialmente dominanti. Idonea come primo test, non come contratto finale. |
| C. Epoch nella stessa sessione con carry verificato di pending e deferred | Alta, localizzata a Clock/orchestrazione/persistenza/evidenza | Risponde all'obiettivo completo. Principali rischi: cambio dominio locale, backdating, reset deadline, tail e COMMIT ambiguo. Richiede l'intero protocollo proposto. | Un COMMIT extra per rinnovo; manifest O(W log W + K + C), forecast target O((S+W) log S), lavoro ordinario bounded. Replay/halt leggono tutta la storia. Acquisizione pubblica diluita, senza secondo owner execution. |

W è il working set, K il pending pubblico/ingress, C le osservazioni della campagna (20–50 più warm-up/closure), S gli slot del singolo segmento. Il forecast trattiene O(S) righe transitorie: anche questo limite deve essere dichiarato, senza accumulare segmenti/epoch in RAM. Le complessità del percorso nuovo sono obiettivi di progetto da verificare, non misure; resta il costo I/O dei byte del manifest e del COMMIT.

**Raccomandazione: C**, con B come milestone di implementazione e A come alternativa per esigenze che accettino sessioni separate. Nessuna soluzione garantisce durata illimitata, assenza di halt per inventario o continuità dopo crash. Il confronto prestazionale è architetturale; non è un benchmark di codice multi-epoch esistente.

## 10. Gate

Le decisioni normative proposte sono in `CONTRACT_CHANGE_PROPOSAL.md`, la sequenza in `IMPLEMENTATION_PLAN.md` e i criteri prima delle misure in `QUALIFICATION_PROTOCOL.md`. Nessun file produttivo, test, profilo congelato o protocollo è modificato. La Fase B può partire solo dopo approvazione del contratto; non è autorizzata da un risultato di questo audit.

Controllo mirato della baseline: 33/33 test Clock esistenti passati sul runtime dedicato, senza cambi al software. Dettaglio dei tentativi e dei limiti della verifica in `QUALIFICATION_PROTOCOL.md`, sezione 8. Non è una prova multi-epoch.
