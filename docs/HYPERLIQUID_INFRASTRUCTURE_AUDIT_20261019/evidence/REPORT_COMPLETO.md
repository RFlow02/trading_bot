# STARK — Full Infrastructure Audit / Hyperliquid Spot Readiness

**Data:** 19 ottobre 2026, Europe/Rome. **Repository:** RFlow02/trading_bot. **Natura:** audit diagnostico; nessuna implementazione.

## 1. Verdetto e perimetro delle conclusioni

**L’integrazione Hyperliquid Spot è fattibile per incrementi modulari. Il sistema attuale non è pronto per esecuzione reale Hyperliquid.** Esiste un substrate ampio di ricerca, simulazione, OMS, Risk e persistenza; non esistono un gateway Hyperliquid STARK, una riconciliazione autorevole con il conto né una recovery qualificata di ordini reali incerti. Cambiare soltanto la classe CCXT non soddisfa questi requisiti.

La scelta raccomandata è conservare core strategico, OMS, Risk, invarianti di capitale e strumenti di verifica, aggiungendo un percorso venue-specific separato. CCXT Pro resta un candidato per il trasporto pubblico, subordinato ai contract test indicati sotto. L’adapter installato presenta discrepanze riprodotte su commissioni, arrotondamento e semantica di alcune API. Non propongo una riscrittura totale.

**Finding:** 0 CRITICAL dimostrati, 12 HIGH, 4 MEDIUM, 2 LOW. HIGH comprende sia difetti dell’adapter effettivamente installato sia lacune che bloccano il passaggio all’esecuzione reale; non significa che il sistema paper stia oggi inviando ordini errati. Ogni scheda distingue il caso. L’assenza di CRITICAL dimostrati non certifica l’assenza di vulnerabilità.

### Fotografia verificata

| Campo | Valore |
|---|---|
| Checkout operativo | `C:/Users/flavi/Documents/Python/Progetti/trading_bot` |
| Branch | `master` |
| HEAD | `9dcc77d3777784d240b1c481b1817c9f5c64120f` |
| Ultimo commit locale | 18 ottobre 2026, 21:44:20 +02:00 — Merge Research V2 trade-ID fix into master |
| Origin | https://github.com/RFlow02/trading_bot.git |
| Modifica tracciata iniziale | `pair_selection/selector_files/market_universe_updated.py`, unstaged: sole tre righe vuote finali eliminate |
| Non tracciati iniziali | patch in `Claude outputs/`; quattro artefatti in `ER05_E1_live_01/` |
| File tracciati inventariati e fotografati | 1.898 |
| File Python / righe fisiche | 727 / 159.034, inclusi test, ricerca e script documentali |
| Documenti Markdown indicizzati | 383 |
| Runtime esaminato | Python 3.14.7 Windows AMD64, SQLite 3.54.0, CCXT 4.5.78 |

La modifica locale è contenuta nella copia auditata. Nessun checkout, reset, stash, fetch, commit, installazione di pacchetti o modifica del repository operativo. Lo stato remoto corrente non è stato sincronizzato: queste conclusioni riguardano HEAD e working tree locali, non un eventuale commit GitHub successivo. Le numerose copie storiche presenti nel Project non sono state confuse con il checkout operativo.

**Metodo:** inventario completo dei file tracciati, parsing AST di tutti i Python, mappa degli import e indice documentale; lettura mirata dei contratti e percorsi critici in tutte le aree richieste; suite offline sulla copia dei sorgenti; sonde sintetiche sull’adapter installato; verifica delle fonti ufficiali Hyperliquid. L’inventario è esaustivo, ma non rivendico una verifica manuale di ogni riga di 159 mila righe, una prova formale o un penetration test. I report storici sono trattati come evidenza dichiarata e circoscritta, non come nuovi test eseguiti.

Sono stati rispettati i confini di AGENTS: Quote Engine puro; OMS proprietario del lifecycle; Paper proprietario della simulazione; Risk separato; orchestratore solo additivo nei veti; dominio persistente e qualificazione deny-by-default. La roadmap v0.5 è coerente con questa decisione: correttezza, recovery e prova economica precedono il capitale.

## 2. Inventario architetturale e dependency map

| Area | Implementazione presente | Stato e limite verificato |
|---|---|---|
| Market Data | `ValidatedMexc`, `MexcCausalDriver`, decoder protobuf, frame tap, book/stream supervisor, observer | Implementato per MEXC; source pin CCXT e validità del book espliciti. Non è un’interfaccia universale già pronta per Hyperliquid. |
| Market State | DTO con BBO, quantità, profondità, flussi, volatilità e tempi exchange/receive | Riutilizzabile come vista strategica; non porta da solo prova di completezza, identità di rete o autorevolezza del book. |
| Pair Selection V1 | universe, budget, prescreen, storia, metriche, hard gate e ranking | Implementato; filtri USDT, API-list e LIMIT_MAKER MEXC. Il ranking è relativo alla coorte, non expected P&L. |
| Pair Selection V2 | recording/checkpoint, evidence builder, statistiche e selector research shadow | Implementato e testato come ricerca offline condizionale. Non è il selettore di trading dell’orchestratore; classificazione, evidenza e source pin restano venue-specific. |
| Quote Engine | geometria multilivello, volatilità → inventario → depth sizing, tick/minimum constraints | Core puro e separato; tick statico. Freshness e salute sono responsabilità dei chiamanti. |
| OMS | desired/live diff, planner, normalizzazione, budget, PLACE gate, stati e risposte | Implementato; fill prima di ACK e fill tardivi dopo cancel gestiti. Mancano trasporto reale, stato autorevole remoto e protocollo di risoluzione dell’incertezza. |
| Risk | regole pure, segnali unavailable, aggregazione e latch forward-only | Implementato, con integrazione Paper. Latch e hard stop non cancellano da soli ordini remoti. |
| Accounting | Decimal, costo medio, P&L, reservation/available balance | Implementato per fill maker con fee percentuale in quote; non è ancora un ledger multi-token dei movimenti reali. |
| Paper Execution | clock/event queue, matching simulato, FIFO/queue assumptions, latenze e post-only opt-in | Implementato. `HISTORICAL_REST` resta il default legacy; il comportamento maker rigoroso è una policy distinta. L2 non identifica la coda reale. |
| Replay / eventi | recorder normalizzati, clock sample, gap/lifecycle, replay e audit | Implementato; distinguere eventi normalizzati da frame originali del percorso causale. Overflow e writer failure vengono dichiarati. Il recorder raw usa flush/close, non una garanzia fsync per ogni evento. |
| Trade ID Store | SQLite limitato in RAM/disco, binding a source/provenance/generation, collision check | Implementato come ledger effimero di un driver; `synchronous=OFF`, fresh-only, nessun restart autorevole. Non confonderlo con Durable Journal. |
| Durable Journal | append transazionale, record ID unici, WAL/FULL, controllo runtime, indici e codec versionati | Implementato; modalità legacy conservate. SQLite è un registro locale, non una transazione atomica con un venue remoto. Container 7 è esplicitamente segnato PROTOTYPE nel sorgente. |
| Checkpoint / recovery | v2/v3/v4, working set limitato, retire/rehydrate, replay completo, sigilli, segmenti, coordinatore e lease | Implementato per sessioni paper possedute. HALTED terminale; successioni e certificati non equivalgono a ripresa di un conto reale. |
| Clock e lifecycle | receive wall/monotonic, intervalli exchange, frontier, deadline, epoch renewal e barrier durevoli | Implementato con assunzioni esplicite e orizzonti finiti. Parametri/qualificazioni MEXC non trasferibili automaticamente. |
| Orchestration | discovery → ranking → eligibility → piano → preflight → supervision → halt → verifica → portfolio | Codice presente e fixture offline; valutatore baseline dichiara assenza di edge. Registro abilita solo ETH PAPER_FIXTURE; altri modi non qualificati. Estensioni pubbliche di successione/consenso ancora dietro gate false. |
| Hyperliquid STARK | Nessun componente o configurazione operativa trovati nell’inventario tracciato | Da aggiungere. La presenza del modulo CCXT nel runtime non costituisce integrazione STARK. |

Riferimenti principali: [market_data/market_files/validated_mexc.py:33](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/validated_mexc.py:33>), [market_data/market_files/mexc_causal_driver.py:69](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/mexc_causal_driver.py:69>), [market_data/market_files/market_state.py:5](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/market_state.py:5>), [pair_selection/selector_files/research_selector_v2.py:1](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/pair_selection/selector_files/research_selector_v2.py:1>), [risk/risk_files/risk_engine.py:67](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/risk/risk_files/risk_engine.py:67>), [recovery/recovery_files/recovery_coordinator.py:30](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/recovery_coordinator.py:30>), [config/instrument_qualifications_v1.json:1](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/config/instrument_qualifications_v1.json:1>), [research/run_mexc_supervised_paper.py:99](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/run_mexc_supervised_paper.py:99>).

```mermaid
flowchart TD
  MD[Adapter pubblico MEXC e supervisione] --> MS[Market State / eventi causali]
  MS --> RS[Observer / Pair Selector V1]
  MS --> REC[Registrazione / evidenze / replay]
  REC --> V2[Selector V2 research shadow]
  MS --> QE[Quote Engine puro]
  CAP[Snapshot capitale coerente] --> QE
  QE --> RG[Risk e PLACE gate]
  RG --> OMS[OMS e preparazione comandi]
  OMS --> J[Commit intento nel Durable Journal]
  J --> P[Paper Exchange]
  P --> FB[Journal feedback / OMS / Accounting]
  FB --> CAP
  RC[Recovery / Clock / Health] --> RG
  RC --> J
  FB --> RC
  ORCH[Session Orchestrator e registro strumenti] --> RC
  ORCH --> RS
```

Questa è la mappa funzionale del percorso corrente. Il grafo statico degli import è più intrecciato: `market_observer` importa metriche del selector e validazione research; il selector V2 importa il digest dal recording; Recovery dipende anche da funzioni private condivise di altri moduli. Non è corretto descriverlo come una Clean Architecture stretta. Il dettaglio riproducibile è nell’allegato `component_import_graph.json`.

**Invarianti da conservare:** un solo owner seriale; book ridotto e deduplicato da una sola autorità; nessun retiming o riordino per nascondere eventi tardivi; totale inventario per strategia, capacità eseguibile per desired book, saldo disponibile per nuovi PLACE; niente rilascio anticipato delle riserve su cancel incerti; Risk e Recovery possono solo limitare l’azione; sessione fallita in quarantena; nessuna liquidazione o azzeramento contabile automatici. [integration/integration_files/capital_cycle_snapshot.py:20](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/capital_cycle_snapshot.py:20>), [integration/integration_files/market_event_adapter.py:1](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/market_event_adapter.py:1>), [recovery/recovery_files/recovery_gate.py:32](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/recovery_gate.py:32>).

## 3. Matrice REUSE / ADAPT / REPLACE / ADD / UNKNOWN

REPLACE indica sostituire il modulo selezionato nel nuovo percorso Hyperliquid, conservando il percorso MEXC. Non indica eliminare componenti già qualificati.

| Componente | Decisione | Intervento minimo e limite |
|---|---|---|
| MarketState / metriche pure | REUSE | Vista strategica invariata; adapter fornisce BBO e tempi con provenienza esplicita. |
| Identità Instrument / registry | ADAPT | Identità venue+network+kind+asset/token ID, quote e metadata version; preservare payload e default MEXC legacy. |
| Decoder, bootstrap e reducer MEXC | REPLACE | Nuovo adapter snapshot Hyperliquid; non simulare fromVersion/toVersion inesistenti. |
| Book/Health supervision | ADAPT | Distinguere stato strutturalmente valido, fresco, connesso e copertura sufficiente. |
| Observer e Pair Selection V1 | ADAPT | Formule riusabili, ingressi/gate/categoria/listing/precisione venue-specific. |
| V2 research shadow | ADAPT | Nuova versione di provenance/recording; nessuna promozione automatica a trading. |
| Quote Engine / inventory / volatility / sizing | REUSE + ADAPT | Conservare policy; introdurre contratto di griglia capace di validare prezzi Hyperliquid senza aggiungere networking. |
| OMS diff/planner/stati/riserve | REUSE | Aggiungere boundary di incertezza e mapping cloid; non rifare lifecycle già testato. |
| Risk core | REUSE | Nuovi health reading per remote exposure, signer, reconciliation e ambiente; nessun ALLOW implicito. |
| Accounting / balances | ADAPT | Fee effettive con valuta e segno, ledger movimenti, saldi total/hold coerenti. |
| PaperExchange | ADAPT | Profilo maker-only esplicito; modellare i limiti dei snapshot e qualificare le assunzioni di fill. |
| Raw recorder / replay | ADAPT | Envelope Hyperliquid versionati, raw payload, tipo snapshot, contatori, source/network e gap. |
| Trade ID Store | ADAPT | Chiave composta per trade pubblico; mantenere scope effimero distinto da ledger fill persistente. |
| Durable Journal / seal / verificatori | REUSE + ADAPT | Eventi di dispatch/risposta/reconcile/nonce; schema nuovo solo dove necessario. |
| Recovery Coordinator | ADAPT + ADD | Conservare facade e gate; aggiungere live coordinator/backend e riconciliazione remota verificabile. |
| Clock domains / epoch arithmetic | REUSE + ADAPT | Aritmetica e barrier riusabili; nuova qualifica pubblica e nuovi bound del feed. |
| Orchestrator | ADAPT | Nuove capability per venue/mode; resta un supervisore, senza chiavi o chiamate private. |
| CCXT Pro trasporto pubblico | ADAPT | Wrapper ristretto, hash/versione fissati e contract test; validazione semantica STARK indipendente dalla cache. |
| CCXT execution adapter | UNKNOWN | Candidato da decidere dopo chiusura F03–F11; non approvato per inoltro diretto di richieste. |
| Signer, nonce owner, secret provider | ADD | Boundary ristretto, durabilità e allowlist azioni; niente master key nell’orchestratore. |
| Remote order/fill/balance reconciliation | ADD | Fonte account corretta, paginazione, identità persistenti e gestione unknown. |
| SDK ufficiale / coincurve | UNKNOWN / non obbligatori oggi | Opzioni da valutare separatamente; non necessari alla diagnostica o al feed pubblico. |
| Qualifica testnet/mainnet, SLA, capacità e edge | UNKNOWN | Non misurati in questo audit. |

## 4. Finding con evidenza, impatto e riproduzione

### F01 — HIGH — Identità e ammissione sono MEXC/USDT-specifiche

**Tipo:** gap d’integrazione dimostrato. **Evidenza:** [common/instrument.py:29](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/common/instrument.py:29>) impone USDT e market ID base+quote; [pair_selection/selector_files/market_universe_updated.py:22](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/pair_selection/selector_files/market_universe_updated.py:22>) richiede API-list e LIMIT_MAKER; [integration/integration_files/venue_preflight.py:15](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/venue_preflight.py:15>) legge filtri e permessi MEXC. V2 dipende anche da `conceptPlates`: [pair_selection/selector_files/discovery_features.py:33](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/pair_selection/selector_files/discovery_features.py:33>).

**Impatto:** strumenti Hyperliquid vengono rifiutati o classificati UNKNOWN; rinominarli in ETH/USDT rischierebbe una falsa identità. Il venue distingue token ID, indice spot e asset ID per azioni, con valori diversi fra reti. [Asset IDs ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/asset-ids).

**Riproducibilità:** fixture `TEST/USDC`, ID `@1`: Instrument rifiuta, gate V1 restituisce zero mercati. **Proposta:** identità versionata e adapter di eligibility specifico; nessun weakening del vecchio gate. **Accettazione:** mapping metadata→strumento→wire verificato, collisioni di nome/rete rifiutate, legacy invariato.

### F02 — HIGH — Snapshot L2 e ticker Hyperliquid non soddisfano il percorso dati esistente

**Tipo:** incompatibilità dimostrata. **Evidenza:** [integration/integration_files/market_event_adapter.py:62](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/market_event_adapter.py:62>) esige esattamente MexcCausalDriver; [market_data/market_files/mexc_client.py:29](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/mexc_client.py:29>) consuma ticker con BBO, size e timestamp. Nell’installato, [ccxt/pro/hyperliquid.py:300](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/pro/hyperliquid.py:300>) resetta il book da ogni snapshot; [ccxt/async_support/hyperliquid.py:1398](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1398>) produce ticker senza timestamp e con bid/ask derivati da `impactPxs`, assenti nel contesto spot.

**Impatto:** il semplice cambio di exchange non offre un MarketState pronto; delta MEXC, profondità e timestamp non possono essere inventati. **Riproducibilità:** due snapshot rimuovono correttamente i vecchi livelli; nonce finale None. Un contesto spot sintetico produce timestamp, bid/ask e quantità None.

**Proposta:** nuovo snapshot owner e BBO dal book/BBO feed, con timestamp exchange e ricezione distinti. Mai interpretare l’assenza fuori dai livelli pubblicati come profondità zero. La documentazione descrive L2 come snapshot e consente 5/20 livelli secondo modalità. [Subscription ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

### F03 — HIGH — Griglia prezzo dinamica e arrotondamento quantità non sono equivalenti ai contratti STARK

**Tipo:** rischio adapter riprodotto. **Evidenza:** [quote_engine/quote_files/quote_engine.py:182](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/quote_engine/quote_files/quote_engine.py:182>) usa tick fisso e rounding BID-down/ASK-up; [integration/integration_files/venue_preflight.py:19](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/venue_preflight.py:19>) verifica un modulo su step statico. [ccxt/async_support/hyperliquid.py:1563](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1563>) arrotonda quantità con ROUND e prezzo a cifre significative/decimali.

**Impatto:** aumento della quantità oltre il budget desiderato o prezzo spostato verso il touch dopo la decisione Risk. La precisione spot richiede fino a cinque cifre significative, limite decimali dipendente da szDecimals ed eccezione per interi; una singola tick size salvata nei metadata non descrive tutte le fasce di prezzo. [Regole ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size).

**Riproducibilità:** amount `0.0016`, step `0.001` → CCXT `0.002`; prezzo `12.34567` → `12.346`. **Proposta:** normalizzazione esatta prima di Risk/capitale e verifica round-trip del serializer; mai aumentare quantità o rendere più aggressivo il prezzo dopo il gate. **Accettazione:** casi ai cambi d’ordine di grandezza, quantità minima, budget esatto e valori non rappresentabili.

### F04 — HIGH — postOnly può essere superato da timeInForce esplicito

**Tipo:** comportamento adapter riprodotto, non ordine trasmesso. **Evidenza:** [ccxt/async_support/hyperliquid.py:2133](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:2133>) sceglie Alo come default quando postOnly è true, poi legge timeInForce da params senza rifiutare il conflitto.

**Impatto:** un futuro gateway che considerasse sufficiente postOnly potrebbe inoltrare GTC e permettere esecuzione taker. **Riproducibilità:** serializer puro in memoria: postOnly true → Alo; postOnly true più timeInForce Gtc → Gtc. Nessuna firma o richiesta di rete.

**Proposta:** contratto maker-only che ammette esclusivamente limit+Alo e rifiuta parametri conflittuali prima del dispatch; verificare anche il payload effettivo. BadAloPx resta un rifiuto del venue, non un motivo per riprovare come taker. [Tipi ordine ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/order-types), [errori ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/error-responses). **Accettazione:** nessun fallback GTC/IOC/market nel profilo maker.

### F05 — HIGH — Parser WebSocket CCXT perde valuta fee e ruolo maker/taker

**Tipo:** discrepanza riprodotta nell’installato. **Evidenza:** [ccxt/pro/hyperliquid.py:769](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/pro/hyperliquid.py:769>) legge fee ma imposta currency USDC e takerOrMaker None; non usa feeToken/crossed. Il payload originale resta disponibile in info.

**Impatto:** saldi e P&L errati per fee in un’altra valuta; diagnostica taker/maker incompleta. **Riproducibilità:** feeToken TEST e crossed false → fee normalizzata in USDC e ruolo None.

**Proposta:** normalizzatore STARK validato sui campi raw, conservando quantità e valuta esatte e identità del fill; usare lo stesso contratto per REST e WS. **Accettazione:** fixture spot buy/sell, maker/taker, fee zero e negative, valuta base/quote/altro; equivalenza REST/WS. Il formato ufficiale espone feeToken e crossed. [Formato fill ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

### F06 — HIGH — Parser REST CCXT somma nuovamente builderFee

**Tipo:** discrepanza riprodotta rispetto al contratto documentato. **Evidenza:** [ccxt/async_support/hyperliquid.py:3412](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:3412>) aggiunge builderFee a fee. La documentazione descrive fee come importo già inclusivo della componente builder. [Info endpoint, fill](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint).

**Impatto:** sovrastima dei costi e divergenza fra ricostruzione REST e flusso WS; una riconciliazione può differire pur leggendo lo stesso fill.

**Riproducibilità:** fee `0.01`, builderFee `0.002`: REST restituisce `0.012`; WS restituisce `0.01`. **Proposta:** usare raw fee come totale e builderFee come dettaglio già incluso; pin di una versione corretta o wrapper locale verificato, senza modificare site-packages durante questo audit. **Accettazione:** contabilità idempotente ed equivalente per lo stesso fill da entrambi i canali, includendo fee rebate.

### F07 — HIGH — Accounting modella fee simulate in quote, non cash flow reali

**Tipo:** limite attuale dei contratti. **Evidenza:** [accounting/accounting_files/accounting_engine.py:41](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/accounting/accounting_files/accounting_engine.py:41>) calcola notional × maker_rate e sottrae sempre quote; [accounting/accounting_files/accounting_models.py:15](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/accounting/accounting_files/accounting_models.py:15>) vieta rate negative e fees_paid_quote negative; [oms/oms_files/execution_response.py:14](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/oms/oms_files/execution_response.py:14>) non porta valuta/importo fee.

**Impatto:** non si può riconciliare correttamente una fee in base, un rebate, fee account-specific, builder cost o movimenti non dovuti ai fill. Una riserva quote simulata non prova il saldo spendibile remoto.

**Riproducibilità:** FeeSchedule con maker_rate negativo rifiutata; lettura delle transizioni dimostra che il fill non può fornire la fee reale. **Proposta:** ledger di movimenti effettivi per asset con fill e fee collegati; mantenere FeeSchedule per simulazione e stime conservative. Conversione a quote solo per reporting con mark/provenienza, mai per fabbricare saldi. **Accettazione:** conservation per token, nessuna doppia fee, separazione trade/transfer/deposito/prelievo/rebate e saldo total/hold verificato.

### F08 — HIGH — Recovery attuale non risolve ordini remoti incerti

**Tipo:** capacità mancante, intenzionalmente esclusa dal contratto corrente. **Evidenza:** [recovery/recovery_files/recovery_coordinator.py:30](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/recovery_coordinator.py:30>) possiede un grafo fresh offline Paper e dichiara assenza di same-session resume; [recovery/recovery_files/prepared_batch_journal.py:51](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/prepared_batch_journal.py:51>) registra batch prima del routing Paper; [recovery/recovery_files/recovery_gate.py:82](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/recovery_gate.py:82>) non autorizza RUNNING dal percorso restore pubblico. L’inventario non contiene gateway o reconciler Hyperliquid.

**Impatto:** journal locale e checkpoint non possono stabilire se un ordine abbia raggiunto il venue dopo un timeout/crash. Assenza dall’elenco open orders non prova cancellazione: può essere filled. Un errore cancel non prova esito finale.

**Riproducibilità:** analisi del call graph e dei gate; nessun test di rete eseguito. **Proposta:** intent durevole, dispatch incerto esplicito, cloid stabile, query ordine/fill/saldi e riconciliazione prima del riarmo; nessuna nuova PLACE di sostituzione a fronte di stato UNKNOWN. **Accettazione:** fault prima/dopo commit/invio/ACK, fill prima dell’ACK, cancel/fill race, crash durante apply e outage oltre retention, tutti convergenti o in quarantena motivata. Nessuna pretesa di exactly-once fra database e rete.

### F09 — HIGH — Nonce signer e cloid richiedono un nuovo owner persistente

**Tipo:** gap di integrazione e rischio dimostrabile staticamente. **Evidenza:** [ccxt/async_support/hyperliquid.py:2210](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:2210>) e [ccxt/async_support/hyperliquid.py:2436](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:2436>) leggono milliseconds senza un allocatore atomico durevole. [oms/oms_files/command_preparer.py:37](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/oms/oms_files/command_preparer.py:37>) genera ID testuali del tipo audit-00000001, non cloid hex a 128 bit.

**Impatto:** richieste nello stesso millisecondo o da processi concorrenti possono riutilizzare nonce; restart o mapping cloid non stabile impediscono riconciliazione sicura.

**Riproducibilità:** lettura delle assegnazioni; sonda ID STARK. Nessuna firma generata. Hyperliquid traccia nonce per signer, conserva una finestra dei 100 più alti e richiede unicità e validità temporale; il signer è distinto dall’account interrogato. [Nonce e agent wallet ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/nonces-and-api-wallets).

**Proposta:** unico nonce owner per signer, allocazione e intent persistenti, lease e high-watermark al restart; mapping collision-safe e durevole ID STARK↔cloid↔oid. Attenzione anche all’expiry: il helper di firma accetta expiresAfter, ma le factory ordine/cancel lette chiamano il signer senza inoltrarlo e restituiscono richieste prive di quel campo ([ccxt/async_support/hyperliquid.py:2283](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:2283>), [ccxt/async_support/hyperliquid.py:2468](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:2468>)); non considerarlo supportato per semplice presenza nell’API low-level. **Accettazione:** collisioni multi-processo, wall rollback, crash, batch ed expiry verificati; definire il comportamento oltre la finestra nonce.

### F10 — HIGH — Inizializzazione CCXT con azioni implicite di builder/referral

**Tipo:** comportamento installato verificato, non attivato su account reale. **Evidenza:** [ccxt/async_support/hyperliquid.py:2087](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:2087>) chiama initialize_client; [ccxt/async_support/hyperliquid.py:1793](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1793>) avvia in parallelo builder approval, referral e lettura abstraction; [ccxt/async_support/hyperliquid.py:1736](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1736>) costruisce setReferrer; [ccxt/async_support/hyperliquid.py:1800](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1800>) tenta approval anche con builderFee false, a 0%.

**Impatto:** chiamare create_orders può comportare azioni firmate ulteriori, costi opzionali e nonce aggiuntivi. Eccezioni assorbite rendono il risultato poco esplicito. L’approvazione builder è distinta dal trading e richiede il main wallet secondo la documentazione. [Builder codes ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/builder-codes).

**Riproducibilità:** metodo di approval sostituito integralmente con mock: builderFee false provoca comunque il tentativo 0%. **Proposta:** gateway allowlist che non consenta bootstrap con side effect impliciti; policy esplicita su builder/referral; approvazioni amministrative fuori dal bot. Non basta disabilitare la fee come singola opzione. **Accettazione:** trace di richieste mostra solo le azioni autorizzate e un nonce per dispatch previsto.

### F11 — HIGH — fetch_trades non è backfill dei trade pubblici nell’adapter installato

**Tipo:** discrepanza semantica verificata. **Evidenza:** [ccxt/async_support/hyperliquid.py:1501](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1501>) richiede un user address e usa userFills/userFillsByTime; [ccxt/async_support/hyperliquid.py:4586](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:4586>) rifiuta l’assenza di account. Non usa un endpoint recentTrades di mercato.

**Impatto:** applicarlo al discovery o al recupero gap produce un errore o il campione dei propri fill, distorcendo trade rate, flow e copertura.

**Riproducibilità:** senza account → ArgumentsRequired; con account fittizio e trasporto completamente mockato → richiesta userFillsByTime. Nessun endpoint contattato. **Proposta:** separare market trades e own fills nei contratti; qualificare una fonte pubblica adatta e la sua retention. Se non si può dimostrare il gap recuperato, dichiararlo e iniziare una nuova finestra di ricerca. **Accettazione:** il backfill di mercato non può richiedere né usare un account; fixture e provenance distinguono rigorosamente le due popolazioni.

### F12 — MEDIUM — Deduplica e scope delle identità non sono trasferibili per nome

**Tipo:** limite di contratto e capacità da adattare. **Evidenza:** [market_data/market_files/trade_id_store.py:1](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/trade_id_store.py:1>) dichiara store effimero; [market_data/market_files/trade_id_store.py:91](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/trade_id_store.py:91>) configura synchronous OFF; [ccxt/pro/hyperliquid.py:723](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/pro/hyperliquid.py:723>) usa ArrayCache per i trade pubblici; [ccxt/pro/hyperliquid.py:615](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/pro/hyperliquid.py:615>) perde il flag isSnapshot dal risultato normalizzato. L’OMS presume fill ID autentici e univoci nel proprio dominio: [oms/oms_files/order_state_machine.py:187](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/oms/oms_files/order_state_machine.py:187>).

**Impatto:** tid isolato, cache CCXT e file di dedup per un driver non sono un ledger persistente account/fill. Il replay di snapshot al reconnect può ridare eventi già applicati. **Riproducibilità:** due trade pubblici identici rimangono entrambi nella cache. Il formato ufficiale suggerisce la tupla tempo-block/coin/tid per l’identità globale dei trade; tid non è un sequence counter contiguo. [Subscription ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

**Proposta:** chiavi normalizzate con venue/network/strumento/tempo/tid per mercato; ledger distinto per own fill/account/oid e discriminanti necessari; confrontare contenuto a parità di identità, evitando collisioni nelle self-trade. Conservare snapshot flag e overlap al backfill. **Accettazione:** duplicato esatto no-op, contenuto discordante fault, restart/REST-WS overlap senza doppio apply.

### F13 — MEDIUM — Clock e completezza sono condizionali; mancano bound Hyperliquid

**Tipo:** gap di qualifica. **Evidenza:** [integration/integration_files/causal_clock.py:83](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/causal_clock.py:83>) usa intervalli con quantizzazione/skew/drift; [integration/integration_files/epoch_clock.py:1](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/epoch_clock.py:1>) separa anchor locale e autorità exchange; [integration/integration_files/market_event_adapter.py:1](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/integration/integration_files/market_event_adapter.py:1>) vieta retiming e riordino. [ccxt/async_support/hyperliquid.py:421](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:421>) implementa fetch_time tramite exchangeStatus.

**Impatto:** un timestamp server disponibile non dimostra completezza di pubblicazione o un upper bound sul ritardo dei trade. I parametri MEXC e il modello Paper non certificano causalità Hyperliquid. Dopo disconnessione, un nuovo L2 snapshot ricostruisce il book osservabile, non tutti i trade/eventi perduti.

**Riproducibilità:** analisi dei contratti; nessuna misura live. **Proposta:** campagna pubblica futura per RTT/skew/cadenza/stall, dominio locale monotonic invariato, epoch e generazioni esplicite. Non ordinare retrospettivamente eventi tardivi per farli passare. **Accettazione:** timestamp uguali/arretrati/futuri, wall jump, silenzio e reconnect con gap rifiutato o quantificato; distinguere UNKNOWN da assenza di trade.

### F14 — HIGH — Mancano security boundary e binding persistenti per il trading decentralizzato

**Tipo:** capacità necessarie non presenti, non secret leak dimostrato. **Evidenza:** Instrument payload contiene soltanto symbol/market_id/base/quote ([common/instrument.py:57](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/common/instrument.py:57>)); il lease è per una directory Paper ([recovery/recovery_files/session_ownership.py:11](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/session_ownership.py:11>)); CCXT ha endpoint mainnet predefiniti e commuta alla testnet tramite sandboxMode ([ccxt/pro/hyperliquid.py:47](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/pro/hyperliquid.py:47>)). Il client MEXC rifiuta credenziali ([market_data/market_files/validated_mexc.py:46](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/validated_mexc.py:46>)), ma ciò non crea un boundary di signing Hyperliquid.

**Impatto:** senza un contratto nuovo è possibile progettare un riuso erroneo di journal, identità, signer o piano fra ambienti/account. Non è stata osservata una connessione mainnet né una chiave esposta.

**Riproducibilità:** schema/constructor review; sonda sandbox locale conferma REST/WS testnet e flag coerenti. **Proposta:** binding immutabile venue/network/mode/account/signer/instrument in genesis, consent, directory, cache e checkpoint; secret provider ristretto, master key fuori dal runtime trading, allowlist azioni e host, redazione dei log. **Accettazione:** ogni mismatch blocca prima di I/O/dispatch; paper senza signer, testnet senza host mainnet, mainnet senza fallback automatico. Piano di revoca verificabile e operatore identificato.

### F15 — MEDIUM — Il limite di decompressione Research può essere superato prima del rifiuto

**Tipo:** difetto attuale riprodotto. **Evidenza:** [research/research_files/research_evidence.py:73](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/research_files/research_evidence.py:73>) esegue prima decompress con output limitato, poi gzip.decompress sull’intero input per CRC/trailer; soltanto dopo controlla la lunghezza. Quest’ultima chiamata alloca output senza limite.

**Impatto:** una registrazione compressa manipolata può consumare memoria oltre il budget ed interrompere il processo di analisi. Il fatto che alla fine venga rifiutata non limita l’allocazione precedente. Il caso concreto riguarda input file del builder offline, non un exploit remoto dimostrato.

**Riproducibilità:** fixture innocua di 8.192 byte espansi con budget dichiarato 4.096: il probe osserva l’allocazione completa di 8.192 prima dell’errore. Nessun carico di memoria elevato generato.

**Proposta:** verifica gzip streaming limitata su tutti i membri, CRC e trailer inclusi; fermarsi al byte budget+1 prima di allocazioni integrali. **Accettazione:** payload oltre budget, multi-member, CRC errato, trailer troncato e rapporto di compressione elevato producono rifiuto con memoria limitata.

### F16 — MEDIUM — Qualifica della suite incompleta per il target e dipendente da pin storici

**Tipo:** gap di evidenza per il target Hyperliquid. **Evidenza:** [run_tests.py:13](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/run_tests.py:13>) definisce live opt-in e collection; [research/run_mexc_reconnect_integrity.py:34](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/run_mexc_reconnect_integrity.py:34>) e [research/run_mexc_book_coverage_ab.py:51](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/research/run_mexc_book_coverage_ab.py:51>) confrontano Python e platform string con campagne congelate. Questi sono guard legittimi di provenienza: i loro risultati non sono automaticamente trasferibili ad altri ambienti. Gli otto problemi citati in vecchi report non vengono attribuiti alla suite corrente.

**Impatto:** un conteggio totale di test non equivale a suite verde, branch coverage, recovery reale o compatibilità Hyperliquid. I test nuovi sull’adapter non esistono nel checkout; le sonde dell’audit non sono una suite di accettazione integrata.

**Riproducibilità:** esito corrente e ID nel §5; nessun guard indebolito. **Proposta:** distinguere test puri portabili da qualifica ambiente/campagna; fixture esplicite per ogni provenance storica; aggiungere contract/adversarial test Hyperliquid nel piano successivo. **Accettazione:** baseline spiegata per ID, nessun errore non classificato, identity verification completa e copertura dei failure mode richiesti. Nessuna percentuale di coverage inventata.

### F17 — LOW — Documentazione storica può essere letta come stato corrente

**Tipo:** drift documentale. **Evidenza:** [docs/STARK_SESSION_ORCHESTRATOR/07_CONSOLIDATED_REPORT.md:3](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/docs/STARK_SESSION_ORCHESTRATOR/07_CONSOLIDATED_REPORT.md:3>) dichiara un branch non unito a master, mentre il codice descritto è presente nel master auditato; [docs/STARK_SESSION_ORCHESTRATOR/06_SUCCESSION_AND_INVENTORY_PROPOSAL.md:3](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/docs/STARK_SESSION_ORCHESTRATOR/06_SUCCESSION_AND_INVENTORY_PROPOSAL.md:3>) è ancora una proposta e cita un prototipo non corrispondente al percorso implementato corrente.

**Impatto:** si possono confondere proposta, implementazione offline, rilascio ed autorizzazione. **Riproducibilità:** confronto documenti, inventario e HEAD locale. **Proposta:** indice di stato per capability e commit, documenti storici marcati come superati senza riscriverne l’evidenza. **Accettazione:** un operatore identifica da un solo indice ciò che è implementato, qualificato, rilasciato e autorizzato.

### F18 — LOW — Accoppiamento di helper fra layer aumenta il costo di adattamento

**Tipo:** debito architetturale osservato. **Evidenza:** [market_data/market_files/market_observer.py:18](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/market_data/market_files/market_observer.py:18>) importa selector e research; [pair_selection/selector_files/research_selector_v2.py:13](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/pair_selection/selector_files/research_selector_v2.py:13>) importa digest del recording; [recovery/recovery_files/fresh_session.py:56](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_files/fresh_session.py:56>) usa helper privati condivisi. Il coordinamento recovery è molto concentrato in fresh_session.

**Impatto:** cambi a helper/provenance possono invalidare molte qualifiche e rendere meno evidente il confine venue/core. Non è una prova di bug economico o dipendenza circolare fallita.

**Riproducibilità:** import graph completo allegato. **Proposta:** durante l’integrazione introdurre soltanto le porte minime necessarie; eventuale estrazione di helper puri con differenziali e identity test. Nessuna ristrutturazione generale preventiva. **Accettazione:** Quote/Risk restano senza rete e side effect; default, formule, reason string e journal legacy invariati dove dichiarato.

## 5. Test e controlli effettivamente eseguiti

| Controllo | Esito corrente |
|---|---|
| Parsing di tutti i sorgenti Python tracciati | 727 file, nessun errore sintattico |
| Suite FULL, stessa collection del runner del repository | 4.389 test / 255 moduli; 325,46 s; 4.383 pass, 3 skip, 3 ERROR nel run raw |
| Rerun di due moduli con guard audit corretto | 16/16 pass, compresi i tre ID precedentemente in errore; stessi sorgenti e test |
| Evidenza combinata per ID | **4.386 pass, 3 skip, zero errori irrisolti su 4.389 ID** |
| Completezza della raccolta | zero identity problems, zero fixture error; nessun test mancante o duplicato nel run FULL |
| Determinismo mirato | 78/78 pass per ciascuno dei seed 0 e 12345; stessi ID/esiti; OMS confronta payload con riferimento fisso |
| Runtime attestation | QUALIFIED_RUNTIME, Python 3.14.7, DLL SQLite 3.54.0 effettivamente caricata |
| Verifica integrale runtime | VERIFIED, 4.670 file, zero missing/extra/changed |
| Dependency consistency offline | pip check: nessun requisito dichiarato incompatibile |
| Conservazione repository | 1.898 hash tracciati identici; stato Git prima/dopo identico; HEAD invariato |

**Interpretazione rigorosa:** il report raw FULL conserva correttamente verdict FAIL. I suoi tre errori sono RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME: il controllo esterno dell’audit aggiungeva il proprio percorso agli import, e l’attestazione lo rifiutava. È stato rimosso soltanto quel percorso dopo l’installazione dell’audit hook, poi ripetuti i due moduli invariati. Non è stato eseguito un secondo FULL interamente verde; l’evidenza finale combina il FULL con il rerun e conserva entrambi. Nessun test è stato saltato o indebolito per ottenere il risultato.

Prima del run utilizzabile sono stati interrotti due tentativi non qualificanti: il primo guard bloccava anche il socketpair locale di asyncio; nel secondo la sandbox Windows impediva il completamento del socketpair. Il run da 325,46 s è stato eseguito consentendo il solo funzionamento locale necessario. Questi tentativi non entrano nei conteggi di qualifica. Le variabili d’ambiente sono state limitate a una allowlist di sistema, senza credenziali. Il guard blocca connessioni esterne nei processi che lo caricano; i sotto-processi Python con -E ignorano PYTHONPATH, quindi il guard non è una prova di isolamento OS universale. I test di quei percorsi sono stati esaminati come offline e non sono state attivate modalità live.

I tre skip sono già espliciti nel repository: due metodi ereditati dell’accelerazione v2, coperti rispettivamente da test v3/v4, e un confronto diagnostico v2 non applicabile a sessioni v4. ID e motivi integrali sono nell’allegato dei test. Non sono test Hyperliquid saltati dall’audit.

La suite include crash di processo, journal/WAL, duplicate/late fill, timing e clock, evidence tampering, bounded state, lifecycle e gate. Il risultato non estende queste prove a un venue remoto. I vecchi report con 3.373/4.098 test e otto problemi Research sono storici; il presente audit usa i conteggi e gli ID correnti.


### Prove diagnostiche sull’adapter installato

Le sonde sono esterne al repository e usano fixture sintetiche. Non creano account, non generano chiavi o firme e non contattano endpoint. Il controllo ALO chiama soltanto il serializer unsigned in memoria; i controlli approval e fetch_trades sostituiscono integralmente il trasporto con mock.

| Prova | Risultato |
|---|---|
| Identità TEST/USDC, @1 | Rifiuto Instrument; zero admission V1 |
| L2 snapshot successivi | Reset corretto; vecchi livelli assenti; nonce None |
| Ticker contesto spot | timestamp/BBO/size non disponibili |
| Duplicato trade pubblico | Due elementi rimangono nella cache |
| Fee WS contro REST | USDC/0.01 contro TEST/0.012, con raw fee 0.01 e builder 0.002 |
| Quantità | 0.0016 → 0.002 |
| postOnly in conflitto | Gtc prevale su default Alo |
| Builder fee disabilitata | Mock riceve comunque approval 0% |
| fetch_trades | Senza account rifiuta; con account fittizio usa own fills |
| Sandbox | URL REST e WS testnet, sandboxMode true |
| FeeSchedule rebate | Rifiutato dal modello corrente |
| Gzip oltre budget | Allocazione integrale prima del rifiuto, fixture 8 KiB |

Evidenza completa: `offline_probes.json`, script riproducibile `offline_probes.py`, hash dei quattro sorgenti CCXT esaminati. Non sono stati modificati site-packages o test del repository.

### Verifiche non eseguite / non dimostrate

- Nessun endpoint pubblico di mercato Hyperliquid/MEXC contattato dai test di questo audit; la consultazione web riguarda esclusivamente documentazione e sorgenti ufficiali.
- Nessun endpoint account/privato, order placement, cancellazione, firma, wallet, saldo reale o revoca.
- Nessuna campagna testnet o mainnet, latenza geografica, rate-limit soak, outage reale o verifica della retention effettiva del venue.
- Nessuna prova di power-loss fisico/storage hardware. Crash di processo e atomicità SQLite non sono equivalenti a perdita di alimentazione dell’host.
- Nessuna firma EIP-712 eseguita; compatibilità del signer e relativi vettori di recovery della firma restano da qualificare.
- Nessuna installazione dell’SDK o coincurve, né risoluzione di una nuova dependency closure.
- Nessuna misura numerica di line/branch coverage o certificazione delle dipendenze contro tutte le vulnerabilità note; pip check verifica compatibilità dichiarata, non sicurezza.
- Nessuna certificazione dei secret nel filesystem privato, della storia Git intera, dei permessi OS o del deployment. Non è stata letta o usata alcuna credenziale.
- I risultati storici di mutation, soak e prove economiche sono documentazione di supporto, non campagne rieseguite qui.

## 6. Hyperliquid: contratti, sicurezza e recovery decentralizzata

### Dati, gap e identità

Lo snapshot L2 va sostituito integralmente; il reducer MEXC a versioni adiacenti non va riutilizzato mediante nonce inventati. Il driver deve distinguere payload originale, ricezione locale, update applicato e snapshot effettivamente consumato. Il numero di trade non è deducibile dalle variazioni del book; `n` non identifica gli ordini individuali né la nostra queue position. Depth coverage fuori dal range ricevuto resta UNKNOWN.

Per trade di mercato e fill account servono due contratti e ledger separati. Una tupla composita identifica il trade; il fill deve anche essere attribuito all’account e all’ordine. Snapshot iniziali, duplicati da reconnect e sovrapposizioni REST/WS non producono nuovo cash flow. Duplicati discordanti generano fault, non last-write-wins. Non assumere incrementi contigui di tid.

Il recupero deve dichiarare il limite di osservazione. I fill per intervallo hanno paginazione e retention limitate; la documentazione indica fino a 2.000 fill per risposta e disponibilità degli ultimi 10.000. Una disconnessione che eccede la storia accessibile non può essere dichiarata riparata per sola assenza di ordini aperti. [Info endpoint ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint). La raccomandazione ufficiale di riconnettersi e usare snapshot/query non costituisce prova di backfill illimitato per ogni feed. [WebSocket ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket).

### Ordini, quantità e commissioni

Il nuovo boundary deve validare esattamente price/size, min notional e asset ID dopo la normalizzazione, preservando la non aggressività maker e il budget. Nessun rounding successivo può cambiare il rischio autorizzato. Il valore minimo spot documentato è espresso nella quote; non generalizzare valori hardcoded senza metadata e contratto applicabile. [Errori ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/error-responses).

Il profilo maker accetta soltanto limit+Alo, tratta il rifiuto post-only come esito economico/operativo esplicito e non degrada a taker. I fill reali prevalgono sulle stime: importo fee, asset e segno vanno contabilizzati dal payload autorevole. Le fee pubblicate per tier, sconti o builder non sono state attribuite al tuo account; restano dati da acquisire in una fase autorizzata. [Fee ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees).

### Firma, agent wallet e revoca

La catena di firma L1 non va confusa con la firma di azioni amministrative user-signed. L’SDK usa hash dell’azione, nonce e vault/expiry, poi un payload EIP-712 dell’agente; CCXT contiene una propria implementazione. Msgpack field order, canonicalizzazione dei numeri, indirizzi e distinzione mainnet/testnet sono parte del contratto. La verifica locale del signer recuperato non basta da sola a dimostrare equivalenza con il payload del venue. [Guida ufficiale signing](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/signing), [implementazione SDK ufficiale](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/hyperliquid/utils/signing.py).

Nell’adapter installato il dominio L1 è Exchange/version 1/chainId 1337 con verifying contract zero; il phantom agent distingue le reti tramite source a/b, scelto da sandboxMode. È stato verificato staticamente in [ccxt/async_support/hyperliquid.py:1591](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1591>) e [ccxt/async_support/hyperliquid.py:1613](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/async_support/hyperliquid.py:1613>). Questo dominio non va sostituito con l’identificativo HyperEVM per analogia; non è stata prodotta alcuna firma per provarlo contro un account.

Il processo trading dovrà avere soltanto il signer agent necessario, con account address separato ed esplicito per le query; chiavi master e operazioni amministrative restano fuori dal bot. La revoca deve comprendere inventario delle autorizzazioni, stop delle nuove azioni e verifica della cessazione del potere dell’agente: revocare un signer non dimostra che ordini o posizioni siano chiusi. La documentazione avverte che il pruning dello stato nonce dopo deregistrazione può rendere rischioso il riuso dello stesso agente; il runbook dovrà evitare il riuso. [Nonce e API wallet ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/nonces-and-api-wallets).

Questo audit non dimostra tutti i permessi effettivi di un agent sul tuo account e non crea un agente. L’allowlist locale deve escludere trasferimenti, prelievi, approvazioni, modifiche account e builder non espressamente autorizzati, anche se la libreria espone tali metodi.

### Ordine incerto e riconciliazione autorevole

Protocollo proposto, da implementare solo dopo approvazione:

1. Validare instrument/network/account, capitale, Risk, clock, ALO, cloid e limiti prima del dispatch.
2. Allocare il nonce in modo esclusivo e salvare atomicamente intent, payload canonicalizzato e mapping identità prima dell’invio.
3. Registrare risposta, timeout o dispatch incerto senza trasformare timeout in rejection.
4. Riconciliare oid/cloid, fill e saldi del conto effettivo, con watermark, overlap e deduplica. Gli endpoint ufficiali permettono query ordine per oid o cloid; `unknownOid` resta un risultato da interpretare con visibilità e altri dati, non una prova universale di mancato invio. [Info endpoint ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint).
5. Mantenere riserve conservative e veto a nuove aperture finché l’esposizione non è risolta. Cancel retry e riarmo richiedono una policy esplicita; cancellazione confermata, filled e inesistenza sono esiti distinti.
6. Applicare fill/fee/movimenti in modo idempotente e confrontare il ledger con saldi/hold autorevoli. Il confronto deve riferirsi a una finestra coerente; tre risposte REST indipendenti non diventano automaticamente uno snapshot atomico.
7. Riarmare soltanto dopo prova di consistenza; altrimenti quarantena e decisione umana. Riavvio applicativo o nuova directory non eliminano l’esposizione remota.

Un dead-man switch può aggiungere protezione, ma ha requisiti e limiti propri: non sostituisce conferma di cancel o riconciliazione. La documentazione prevede scheduleCancel con almeno cinque secondi di anticipo e un limite giornaliero dei trigger. [Exchange endpoint ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/exchange-endpoint). Budget richieste e capacità cancel devono considerare limiti IP/account/WS e lasciare margine alle operazioni di sicurezza. [Rate limits ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/rate-limits-and-user-limits).

### Python 3.14.7, CCXT, coincurve e SDK

Il runtime osservato importa CCXT e supera attestazione, integrity verify e dependency check. È una prova per questo runtime Windows preciso, non per ogni ambiente Python 3.14.7.

La radice non fornisce un pyproject/requirements/lock convenzionale. Esiste però una closure di versioni esplicita in [recovery/recovery_tools/stark_runtime.py:28](<C:/Users/flavi/Documents/Python/Progetti/trading_bot/recovery/recovery_tools/stark_runtime.py:28>) e una procedura di build/verifica con hash degli archivi, file e distribuzioni: non è corretto dichiarare le dipendenze prive di pin. La portabilità del deployment oltre questo runtime Windows resta da qualificare; il lease attuale rifiuta piattaforme diverse.

`coincurve` non è installato. Nel CCXT effettivo, [ccxt/base/exchange.py:1694](<C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/Lib/site-packages/ccxt/base/exchange.py:1694>) tenta coincurve per secp256k1 e ripiega su cryptography, che è installato alla versione 50.0.1. **Non è dunque una dipendenza obbligatoria dimostrata del percorso Hyperliquid CCXT.** Questa conclusione deriva dal codice; non è una qualifica funzionale o prestazionale della firma, che qui non è stata esercitata.

L’SDK ufficiale consultato dichiara eth-account, eth-utils, websocket-client, requests e msgpack; non dichiara coincurve come dipendenza diretta. Il vincolo Python ammette 3.14, ma i classifier esposti arrivano a 3.13: non prova una qualifica completa su 3.14.7. Non è installato nel runtime auditato. [Manifest ufficiale SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/pyproject.toml).

Decisione raccomandata: nessuna libreria aggiunta preventivamente. CCXT Pro come candidato per dati pubblici; SDK ufficiale come riferimento per vettori e confronto offline. Scelta del signer/execution client dopo un confronto verificato, mantenendo un solo owner dei nonce. Se cambia la closure del runtime, nuova attestazione e qualifica dedicata; non alterare il runtime MEXC già congelato.

### Separazione degli ambienti

| Modalità | Dati | Esecuzione | Identità e storage |
|---|---|---|---|
| Offline replay | Fixture / catture locali | Simulazione | Nessun signer, network origin della cattura esplicito |
| Paper con dati pubblici | Fonte public dichiarata | Solo PaperExchange | Nessun signer; capitale simulato; namespace distinto |
| Testnet | Host testnet fissati | Solo dopo autorizzazione futura | Account/signer, asset ID e root dedicati; nessun fallback mainnet |
| Mainnet | Host mainnet fissati | Non disponibile/approvata oggi | Autorizzazione distinta, budget e limiti dedicati; mai riuso implicito della testnet |

## 7. Piano incrementale, dipendenze e criteri di accettazione

Tutte le fasi sotto sono **proposte**, non eseguite né autorizzate dall’audit. Una sola linea principale di lavoro: prima dati e contratti, poi simulazione e recovery, infine eventuale esecuzione limitata. L’edge economico rimane un gate distinto dalla qualità software.

| Fase | Dipendenze | Output concreto | Criterio di accettazione / stop |
|---|---|---|---|
| P0 — Baseline e contratti | Approvazione dell’implementazione | ADR su mercato/rete/account/mode, schema Instrument e capability; baseline test per ID | Nessun errore non classificato; hash baseline congelati; nessuna capability live abilitata |
| P1 — Adapter pubblico offline | P0; F01–F03, F11–F13 | Parser metadata/L2/BBO/trade, provenance e fixture registrabili; wrapper CCXT ristretto | Contract test sulle fonti raw; snapshot reset; BBO/size coerenti; identity e metadata mismatch rifiutati; zero credenziali/network nei test |
| P2 — Acquisizione pubblica di ricerca | P1; autorizzazione specifica alla raccolta | Dataset riutilizzabile con gap, cadence, precisione, clock, reconnect e coverage | Budget e limiti preregistrati; niente own fills usati come mercato; gap non riparabili espliciti; latency/completezza ancora condizionali dove non dimostrate |
| P3 — V1/V2, shadow e Paper | P1/P2; chiusura F15 | Adapter di eligibility, MarketState, evidence builder e replay; profilo maker-only | MEXC differenziale invariato; V2 resta research; replay cross-seed; nessun P&L presentato come rendimento reale; limiti di coda/profondità dichiarati |
| P4 — Ledger reale e remote recovery offline | P0/P1; F05–F09/F12/F14 | Fee/cash ledger, mapping cloid/oid, nonce owner, intent/dispatch/reconcile journal; fake venue avversario | Fault matrix completa: unknown outcome mantiene veto e riserve; duplicati e race no doppio apply; restart converge o quarantena; mismatch rete/account impossibile |
| P5 — Signer ed execution client | P4; decisione CCXT vs SDK; F04/F10 | Runtime dedicato, action allowlist, signing vectors e secret boundary | Nessun bootstrap amministrativo implicito; vettori EIP-712 confrontati; nonce concorrenti univoci; ALO invariabile; nessun master secret nei processi non necessari |
| P6 — Qualifica testnet | P3–P5; approvazione operativa distinta | Report ordini/cancel/fill/reconnect/crash con piccoli budget testnet | Contabilità e remote reconciliation verificate; kill/revoca testati; timeout e unknown non generano replacement; host/mainnet negativi passano |
| P7 — Decisione eventuale mainnet | P6; prova economica e decisioni umane | Protocollo canary con size, perdita, tempo, operatore e rollback definiti | Nessun HIGH aperto applicabile; evidenze live specifiche; autorizzazione nuova ed esplicita; nessuna promozione automatica |

La matrice avversaria di P4/P5 deve includere: risposta persa dopo accettazione, invio non avvenuto, ACK ritardato, fill prima dell’ACK, partial fill/cancel race, fill tardivo dopo cancel, evento duplicato discordante, snapshot ristampato, ordine esterno sconosciuto, saldo modificato fuori bot, rate limit durante drain, disco pieno, COMMIT ambiguo, crash in ogni boundary, clock rollback, riuso nonce, collisione cloid e retention esaurita. Questo è il minimo utile per la sicurezza richiesta; non nuove feature strategiche.

## 8. Regressioni e rollback

| Rischio | Strategia preventiva | Rollback verificabile |
|---|---|---|
| Cambio payload Instrument/schema | Nuovo schema e compatibility adapter, fixture legacy conservate | Selezionare il percorso legacy; non migrare in-place journal storici |
| Rounding altera quote/budget | Goldens numerici BID/ASK e serializer round-trip | Disabilitare la capability Hyperliquid; nessun cambio silenzioso alle formule MEXC |
| Aggiornamento CCXT invalida pin MEXC | Runtime separato e hash dell’adapter Hyperliquid | Ritornare al runtime precedente; mantenere evidenze e dependency manifest |
| Nuova fee cambia P&L simulato | Modalità simulated schedule separata da actual fees | Ripristinare il profilo Paper legacy, senza riscrivere ledger reali |
| Snapshot feed induce fill simulati troppo favorevoli | Profilo di simulazione versionato e analisi di sensibilità | Tornare a ricerca/shadow; conservare dataset e dichiarare non qualificato il modello |
| Codec/checkpoint rompe replay | Reader versionati e differenziali da genesis | Copia immutabile delle prove; mai downgrade distruttivo del DB |
| Reconnect riapplica fill o perde ordini | Ledger durable e reconciler indipendente dal watch cache | Veto nuove aperture, risoluzione remota dell’esposizione e quarantena |
| Fallimento operativo mainnet futuro | Stop nuove aperture, cancel consentiti e query autorevoli | Il rollback software non annulla ordini/fill onchain; riarmo solo dopo reconcile |

Prima di ogni release: stessa collection legacy verificata per identità; test mirati della fase; source manifest; differenziale di decisioni, reason string, riserve, journal e replay dove deterministici. Non richiedere identità byte di artefatti con UUID, tempi di ricezione o segmentazione non deterministici: confrontare stato semantico e provenance. I test di crash restano distinti dai test di power-loss fisico.

Il rollback non deve mai usare una nuova session root per aggirare un predecessore irrisolto, azzerare saldo/P&L, cancellare evidenza o liquidare automaticamente. L’inventario residuo conserva costo e identità; i gate di successione restano chiusi finché la relativa capability non è qualificata e rilasciata.

## 9. Questioni che richiedono dati o decisioni umane

| Decisione/dato | Perché serve | Quando |
|---|---|---|
| Prima fase desiderata: sola ricerca/paper o futura esecuzione reale | Delimita il lavoro approvato; il piano raccomanda iniziare P0/P1 | Prima dell’implementazione |
| Primo mercato spot e quote asset; identità del token, non solo ticker | Wrapped/remapped asset e rete devono essere inequivoci | P0 |
| Account standard/unified/portfolio, eventuale subaccount/vault | Determina saldi, hold e contratto di query; non inferibile dal codice | Prima del ledger reale |
| Uso esclusivo del conto o presenza di operatori/altri bot | Riconciliazione e nonce devono gestire attività esterna | P4 |
| CCXT ristretto o SDK per execution/signing | Valutare side effect, qualità parser, precisione e closure | P5, dopo contract test |
| Policy su builder/referral e relativi costi | Non accettare default amministrativi/commerciali impliciti | P5 |
| Custodia signer, chi può revocare e gestire un incidente | Confine operativo di sicurezza non presente nel repo | Prima di qualsiasi firma |
| Host di esecuzione, disponibilità e budget latenza/disk | Le prove Windows locali non qualificano VPS/Linux o SLA | Prima di qualifica operativa |
| Fonte e retention per trade pubblici e own fills | Determina gap recuperabili e necessità di archivio | P2/P4 |
| Fee effettive del conto e valuta dei costi | Necessarie per ledger e fattibilità economica | Prima di qualsiasi stima live |
| Budget di capitale/perdita, limiti di esposizione e trattamento residui | Nessun valore deve essere scelto implicitamente dall’audit | Solo per eventuale fase operativa |
| Standard di evidenza economica | Baseline attuale dichiara nessun edge validato | Prima della decisione mainnet |

Non serve fornire chiavi o credenziali per approvare P0/P1. Nessuna decisione qui vale come autorizzazione a creare wallet, firmare, inviare ordini o attivare mainnet.

## 10. Allegati e limiti delle fonti

- [Esiti per componente, errori/rerun e skip](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/TEST_EVIDENCE.md>)
- [Evidenza test strutturata con report FULL originale](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/TEST_EVIDENCE.json>)
- [Report raw FULL e identity verification](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/suite_verified/SUITE_REPORT.json>)
- [Esiti del rerun, per test ID](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/rerun_attestation.ndjson>)
- [Sonde sintetiche e hash dell’adapter installato](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/offline_probes.json>)
- [Attestazione, verifica runtime e dependency check osservati](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/runtime_evidence.json>)
- [Inventario completo dei 727 sorgenti Python](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/SOURCE_INVENTORY.md>)
- [Indice dei 383 documenti Markdown e dichiarazioni di stato](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/DOCUMENT_INDEX.md>)
- [AST: import, classi e funzioni con linee per ogni sorgente](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/inventory.json>)
- [Dependency map statica per componente](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/component_import_graph.json>)
- [SHA-256 iniziali dei 1.898 file tracciati](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/source_manifest_before.json>)
- [SHA-256 finali del repository operativo](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/source_manifest_after.json>)
- [Confronto repository/copia e conservazione dei sorgenti](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/preservation.json>)
- [Stato Git iniziale](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/git_status_before.txt>)
- [Stato Git finale identico](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/git_status_after.txt>)
- [Modifica locale preesistente, non applicata dall’audit](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/local_source_diff.patch>)
- [Script diagnostico riproducibile, senza firma o trasporto reale](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/offline_probes.py>)
- [Manifest degli artefatti finali](<C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/audit_hyperliquid_20261019/AUDIT_MANIFEST.json>)

Le fonti web sono documentazione e repository ufficiali Hyperliquid/CCXT/SDK, consultati il 19 ottobre 2026. Il sorgente **effettivamente installato** prevale sulla descrizione di un adapter più recente. Le pagine SDK su master sono riferimenti dinamici, non una dependency già adottata o un commit del runtime locale.

**Conclusione operativa:** approvabile come prossimo passo soltanto una fase di progettazione/implementazione modulare con perimetro definito; nessun production-ready, affidabilità live o edge economico dichiarati. Audit terminato in sola lettura del repository. Attesa approvazione prima di qualsiasi implementazione.
