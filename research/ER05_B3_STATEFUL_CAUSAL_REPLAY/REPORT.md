# STARK — ER05-B3: Stateful Multiband Causal Market Replay

**Preparazione completata; replay economico non eseguito.** Le catture consentono smoke e analisi della geometria, ma non una valutazione economica credibile della nuova ladder senza ulteriori qualifiche dei dati/modello. Applicato il fallback esplicito della richiesta: dossier, protocollo e piano dati, senza inventare fill, saldi, P&L o cicli BUY→SELL→BUY su mercato reale.

Decisioni separate: **replay stateful reale=NOT_EVALUABLE (non eseguito)**; **inferenza economica=NOT_EVALUABLE / STOP_CREDIBLE_ECONOMIC_EVALUATION**. ER05-B resta READY_FOR_CAUSAL_REPLAY nel suo contratto sintetico. Questa consegna non lo trasforma in un programma market-qualified e non dimostra un difetto della policy.

## Perimetro e autorità

Repository RFlow02/trading_bot, master, HEAD iniziale5ebd8623a009091377b9831049bbd211d993a69d. Richiesta corrente e allegato ER05-B3 definiscono il lavoro; istruzioni di live acquisition/trial presenti nei documenti storici sono riferimenti. Il successivo «committa e pusha» autorizza la pubblicazione dopo la revisione finale svolta sul dossier. Nessuna autorizzazione operativa è derivata da vecchi consensi o output.

Letti AGENTS, ER05-A REPORT/TEST_PLAN, ER05-B REPORT/contratto/matrice; Audit03/04, MarketData/Book adoption, OMS/Paper freeze, Accounting, Risk spec/acceptance, clock/admission/adapter, Recovery/logical restore e hardening evidenze. Le descrizioni storiche «Recovery assente» non prevalgono sul source corrente: oggi esistono coordinator/sessione/journal/health e diagnostica V2. Rimane assente il restore diretto della coda Paper; source/contratti correnti in results/SOURCE_REFERENCES.json.

Soltanto nuovo dossier sperimentale e script di audit read-only. Nessuna modifica produttiva, test esistente, formula/default/reason/contratto frozen, KAMA, Selector o policy nuova. Nessun bot/feed/live acquisition, credenziale o ordine reale. I parametri del protocollo sono fixture, senza tuning su P&L. I risultati Policy A/ER01–ER04 non sono benchmark economici di questa strategia.

## Risultati dimostrati

Inventariati44 percorsi di cattura e39 hash distinti nei repo/workspace, più15 probe driver/13 sorgenti distinte; copie e ledger non contati come nuove sessioni. Verificati manifest, counts e pin delle due catture lunghe ER02E/ER03. Geometria pure QuoteEngine a tre livelli: tutti i prezzi teorici dei book freschi restano nei100 bps registrati. L'inventario e le vecchie quote persistenti non fanno parte di quel calcolo: è coverage statica, non run eseguibile.

ER03 ENA, scelta prima di outcome multibanda:1801 slot1 s,1733 con book fresco e68 stale,10398 prezzi teorici coperti, zero fuori banda. I public_trade_id sono nulli, raw contiene snapshot di stato validato aggregato e non ogni delta wire. L'enqueue dopo copia è un limite conservativo valido per analizzare il prefisso registrato: non viene ignorato né dichiarato mancante. Snapshot e print same-ms hanno ordinamento reale ambiguo; il matcher conserva una convenzione.

I native ETH sono più ricchi e possono sostenere un futuro replay condizionale: il migliore lungo contiene~348 s ACTIVE, seed/clock/availability e1345 accepted trades senza duplicate IDs nel file. La completezza pubblica rimane non identificata (comparatore WS/REST:0 verificati/1345 non comparabili), la coverage persistente della nuova ladder non è già attestata dal vecchio trial, e code/through/arrivi non sono fill venue calibrati. Non usiamo il vecchio paper_qualified=false come divieto di ricerca offline.

## Integrazione minima prevista, senza nuovi owner

| Responsabilità | Interfacce pubbliche esistenti | Vincolo per il futuro harness |
|---|---|---|
| Policy | generate_quotes, QuoteConfig/InventoryConfig, normalizer OMS | Mid/spread invariato; multibanda/pooled; niente KAMA |
| Dati/timing | ValidatedMarketRecorder; native driver/decoder, captured_events, MarketEventAdapter/CycleClock | Native adapter ETH-only; non fabbricare CausalFrame per ENA da una snapshot; seed/admission/availability e coverage attestati |
| Capitale | AccountingState/FeeSchedule, build_capital_cycle_snapshot | Total/executable/available distinti; snapshot unico |
| Lifecycle/matching | OrderStore, EventQueue, create_paper_exchange, run_paper_closed_loop_step | Un owner unico per simbolo e ladder, shared volume e fill IDs, KEEP/cancel/partial/in-flight nativi |
| Risk | start_risk_session, config/latch/ControlInputs, gate integrato | Nessun reset, una evaluation; minimi e capital projection verificati dal caller |
| Trace/Recovery | AuditTrail, callback prepared/feedback, journal/evidence native | Export non ledger; no resume da solo checkpoint logico; failure fail-stop |

Il percorso quote→OMS→Paper→feedback→Accounting esiste già. Non serve Inventory Engine, ledger per banda, portfolio manager o matcher alternativo. Il lavoro futuro è qualificare il dato e comporre owner esistenti, non correggere una funzione solo perché i dati non identificano una FIFO.

## Gap e limiti provati, senza promuovere assunzioni a bug

1. Le catture lunghe non identificano trade venue distinti; la fonte per-record è riconciliabile ma non risolve upstream duplication/omission. Enqueue garantisce after-copy, non un'autorità native di availability/admission.
2. La coverage del desired al D è buona; non certifica gli ordini persistenti all'arrivo o dopo perdita banda. Lo stesso book stale non può essere usato con age zero.
3. Il native causal adapter corrente supporta ETHUSDT/CausalFrame; gli input ENA legacy sono di un altro contratto. È un gap di composizione dati, non geometria QuoteEngine.
4. Full L2 snapshots/print pubblici non identificano vera queue-ahead, cancels davanti, hidden liquidity o consumo degli altri livelli fra pubblicazioni; through frozen non è garanzia di esecuzione maker. Nessun fill incompatibile viene forzato per produrre una traccia positiva.
5. Non esiste in questi campioni una validazione OOS multibanda statisticamente significativa. Brevità e selezione per scopi precedenti delimitano l'inferenza, senza provare assenza di edge.

Nessun nuovo CONFIRMED_LOGIC_BUG di QuoteEngine/OMS/Paper/Accounting/Risk/Recovery è dimostrato. Gli invarianti di un replay reale non vengono segnati PASS tramite soli test sintetici. Matrice dettagliata in LIMITATIONS_MATRIX.md.

## Consegna e prossimo passo

DATA_READINESS.md contiene inventario/copertura/timing; PROTOCOL.md definisce capitale, quote/cadence/latency/Risk, stop/residui e metriche **prima di outcome economici**. ACQUISITION_PLAN.md parte dalla qualifica offline dei native esistenti e propone registrazioni future soltanto quando necessarie e autorizzate. Le metriche non valutabili sono null con ragione, non zeri. VALIDATION.md distingue regressioni, baseline e tentativi sandbox incompleti.

**Raccomandazione: DATA_AND_EXECUTION_QUALIFICATION_REQUIRED.** Nessuna acquisizione viene avviata; nessun parametro viene adattato per rendere favorevole il risultato. Il dossier è pubblicabile anche con questo esito negativo sul gate economico.
