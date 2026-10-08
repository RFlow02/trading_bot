# Stark Trading Bot — Recovery v1 / R0-B Contract Audit

Data: **8 ottobre 2026**, Europe/Rome. Repository: **RFlow02/trading_bot**.

Perimetro: **Paper offline, seriale, single-writer**. Audit architetturale **READ-ONLY**; questo documento archivia il report consegnato in chat e le definizioni canoniche M01–M12 fornite dall'utente. Non implementa Recovery né modifica i contratti frozen.

## 1. Verdetto, metodo e significato delle evidenze

**Verdetto R0-B: Recovery v1 non è attualmente certificabile. Un coordinatore esterno può coprire diverse responsabilità senza modificare i componenti frozen, ma non basta aggiungere un wrapper che salva i risultati dei cicli.**

I blocker principali sono il ripristino completo di Paper, l'atomicità durevole fra stato OMS/audit/dedup/Accounting/Risk, l'assenza di una fonte autorevole di reconciliation e i percorsi che possono emettere PLACE senza attraversare un Restart Gate.

**Non emerge una prova che modificare i frozen sia inevitabile per qualsiasi Recovery Paper possibile.** Emerge invece che:

- un Recovery basato su **checkpoint e ripristino diretto del runtime completo** richiede capacità pubbliche oggi assenti;
- una ricostruzione mediante **replay durevole completo** resta una possibilità da verificare, non una garanzia offerta dai test attuali;
- mantenere invariato il percorso Integration corrente impedisce di fornire reconciliation autorevole al Risk.

L'audit è rimasto READ-ONLY: nessuna scrittura, implementazione, esecuzione di test o commit durante l'analisi. Due impronte aggregate durante l'audit sui **331 file `.py`/`.md`** hanno restituito lo stesso hash. HEAD e stato Git non erano verificabili nella sessione READ-ONLY: le conclusioni dell'analisi riguardavano i sorgenti letti, senza attribuire loro automaticamente le SHA degli audit precedenti. La successiva verifica Git per l'archiviazione autorizzata è registrata in §10.

| Sigla | Significato |
|---|---|
| **C** | Evidenza direttamente osservata nel codice. |
| **T** | Comportamento delimitato dalle asserzioni di un test letto; test non rieseguito in questo audit. |
| **D** | Garanzia o gap dichiarato nei documenti di riferimento. |
| **P** | Condizione progettuale necessaria; capacità non implementata o non certificata. |

I documenti sono stati trattati come specifiche ed evidenze storiche. Le istruzioni operative di precedenti task presenti al loro interno non sono state interpretate come autorizzazione a implementare o modificare il repository.

Il freeze corrente accetta esplicitamente **Paper offline, seriale, per simbolo e in memoria**, escludendo Recovery: [RISK_V1_ACCEPTANCE.md, righe 3–9](RISK_V1_ACCEPTANCE.md#L3). Il documento OMS/Paper dichiara mancanti outbox, checkpoint atomico, ownership durevole e bootstrap: [OMS_PAPER_V1_ACCEPTANCE.md, righe 291–307](OMS_PAPER_V1_ACCEPTANCE.md#L291).

Il precedente “Risk mancante” nell'acceptance OMS va letto insieme all'addendum R2 e al successivo freeze Risk: **il veto esiste oggi; il Restart Gate durevole continua a non esistere**. Riferimenti: [addendum OMS, righe 540–549](OMS_PAPER_V1_ACCEPTANCE.md#L540), [acceptance Risk, righe 56–72](RISK_V1_ACCEPTANCE.md#L56).

Documenti di riferimento: [OMS_PAPER_V1_ACCEPTANCE.md](OMS_PAPER_V1_ACCEPTANCE.md), [RISK_V1_ACCEPTANCE.md](RISK_V1_ACCEPTANCE.md), [RISK_ENGINE_V1_SPEC.md](RISK_ENGINE_V1_SPEC.md), [AGENTS.md](../AGENTS.md). La specifica Risk esplicita proprietà funzionali del latch, assenza di persistenza e limite PENDING_NEW nelle [righe 462–508](RISK_ENGINE_V1_SPEC.md#L462); una specifica non costituisce da sola prova di implementazione.

I link ai sorgenti sono relativi alla cartella `docs`; gli intervalli e i nomi di funzione riportati identificano le evidenze della revisione verificata in §10. I frammenti `#L` servono alla navigazione dei file su GitHub; per i Markdown gli intervalli restano anche indicati nel testo.

## 2. Contract Capability Matrix

Gli identificativi delle fonti nella prima colonna sono riutilizzati nelle sezioni successive; i numeri indicano le righe del file collegato.

| Componente / fonte | Responsabilità e API pubbliche | Input → output | Side effects | Invarianti, failure semantics e limiti |
|---|---|---|---|---|
| **OMS** — [oms_engine.py](../oms/oms_files/oms_engine.py#L53) | `build_oms_plan`; `run_oms_cycle`. Diff desired/live, planning e preparazione. | DesiredOrderSet, store, tempo, budget/gate opzionali; nel ciclo anche generator/audit → piani e PreparedCommand. | Planner senza mutazioni; ciclo modifica generator, store e audit. | Gate sui PLACE READY prima del budget, righe 108–165. `place_gate=None` conserva legacy. Ciclo sequenziale, nessuna transazione o rollback, righe 203–256. |
| **PREP** — [command_preparer.py](../oms/oms_files/command_preparer.py#L17) | `ClientOrderIdGenerator.next_id`; `prepare_place_command`; `prepare_cancel_command`. | ExecutionCommand + owner locali → PreparedCommand. | Incremento ID; aggiunta PENDING_NEW; aggiornamento `cancel_pending`. | Identità dei retry conservata nell'oggetto preparato, righe 45–50. Nessun gate, budget, outbox o audit interno. Errori dopo consumo ID/mutazione possono lasciare stato parziale. |
| **STORE** — [order_store.py](../oms/oms_files/order_store.py#L7) | `add`, `update`, lookup client/exchange, `active_orders`, `rejected_since`. | OrderState → aggiornamento/lettura degli indici. | Due dizionari in memoria. | Termini immutabili, fill e tempi non regressivi, exchange ID stabile. Tutte le validazioni precedono le scritture; le scritture dei due indici sono comunque separate, righe 108–110. Nessun CAS, checkpoint o transazione. |
| **AUDIT** — [audit_trail.py](../oms/oms_files/audit_trail.py#L134) | `append`, `entries`, `entries_for_decision`, `resolve_response_decision_id`. | AuditEntry/ExecutionResponse → storia e correlazione della decisione. | Append a lista in memoria. | Tempo locale non decrescente, righe 138–152. Correlazione mediante COMMAND_PREPARED compatibile più recente, righe 199–215. Nessuna durability; receipt registrato non significa risposta applicata. Nessun tipo di entry Risk/outbox, righe 15–32. |
| **PAPER** — [paper_exchange.py](../paper_execution/paper_files/paper_exchange.py#L86) | `submit_place`, `submit_cancel`, `advance_to`, `process_aggressive_trade`, `get_order`, `invalidate_run`; proprietà clock/queue/failed. | Comandi, eventi e latenze → PaperOrder e risposte/batch. | Ordini, book, queue position, clock, eventi, contatori, trade dedup, causalità, failed. | Grid obbligatoria; quantità Paper limitate a 15 cifre significative. Advance/trade catturano BaseException e invalidano, senza rollback. Submission modifica ordine prima di schedulare due eventi. Nessun export/import completo, elenco autorevole completo o fill-history persistente. |
| **QUEUE/CLOCK** — [event_queue.py](../paper_execution/paper_files/event_queue.py#L16), [clock.py](../paper_execution/paper_files/clock.py#L1) | `schedule`, `peek_next`, `pop_next`; `now_ms`, `advance_to`. | Evento/tempo → evento schedulato o avanzamento. | Lista, sequence ID e tempo simulato. | Ordinamento `(scheduled_at_ms, priority, sequence_id)`; trade precede cancellazione nello stesso millisecondo. Append, incremento e sort separati, QUEUE 36–40. Nessun checkpoint/restoration pubblico della sequenza completa. |
| **ADAPTER** — [oms_paper_adapter.py](../paper_execution/paper_files/oms_paper_adapter.py#L48) | Factory, `route_prepared_command`, remapping; `LocalTimeGuard.accept/remap`. | PreparedCommand + Paper/latency → PaperOrder; risposta + tempo locale → risposta rimappata. | Routing modifica Paper; guard aggiorna ultimo tempo locale. | Retry riconosce ordine esistente con termini esatti, righe 123–151. Usa il clock Paper corrente per il primo submit. Nessun controllo Restart/Risk, nessuna ricevuta durevole. `failed` rifiuta anche retry no-op. |
| **RESP** — [execution_response_handler.py](../oms/oms_files/execution_response_handler.py#L38); **SM** — [order_state_machine.py](../oms/oms_files/order_state_machine.py#L166) | Handler raw/auditato; transizioni lifecycle e fill. | ExecutionResponse + store + frozenset → ExecutionApplyResult con nuovo dedup e `applied_fill`. | Handler modifica store; wrapper aggiunge receipt e state update. SM restituisce nuovi value object. | Unknown client rifiutato; fill prima dell'ACK supportato. Identità exchange verificata prima del no-op duplicate. Dedup per solo fill ID: nessun registro globale ID→payload. Store aggiornato prima della restituzione del dedup. |
| **ACCOUNT** — [accounting_engine.py](../accounting/accounting_files/accounting_engine.py#L26); **BALANCE** — [balance_engine.py](../accounting/accounting_files/balance_engine.py#L78) | `apply_maker_fill`, `apply_execution_result`, P&L e reservation/available balance. | AccountingState, ordine/fill, FeeSchedule → nuovo AccountingState o balance. | Nessuna mutazione del vecchio snapshot; il caller sostituisce il riferimento. | Accounting non possiede il dedup: `applied_fill=None` è no-op, ACCOUNT 93–96. Maker-only; fee già incluse in cash/cost/P&L. Saldi insufficienti/over-reservation rifiutati. Average cost/analytics mantengono precisione finita. |
| **RISK** — [risk_engine.py](../risk/risk_files/risk_engine.py#L34); **INPUTS** — [risk_inputs_builder.py](../integration/integration_files/risk_inputs_builder.py#L62) | `evaluate_risk`, `synthesize_error_decision`; composizione degli input. | RiskInputs + config → RiskDecision e `next_latch`. | Core puro; nessuna persistenza. | Latch solo in avanti; reconciliation OK conduce a REQUIRES_SAFE_RESTART, che resta HARD_STOP. Il builder forza health/reconciliation/skew a UNAVAILABLE(NOT_WIRED), INPUTS 62–68 e 125–128. |
| **SESSION/CAPITAL** — [risk_session_state.py](../integration/integration_files/risk_session_state.py#L16), [capital_cycle_snapshot.py](../integration/integration_files/capital_cycle_snapshot.py#L49) | Avvio esplicito sessione, validazione modalità; viste coerenti del capitale. | Accounting/market/config/latch e active snapshot → sessione/baseline e capital views. | Costruzione di DTO; ownership al caller. | Baseline misurate una volta all'avvio. Sessione ricostruibile direttamente dai campi. Total inventory, executable capacity e available distinti. Nessuna persistenza o prova automatica di freshness. |
| **INTEGRATION** — **GATE** [risk_gate.py](../integration/integration_files/risk_gate.py#L113), **DECISION** [paper_decision_cycle.py](../integration/integration_files/paper_decision_cycle.py#L50), **FEEDBACK** [paper_feedback_cycle.py](../integration/integration_files/paper_feedback_cycle.py#L25), **LOOP** [paper_closed_loop.py](../integration/integration_files/paper_closed_loop.py#L40), **RUNNER** [paper_simulation_runner.py](../integration/integration_files/paper_simulation_runner.py#L202) | Orchestrazione Risk→OMS→Paper→feedback→Accounting; carry fra step. | Snapshot/config/owner condivisi → risultati compositi e prossimo stato. | Tutte le mutazioni dei componenti precedenti; carry locale dei risultati. | Preflight puro dove previsto; Exception Risk sintetizza HARD_STOP, ma OMS resta fuori dal catch Risk. Dopo effetti i wrapper invalidano Paper senza rollback. Modalità Risk opzionale; nessun confine di commit durevole. |

## 3. Verifica dei punti canonici M01–M12

Le definizioni fornite dall'utente sono sostanzialmente corrette. Le precisazioni più importanti riguardano **M08**, che restituisce il dedup senza conservarlo nello store, e **M10**, che costruisce la sessione prima del feedback ma la pubblica soltanto nel risultato finale.

| Punto | Mutazione reale e crash window | Recuperabilità dall'esterno |
|---|---|---|
| **M01 — Client ID** | PREP `next_id`, **37–42**: incremento prima del ritorno. `prepare_place_command`, **85–102**: ID consumato prima di costruzione/aggiunta ordine. Un ordine assente non prova che l'ID non sia stato consumato. | **SUPPORTED WITH EXTERNAL COORDINATION**: costruttore accetta prefix e next_sequence. Serve identità/high-water mark durevole coerente con gli intenti, compresi quelli incompleti. |
| **M02 — PLACE preparation** | PREP **85–106**: ID → DTO PENDING_NEW → `store.add` → PreparedCommand. Crash possibile dopo consumo ID, dopo aggiunta e prima del ritorno/audit. | **SUPPORTED WITH EXTERNAL COORDINATION**, subordinato a intent durevole e ricostruzione coerente. Un salvataggio solo dopo `run_oms_cycle` lascia scoperta la chiamata interrotta. |
| **M03 — CANCEL preparation** | PREP **134–148**: legge snapshot corrente, imposta `cancel_pending`, aggiorna store, restituisce comando. Nessun invio implicito. | **SUPPORTED WITH EXTERNAL COORDINATION**: preservare comando e provenienza temporale. `cancel_pending=True` da solo non prova submit né consente di ricostruire correttamente l'età CANCEL. |
| **M04 — Audit OMS** | OMS **204–251**: ACTION_PLANNED precede preparazione; COMMAND_PREPARED e ORDER_STATE_UPDATED seguono la mutazione store. Audit e store possono fermarsi a prefissi diversi. | **SUPPORTED WITH EXTERNAL COORDINATION** per una storia/proiezione durevole coerente. **Atomicità interna assente** nel ciclo frozen. |
| **M05 — Routing** | ADAPTER **123–151**: lookup esistente oppure submit PLACE/CANCEL. Dopo submit e prima del ritorno l'effetto è già possibile. | **ALREADY SUPPORTED** per retry sullo stesso Paper sano e completo. **UNSUPPORTED / UNKNOWN** per retry dopo restart finché Paper non è ripristinato autorevolmente. |
| **M06 — Paper PLACE submission** | PAPER **213–219**: registra ordine, schedula arrival, schedula ACK. Tre mutazioni separate; ordine presente non prova che entrambi gli eventi esistano. | **UNSUPPORTED / UNKNOWN** per recovery completo esterno attuale. Ripristino diretto pubblico completo: **REQUIRES AUTHORIZED FROZEN CHANGE**. |
| **M07 — Paper event processing** | PAPER **490–500**: clock → dequeue → effetto → causal key → accumulo risposte. ACK **416–420**, fill **601–605**: ordine aggiornato prima della risposta restituita. | **UNSUPPORTED / UNKNOWN** dopo crash. Fail-stop è presente; recupero degli effetti/risposte non restituiti non è presente. |
| **M08 — OMS response processing** | RESP **170–194**: receipt audit → handler → state audit. Handler **141–146**: store aggiornato prima del risultato contenente i fill ID. **Il dedup è output, non stato conservato dall'OMS.** | **SUPPORTED WITH EXTERNAL COORDINATION** soltanto mantenendo correlati receipt, ordine, dedup e outcome contabile. Il wrapper attuale non rende atomico questo insieme. |
| **M09 — Accounting feedback** | FEEDBACK **70–84**: applicazione OMS/audit → nuovo dedup locale → nuovo Accounting. Risultato restituito **93–99**. L'Accounting originale del caller può restare precedente a un OMS già avanzato. | **SUPPORTED WITH EXTERNAL COORDINATION** per un bundle durevole coerente; non è supportato il riuso del runtime parziale. La garanzia complessiva dipende dal ripristino Paper. |
| **M10 — RiskSession carry** | LOOP **78–100**: decision cycle, comprensivo di routing, precede `replace(session, latch=next_latch)`. Sessione costruita prima del feedback, ma restituita solo **114–116**. | **SUPPORTED WITH EXTERNAL COORDINATION** per decisione/latch/baseline durevoli. Un wrapper che salva solo dopo lo step non copre la perdita della decisione dopo effetti esecutivi. |
| **M11 — Simulation carry** | RUNNER **317–325**: append risultato; assegnazioni separate di Accounting, fill IDs, exchange time e sessione. Nessun checkpoint unitario. | **SUPPORTED WITH EXTERNAL COORDINATION** se il checkpoint include l'intero stato correlato e la posizione nel piano. Non basta salvare solo Accounting o numero dello step. |
| **M12 — Clock/sequenze** | ADAPTER **184–198**: LocalTimeGuard; QUEUE **36–40**: append/sequence/sort; PAPER **223–234**: contatori exchange/fill. | Clock locale e client generator: **SUPPORTED WITH EXTERNAL COORDINATION**. Ripristino completo delle sequenze/causalità Paper: **UNSUPPORTED / UNKNOWN** senza replay dimostrato o contratto pubblico di restore. |

### Omissioni o dettagli da aggiungere esplicitamente alla mappa

1. **Paper CANCEL submission.** M06 descrive soltanto PLACE. `submit_cancel` aggiorna ordine a **527**, poi schedula due eventi a **532–533**: stessa famiglia di inconsistenza ordine/queue. Non va assorbita genericamente nel solo routing.

2. **Trade diretto, trade dedup e queue depletion.** `process_aggressive_trade` è anche API pubblica indipendente da `advance_to`. `_seen_trade_ids` cambia a PAPER **704**; queue-ahead cambia a **653–654**, prima dell'eventuale fill a **665**. Il dedup dei trade è distinto dal dedup dei fill OMS.

3. **Book knowledge e provenienza della coda.** Il runtime conserva livelli, received times, volume consumato e top: [book_state.py, righe 9–16, 30–32, 56–58, 72–84](../paper_execution/paper_files/book_state.py#L9). PAPER **350–397** conserva anche `_empty_from_top_ms` e modifica queue initialization. Ripristinare soltanto PaperOrder non ripristina queste conoscenze.

4. **Inizializzazione baseline e storia Risk.** SESSION **32–48** misura baseline nuove; non è una funzione di restore. RISK **67–105** produce decisione/latch prima degli effetti OMS, ma AUDIT **15–32** non contiene una registrazione Risk dedicata. La decisione non è automaticamente durevole.

5. **Scheduling degli input e posizione di replay.** RUNNER **284–288** schedula eventi prima dello step. Devono essere distinguibili eventi già accodati, già consumati e ancora da introdurre: il solo `step_results` non descrive tutte le finestre intermedie.

6. **Failed flag e pubblicazione del risultato.** PAPER **149–151**, **455–457**, **684–686** invalidano soltanto in memoria. Inoltre la costruzione di `PaperFeedbackCycleResult`, FEEDBACK **93–99**, è fuori dal catch **57–91**: il wrapper LOOP copre quel confine, l'API feedback standalone non ha la stessa copertura. È un limite osservato staticamente, non un nuovo fault-injection test eseguito.

7. **Due indici OrderStore.** STORE **108–110** scrive exchange index e client snapshot separatamente. Nel perimetro single-writer questo non richiede automaticamente CAS; richiede però una ricostruzione coerente, senza assumere atomicità fra istruzioni.

## 4. Crash window: prima, durante e dopo

Le conseguenze seguenti sono dedotte dall'ordine delle istruzioni **C**. I test coprono alcuni arresti intermedi, non la persistenza attraverso process death.

| Fase | Prima | Durante | Dopo |
|---|---|---|---|
| **Preparazione PLACE/CANCEL** | Nessun nuovo comando ancora preparato; nel ciclo può già esistere ACTION_PLANNED. | ID consumato o store mutato senza COMMAND_PREPARED completo. | PENDING_NEW/cancel_pending provano preparazione locale; non provano invio. Un nuovo diff non ricostruisce necessariamente il comando perso. |
| **Store/Audit** | Receipt o azione possono essere registrati prima dell'applicazione. | Indici/stato/audit a prefissi differenti. | Anche un audit completo resta in memoria. Receipt da solo non autorizza a considerare il fill applicato. |
| **Routing e submission** | PreparedCommand esiste, Paper può non conoscerlo. | Ordine Paper presente con scheduling incompleto; routing di più comandi può essere parziale. | Retry adapter evita duplicazioni solo se il Paper esistente è completo. Il lookup non ripara eventi mancanti né riemette risposte già consumate. |
| **Eventi e risposte Paper** | Evento ancora pending. | Clock avanzato e evento rimosso prima di completare effetto e feedback; match può già essere applicato. | Risposte accumulate nel batch possono non arrivare al caller. Nessuna API di storico permette di recuperarle automaticamente. |
| **Fill dedup e Accounting** | Caller possiede Accounting e fill IDs precedenti. | OMS avanzato, dedup nuovo locale, Accounting ancora vecchio. | Dedup avanzato con Accounting vecchio può sopprimere la contabilizzazione; dedup vecchio con stato già avanzato può riapplicare o rifiutare il fill. Il restore deve risolvere l'intero insieme, non un solo campo. |
| **RiskDecision/latch/baseline** | Vecchio latch e baseline di sessione. | Decisione calcolata → preparazione/routing → sessione locale nuova → feedback. | Il caller riceve/carry il latch soltanto a successo del relativo boundary. Ripartire da NORMAL o rimisurare baseline può cancellare un hard stop o cambiare i limiti di sessione. |

Una conseguenza specifica di M03: l'età CANCEL deriva dal COMMAND_PREPARED più recente compatibile, non da `updated_at_ms`, che cambia anche con i fill. È implementato in [risk_order_inputs.py, righe 68–86](../integration/integration_files/risk_order_inputs.py#L68). Un restore dello store senza audit può quindi produrre `NO_CANCEL_PROVENANCE`.

## 5. Bypass del Restart Gate

**Non esiste oggi un Restart Gate globale da attraversare.** Questi sono i percorsi che un futuro gate collocato soltanto nel coordinatore non intercetterebbe automaticamente.

| Percorso | Evidenza | Implicazione |
|---|---|---|
| `run_oms_cycle(..., place_gate=None)` | OMS **170–198**, gate opzionale; planner **108–119**. | Preparazione PLACE senza Restart/Risk veto. |
| `plan_action` → `prepare_place_command` | [action_planner.py, righe 116–127](../oms/oms_files/action_planner.py#L116); PREP **57–106**. | Bypass del planner gated, del budget e dell'audit del ciclo. |
| `route_prepared_command` diretto | ADAPTER **78–151**. | Non verifica una RiskDecision, un audit originario o lo stato Recovery. Un PreparedCommand valido può essere instradato direttamente. |
| `PaperExchange.submit_place` diretto | PAPER **183–219**. | Controlla `failed` e validità Paper; non controlla OMS, Risk o Restart. |
| Integration in modalità legacy | SESSION **51–63**; DECISION **164–170**; LOOP/RUNNER propagano modalità opzionale. | Entrambi session/control assenti abilitano il percorso senza Risk. |
| Nuova sessione Risk con latch NORMAL | SESSION **32–48**; [RiskLatch, righe 260–280](../risk/risk_files/risk_models.py#L260). | Operazione valida come nuova sessione deliberata; non prova che sia sicuro recuperare quella precedente. |
| `run_risk_oms_cycle` diretto | GATE **113–185**, INPUTS **62–68**. | Una valutazione Risk non equivale ad autorizzazione di restart. Reconciliation resta NOT_WIRED. |
| Ricostruzione diretta dei runtime | STORE costruttore; PAPER **86–119**; SESSION DTO. | Un nuovo runtime parte senza prova dello stato precedente. `failed=False` non è una prova di recovery completato. |

Esiste anche un **call site legacy concreto**: [simulation_campaign.py, `_run_episode`, righe 129–152](../research/research_files/simulation_campaign.py#L129) crea owner nuovi e chiama il runner senza sessione Risk. È un percorso Research valido nel suo scope; un futuro Recovery operativo deve delimitare esplicitamente quali entry point appartengano al runtime coordinato.

Due precisazioni:

- **Il fail-stop Paper non blocca ogni preparazione OMS.** DECISION controlla `paper_exchange.failed` prima dell'OMS soltanto nel ramo Risk-enabled, **105–107**. Nel ramo legacy prepara prima, **166–170**, e l'adapter rifiuta successivamente il routing. Quindi un gate posto soltanto al trasporto non garantisce “nessun nuovo PLACE preparato”.
- `EventQueue.schedule`, clock, handler raw e Accounting diretto non creano necessariamente nuovi PLACE, ma possono aggirare il journal/ownership del coordinatore e compromettere il recovery.

## 6. Classificazione dei requisiti

“SUPPORTED WITH EXTERNAL COORDINATION” indica una capacità compatibile con le API, subordinata alle condizioni indicate. Non significa che il coordinatore o la garanzia siano già implementati.

| Requisito delimitato | Classificazione | Condizioni / limite |
|---|---|---|
| Veto dei nuovi PLACE READY con PlaceGate esplicito | **ALREADY SUPPORTED** | Prima di cooldown/budget; non blocca CANCEL o CANCEL di REPLACE. |
| Retry PLACE/CANCEL nello stesso Paper sano | **ALREADY SUPPORTED** | Stessa identità/termini; stato Paper e queue completi. |
| Monotonia del latch fra cicli correttamente carried | **ALREADY SUPPORTED** | Nessun ritorno a NORMAL nella stessa sessione. |
| Restart Gate fail-closed nel percorso esclusivamente posseduto dal coordinatore | **SUPPORTED WITH EXTERNAL COORDINATION** | Gate prima di preparazione e routing; bootstrap chiuso; nessuna entry point alternativa sul runtime posseduto. |
| Restart Gate obbligatorio anche per API legacy/dirette | **REQUIRES AUTHORIZED FROZEN CHANGE** | I contratti attuali non richiedono un'autorizzazione Recovery. |
| Intent/outbox durevoli esterni prima degli effetti | **SUPPORTED WITH EXTERNAL COORDINATION** | Ownership, identità, ordine e confine di durability devono essere definiti. Persistenza solo dopo il ritorno non basta. |
| Commit atomico di proiezioni durevoli possedute dal coordinatore | **SUPPORTED WITH EXTERNAL COORDINATION** | Tutto lo stato correlato deve appartenere allo stesso confine di commit e risultare ricostruibile. Nessuna prova implementata nel repo. |
| Rendere transazionali le attuali mutazioni interne OMS/Paper/feedback | **REQUIRES AUTHORIZED FROZEN CHANGE** | Non ottenibile semplicemente avvolgendo le chiamate attuali. |
| Ricostruzione di OrderStore/Audit/generator/Accounting/dedup/sessione da dati coerenti | **SUPPORTED WITH EXTERNAL COORDINATION** | `add`, `append`, costruttori e input espliciti permettono la ricostruzione. Non attestano validità/autorevolezza dei dati salvati. |
| Restore diretto completo di Paper, queue, book, sequenze e causalità tramite contratto pubblico | **REQUIRES AUTHORIZED FROZEN CHANGE** | Capacità oggi assente. |
| Ricostruzione completa mediante replay durevole | **UNSUPPORTED / UNKNOWN** | Replay deterministico verificato su fixture; protocollo durevole, crash/restart e completezza degli input non verificati. |
| Reconciliation autorevole dopo perdita del processo | **UNSUPPORTED / UNKNOWN** | Nessun provider durevole Paper, fill history o inventory query implementato. Confrontare due stati incompleti non crea autorevolezza. |
| Consumare health autorevole nel core Risk puro | **SUPPORTED WITH EXTERNAL COORDINATION** | RiskInputs accetta HealthInputs; evaluator consuma reconciliation. |
| Fornire reconciliation autorevole mantenendo invariato il wiring Integration corrente | **REQUIRES AUTHORIZED FROZEN CHANGE** | Builder/Gate non espongono un canale health e ricostruiscono NOT_WIRED. Un nuovo percorso esterno di composizione delle primitive va invece valutato separatamente. |
| Dedup fill durevole con verifica ID→payload/ownership | **SUPPORTED WITH EXTERNAL COORDINATION** | Registro esterno e controllo prima dell'handler; commit correlato con Accounting. Il frozenset corrente non basta. |
| Ripristino durevole di latch e baseline originali | **SUPPORTED WITH EXTERNAL COORDINATION** | Ricostruire la sessione dai campi; non chiamare `start_risk_session` per rimisurarli durante restore. |
| Cancel immediato di PENDING_NEW senza ACK/identità exchange | **UNSUPPORTED / UNKNOWN** | Il contratto attuale produce WAIT; non offre questa capacità. |
| Assenza di nuovi PLACE durante recovery attraverso qualunque API attuale | **UNSUPPORTED / UNKNOWN** | Diventa sostenibile solo con ownership esclusiva, oppure interlock obbligatorio autorizzato nei contratti. |
| Crash-safety Recovery v1 end-to-end | **UNSUPPORTED / UNKNOWN** | Mancano implementazione e acceptance crash/restart. |

Nel Paper offline, anche l'exchange simulato muore con il processo. Un `PaperExchange` appena creato e vuoto **non dimostra l'assenza di ordini/fill prima del crash**.

Inoltre:

- `execution_session_id` namespace i **fill ID**, PAPER **228–234**;
- gli exchange order ID restano `paper-exchange-<counter>`, PAPER **223–225**;
- entrambi i contatori ripartono da 1 nel costruttore, **113–114**.

Cambiare soltanto il prefix client o la sessione fill non risolve quindi un restore incoerente degli indici exchange.

## 7. Blocker P0, dipendenze e capacità minime eventualmente necessarie

Questi sono **P0 per certificare Recovery**, non riclassificazioni retroattive dei gap accettati nel freeze in memoria.

| Blocker | Dipendenza necessaria | Capacità minima da ottenere |
|---|---|---|
| **P0-1 — Gate aggirabile** | Ownership esclusiva di tutti gli entry point operativi. | Gate esterno prima di ogni nuova preparazione/routing. Se si richiede enforcement sulle API dirette, serve cambiamento frozen autorizzato. |
| **P0-2 — Stato Paper non ripristinabile integralmente tramite API pubbliche** | Fonte durevole completa per ordini, pending events, book/queue knowledge, trade dedup, contatori e causalità. | Contratto pubblico completo di restoration, oppure prova di ricostruzione mediante replay completo. La seconda non è oggi certificata. |
| **P0-3 — Nessun confine durevole correlato** | Intenti, OMS, audit, fill registry, Accounting, Risk e posizione del replay coerenti. | Confine di commit esterno e regola verificata per chiamate interrotte. I runtime parziali attuali devono restare scartabili. |
| **P0-4 — Identità e dedup non durevoli** | Ownership/sessione, contatori e associazione fill-ID→payload. | Registro coerente con Accounting e identità Paper. Un semplice set di ID o un nuovo prefix non basta. |
| **P0-5 — Reconciliation senza fonte e senza wiring** | Stato Paper autorevole ripristinato; evidenze dei fill e degli intenti pendenti. | Esito verificabile e canale verso Risk. Se si mantiene il percorso GATE/INPUTS corrente, occorre un'estensione frozen autorizzata del canale health. |
| **P0-6 — HARD_STOP e baseline perdibili dopo effetti** | Decisione Risk e sessione correlate agli intenti esecutivi. | Durability che copra anche la finestra prima del ritorno LOOP/RUNNER; bootstrap non deve ricreare implicitamente NORMAL o baseline nuove. |
| **P0-7 — Mancanza di acceptance crash/restart** | Contratto Recovery definito e implementato in un task successivo. | Failure injection prima/durante/dopo M01–M12 e omissioni; verifica della coerenza e del gate dopo restart. |

Altre dipendenze da preservare:

- **clock locale ed exchange separati**; nessuna conversione implicita durante restore;
- **freshness dello snapshot corrente**, perché il builder usa le età interne di MarketState: [risk_market_inputs.py, righe 68–85](../integration/integration_files/risk_market_inputs.py#L68);
- **config, fee e constraints originali** coerenti con lo stato ricostruito;
- **contesto numerico rilevante per il replay**, dato che le divisioni average-cost mantengono il contesto Decimal del caller, ACCOUNT **55–59**;
- mantenimento distinto di total inventory, executable capacity e available, come richiesto da [AGENTS.md, righe 26–33](../AGENTS.md#L26).

Non emerge nel perimetro seriale single-writer una necessità autonoma di aggiungere concorrenza, CAS o nuovi lifecycle OMS. L'incertezza d'invio può essere responsabilità del coordinatore esterno, purché sia durevole e non venga dedotta impropriamente da PENDING_NEW/cancel_pending.

## 8. Cosa provano i test letti

| Test / riferimento esatto | Garanzia delimitata | Cosa non prova |
|---|---|---|
| [`test_client_order_id_generator_respects_custom_start_sequence`, riga 39](../oms/oms_tests/test_command_preparer.py#L39) | Ripartenza del generator da una sequenza esplicita. | Durability/high-water mark attraverso crash. |
| [`test_place_retry_schedules_no_duplicate_events_before_or_after_ack`, riga 132](../paper_execution/paper_tests/test_oms_paper_adapter.py#L132); nello stesso file `test_cancel_retry_schedules_no_duplicate_events_including_after_completion`, **195** | Retry sul Paper esistente non duplica eventi. | Restart o riparazione di submission con scheduling incompleto. |
| [`assert_oms_mutation_failure`, righe 196–224](../integration/integration_tests/test_risk_paper_failures.py#L196), richiamato dai test **227/231/235** | PENDING_NEW e ID consumato possono precedere il completamento audit; runtime invalidato, nessun retry. | Rollback, checkpoint o recupero dopo process death. |
| [`test_advance_interrupt_after_fill_invalidates_partial_batch`, riga 27](../paper_execution/paper_tests/test_paper_boundary_interrupts.py#L27); trade diretto **46** | Fill già applicato e Paper failed dopo KeyboardInterrupt/SystemExit. | Recupero durevole del fill/batch perso. |
| [`test_standalone_feedback_interrupt_after_oms_fill_invalidates_runtime`, righe 14–39](../integration/integration_tests/test_paper_feedback_interrupts.py#L14) | OMS/Paper PARTIAL 0.4 mentre Accounting originale resta 0/1000; invalidazione. | Exactly-once contabile dopo restart. |
| [`test_each_fill_conserves_accounting_and_duplicate_response_is_noop`, righe 53–86](../integration/integration_tests/test_execution_boundary_acceptance.py#L53) | Conservazione contabile e duplicate no-op con dedup correttamente carried. | Registro durevole ID→payload o checkpoint misti. |
| [`test_full_runtime_replay_compares_events_responses_audit_and_final_store`, righe 22–50](../integration/integration_tests/test_execution_boundary_acceptance.py#L22) | Due runtime nuovi con stessi input producono risultati/stati confrontati uguali. | Restore da checkpoint; replay persistente; completezza di ogni campo interno Paper. |
| [`test_simulation_carries_partial_fill_accounting_fixed_baselines_and_final_drained_latch`, righe 36–73](../integration/integration_tests/test_risk_paper_simulation.py#L36); replay identico **76–87** | Carry corretto di Accounting/dedup/latch/baseline; determinismo sui casi verificati. | Durability o safe restart reale. |
| [`test_safe_restart_uses_health_ok_only_in_isolated_pure_risk_input`, righe 195–204](../integration/integration_tests/test_risk_paper_closed_loop.py#L195) | Il core avanza con health OK fornito esplicitamente; resta HARD_STOP. | Provider autorevole o wiring Recovery nel closed loop. |
| [`test_pending_new_waits_during_kill_then_cancels_only_after_paper_ack`, righe 207–218](../integration/integration_tests/test_risk_paper_closed_loop.py#L207) | WAIT prima dell'ACK, CANCEL nel ciclo successivo. | Cancellazione immediata di in-flight senza ACK. |
| [`test_unknown_order_events_fail_closed_without_store_mutation`, righe 155–174](../oms/oms_tests/test_oms_boundary_acceptance.py#L155) | Unknown client rifiutato; wrapper registra il tentativo senza adottare l'ordine. | Ownership/adoption/reconciliation. |
| [`test_duplicate_fill_cannot_hide_wrong_exchange_identity`, righe 227–235](../oms/oms_tests/test_oms_hardening.py#L227) | Duplicate ID non nasconde exchange identity errata. | Confronto del payload originale per stesso ID e identità valida. |

Le suite verdi riportate nelle acceptance sono **evidenze storiche documentate**, non risultati di questa run. Il documento Risk stesso dichiara assenti test crash/restart Recovery: [righe 175–176](RISK_V1_ACCEPTANCE.md#L175).

## 9. Decisione per Recovery v1

È possibile procedere alla progettazione esterna di **Restart Gate, ownership, intent/outbox, registro fill, persistenza della sessione e ricostruzione dei DTO**, preservando i contratti frozen.

Prima di affermare che **tutto Recovery v1** possa essere realizzato senza modificarli, devono essere chiuse tre decisioni verificabili:

1. **Restoration Paper:** ripristino diretto completo oppure ricostruzione da storia durevole. Il primo richiede oggi capacità frozen nuove; il secondo richiede prove assenti.
2. **Percorso autorizzato:** entry point esclusivo del coordinatore oppure interlock obbligatorio anche nelle API legacy. Il secondo richiede modifiche frozen.
3. **Reconciliation verso Risk:** nuovo percorso esterno di composizione delle primitive oppure estensione del wiring corrente. Il wiring attuale non accetta health autorevole.

Se si considera il replay storico durante bootstrap, va inoltre chiarito se “nessun nuovo PLACE durante recovery” distingua la **ricostruzione isolata di azioni storiche** dall'emissione operativa. Le API attuali non codificano questa distinzione. Se il divieto comprende qualsiasi chiamata PLACE anche per ricostruire Paper, il replay non soddisfa quel requisito.

**L'esito dell'audit consente quindi una progettazione condizionata, non una dichiarazione di crash-safety.** Non autorizza implementazioni o modifiche frozen. La certificazione richiede la chiusura dei P0 e acceptance attraverso crash/restart, con assenza di nuovi PLACE dimostrata sull'intero percorso operativo scelto.

## 10. Archiviazione documentale autorizzata

L'utente ha successivamente richiesto di salvare e committare il report nel repository, specificando di **lasciare attivo l'hook post-commit e pubblicare il commit su GitHub**. Questa autorizzazione riguarda l'archiviazione del documento, non l'implementazione Recovery.

- HEAD verificato prima dell'aggiunta del report: **`72164e3e546dd3b479012866b15ed25994d86fb9`**, branch **`master`**.
- Modifiche locali preesistenti: `pair_selection/selector_files/market_universe_updated.py` e `run_tests.py`, entrambe unstaged; da preservare e lasciare fuori dal commit documentale.
- Indice iniziale vuoto; nessun file dell'audit già presente nel repository.
- L'impronta dei 331 file `.py`/`.md` preesistenti è rimasta identica fra audit e preflight di archiviazione: SHA-256 aggregato **`2D2D35C6FB922E2CFFC5A0F2FCEBCB9CA093D8E70F19C61FDE757B484D2000DF`**. Il conteggio/hash riguarda questo insieme, non ogni file del repository.
- Unico file da aggiungere al commit: **`docs/RECOVERY_V1_R0_B_CONTRACT_AUDIT.md`**.
- Nessun test rieseguito per questa modifica documentale; nessun codice, test, configurazione, contratto frozen o output Research da modificare.
- L'hook post-commit preesistente esegue il push a `origin`; il suo contenuto e la configurazione degli hook devono restare invariati. L'esito effettivo di commit e push viene comunicato separatamente nella consegna, senza una SHA autoreferenziale in questo documento.
