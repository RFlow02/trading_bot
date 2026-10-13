# ER05-E1 — Strategy-aware Market Screening Preparation

## Esito e perimetro

**`READY_FOR_MANUAL_PUBLIC_SNAPSHOT / HISTORICAL_ECONOMIC_RANKING_NOT_IMPLEMENTED`.** È pronto un programma manuale per un singolo snapshot pubblico MEXC Spot USDT, con gate verificabili, geometria della strategia Stark, confronto delle shortlist e output JSON/CSV/leggibile. Il percorso operativo pubblico non è stato eseguito in questa fase: la consegna qualifica codice e fixture offline, non una shortlist di mercati reali di oggi.

Baseline effettiva e richiesta: `558ef966f833aba2b83a1c7087969e8d0778a45b`, master. Le modifiche sono soltanto nuove aggiunte in questo package sperimentale. Nessun codice preesistente di Quote Engine, OMS, Accounting, Risk, Recovery, PaperExchange, Pair Selector, Market Data o runner è modificato. Nessuna acquisizione live, credenziale, ordine, raccolta continua o nuova esecuzione di replay economico. L'istruzione diretta dell'utente autorizza commit/push dopo verifica; i comandi live nei documenti precedenti restano riferimenti e non sono stati eseguiti.

Le quattro regressioni di firma ER05-D2 sono già risolte nella baseline ER05-D3. Non sono un blocker corrente e non vengono attribuite allo screening. Resta la suite storicamente non verde, con gli otto problemi frozen di ambiente: confronto effettivo in TEST_RESULTS e results/SUITE_COMPARISON.json.

## Ricognizione e riuso

| Responsabilità | Funzione esistente riusata / osservazione |
|---|---|
| Eligibility tecnica | `filter_gate0`: spot/USDT, active, API IDs, metadata LIMIT_MAKER. La diagnostica aggiunge status/reason per ogni gate, distinguendo dati mancanti da FAIL |
| Budget minimi | `minimum_order_notional`, `is_budget_compatible`, `filter_budget_compatible`: controllo minimo-only esistente, separato dalla normalizzazione delle quantità |
| Ordine preliminare | `prescreen_market_making_candidates`: spread decrescente, volume decrescente, simbolo crescente; nessun nuovo score economico |
| Geometria teorica | `calculate_market_geometry`, `build_quote_ladder`: formule originali, senza duplicarle nel programma |
| Tick e merge reali | `quantize_price` e `generate_quotes`: rounding, livelli coincidenti, merge e minimum notional originali |
| Quantità eseguibili come termini | `normalize_quote_decision`, `quantize_amount_down`, DTO ExecutionConstraints: floor amount, minimum amount e actual notional. Non si prepara/invia alcun ordine |
| Client pubblico | `fetch_mexc_api_symbols` e parser spot CCXT MEXC già installato; load_markets e fetch_tickers esistenti. Nessun client exchange alternativo |
| Ranking storico | PairProfile/SelectorConfig, cinque categorie e metriche pair_metrics: analizzati e conservati. La loro disponibilità temporale non viene simulata con lo snapshot |

Letti AGENTS, i tre moduli Selector richiesti, test_live_market_universe, Quote Engine, replay ER05-C e REPORT ER05-D3. Il test live precedente usa budget di controllo 10 USDT e volume 20.000: rimane invariato. ER05-E1 introduce un file di configurazione distinto, esplicitamente passato al comando. Hash dei riferimenti e preservazione in results/.

## Dati e singola lettura manuale

Il comando richiede `--public-once`, `--config` e una directory output nuova. Non avvia nulla all'import, non legge credenziali e non chiama watch, subscribe, create/cancel order o endpoint privati. Il client REST deriva dal MEXC esistente: il suo fetch_markets ordinario richiede anche i futures nella versione pinned; l'adapter usa invece il parser spot esistente. Il boundary HTTP autorizza soltanto GET verso api.mexc.com sui quattro path dichiarati e rifiuta body, auth, query firmate, altre destinazioni e richieste ripetute.

| Endpoint pubblico | Uso |
|---|---|
| `/api/v3/exchangeInfo` | Metadata spot unificati dal parser esistente |
| `/api/v3/defaultSymbols` | IDs di mercati trading API-enabled, tramite helper esistente |
| `/api/v3/ticker/24hr` | Quote volume riportato direttamente e finestra statistica |
| `/api/v3/ticker/bookTicker` | Bid/ask istantanei pubblici |

Quattro richieste massime, ciascuna al più una volta, rate limiter attivo, timeout request 15 s, deadline complessiva 75 s e chiusura entro 15 s. Nessun retry/acquisizione automatica. L'HTTP del client nativo è stato completamente sostituito nei test; i quattro GET osservati nei test sono **simulati**, non richieste a MEXC.

La quotazione e il volume provengono da endpoint distinti: **non è uno snapshot atomico**. UTC di ricezione/inizio/fine operazioni e timestamp exchange se riportati sono conservati; il timestamp closeTime della statistica 24h non viene attribuito al book. La mancanza di timestamp top resta UNAVAILABLE. Gli hash di stage riguardano il risultato normalizzato dell'operazione, non i byte wire; versione CCXT, configurazione e snapshot di input sono salvati per riprodurre l'analisi.

Se CCXT ha ricostruito quoteVolume da volume/last, quel valore non è usato: il programma richiede il campo raw `quoteVolume` riportato dall'endpoint. Un dato mancante non diventa zero o una misura sintetica. Fallimenti di richieste producono errori per stage, status UNAVAILABLE/INCOMPLETE e exit 2; il client viene chiuso. Zero mercati eleggibili con dati disponibili è invece un esito completo, senza assert artificiale che richieda candidati.

Lo stesso controllo evita di interpretare il default active=False del parser come prova di inattività quando mancano status/isSpotTradingAllowed nei metadata raw. Nel packet quei casi diventano None/UNAVAILABLE; uno stato inattivo con campi noti rimane FAIL. Non si cambia il parser produttivo.

## Gate, capitale e geometria

La [configurazione](SCREENING_CONFIG.md) applica mercato spot USDT attivo/API/LIMIT_MAKER, volume ≥100.000 USDT, top strettamente positivo e non locked/crossed, spread inclusivo [3,100] bps, verifica minimo venue con budget esplicito 300 e shortlist fino a 20. Nessuna blacklist, neppure delle stablecoin. I conteggi sono cumulativi e ogni mercato ha i motivi di tutti i gate valutabili; dati mancanti danno UNAVAILABLE.

Il budget 300 è soltanto un importo di controllo dei minimi, scelto esplicitamente in questa configurazione. Non è saldo, riserva, capitale per ciascun ordine o garanzia di funding. La strategia reference ha target 300 **per lato**, decay 1 e tre livelli: 100 teorici per livello prima di merge, inventory e floor. La sua geometria usa k/step=2, skew strength=0, nessun VolatilityConfig/SizingConfig. Non si inventa un account con base per mostrare ASK: la valutazione è una reference teorica a due lati, **non finanziata**, usando Quote Engine senza un InventoryState fittizio. Con sola USDT il programma reale può non produrre ASK; il guard/OMS/Risk restano autorità operative non chiamate qui.

Per ogni mercato che supera i gate snapshot si conservano sei livelli teorici, prezzi quantizzati, distanza dal mid in bps e distanza dal rispettivo touch in quote/tick; merge con source_levels, livelli/ordini scartati, target dopo merge, raw quantity, quantità alla griglia e actual notional. Prima di quantizzazione, con la configurazione reference le distanze dal mid sono 1×, 2×, 3× lo spread in bps. Il codice ricava quei valori dalle funzioni del Quote Engine, non da formule copiate.

Il modo precision è esplicito: TICK_SIZE è un incremento; DECIMAL_PLACES è convertito da numero di decimali dichiarato; SIGNIFICANT_DIGITS o modo assente non vengono indovinati. Un tick/minimum amount/cost mancante impedisce la qualificazione tecnica. PASS indica sei termini compatibili con i minimi/griglia; PARTIAL indica meno termini dopo merge/filtri e resta visibile con counts; FAIL/UNAVAILABLE non entrano nella shortlist tecnica. Per entrare devono rimanere termini conosciuti su **entrambi** i lati. Non viene garantito che siano sei né che siano finanziabili insieme.

Esempio sintetico verificato: minimum cost 101 passa il controllo budget 300 ma esclude tutti i target da 100 se non vengono accorpati. Minimum cost 100 può eliminare un ordine dopo il floor, anche se il target era 100. Tick 1 con top 99.95/100.05 accorpa tre livelli per lato in uno da target 300; la coppia è PARTIAL con 1/1, non spacciata per una ladder 3/3. Un tick che porta un BID a zero produce il NO_QUOTE originale e viene escluso.

## Confronto dell'ordinamento

Non cambiano l'ordine relativo spread/volume/simbolo né le cinque categorie/pesi del Selector v1. Si conservano tre confronti sullo stesso snapshot:

- Parametri dello script storico (budget 10, volume 20.000, spread 3–100), applicati ai dati osservati validi disponibili; nessun volume derivato viene inventato per la comparazione.
- `baseline_order`/`baseline_shortlist`: helper precedente con i nuovi parametri espliciti ER05-E1 e il suo gate float originario.
- `screen_order`/`snapshot_shortlist`: stessi criteri con threshold spread Decimal inclusivo; `strategy_compatible_order` e shortlist finale aggiungono il gate tecnico di geometria.

Le differenze non sono una graduatoria economica nuova. Due cause tecniche sono dimostrate: esclusione di geometrie/griglie non qualificabili e precisione al confine. A mid 1000, bid 999.85/ask 1000.15 sono esattamente 3 bps; il helper float può leggere circa 2.9999999999995 e scartare. ER05-E1 include l'osservazione usando i decimali originari e conserva l'esito float per confronto, senza cambiare il helper o la policy.

L'esempio pubblicato è **SYNTHETIC_FIXTURE**, 25 simboli inventati: 24 active, 23 dopo volume, 21 tecnicamente qualificabili e 20 in shortlist. Due membri presenti nel pre-screen puro sono esclusi per minimum notional incompatibile e amount step mancante; un membro accorpato è PARTIAL. Non è una raccomandazione di coppie reali.

## Ranking storico e verifiche

[STRATEGY_AWARE_RANKING_PLAN.md](STRATEGY_AWARE_RANKING_PLAN.md) specifica dati, definizioni, censura, test, split e calibrazione futura. Lo snapshot lascia depth, replenishment, volatility, post-fill move, fill frequency, economic score e P&L UNAVAILABLE. Non viene costruito un PairProfile con valori fittizi o una classifica economica tramite il solo spread.

ER05-D3 ha dimostrato che gli arrivi maker-only cambiano fill, Risk e inventario; LIMIT_MAKER nei metadata non certifica arrivo passivo. Restano coda FIFO/hidden, trade-through, fee reali, completezza/freshness e persistenza temporale. PASS dello screener copre soltanto l'incremento/minimi osservati, non massimi, price bands o tutte le regole venue; metadata support non è prova privata di un ordine accettato. Non si deduce liquidità per un ordine da 100 dal volume aggregato 24h.

Un accorpamento con target 300 può anche superare il max_order_notional 200 della configurazione Risk del replay, pur rispettando minimi/griglia. PARTIAL non certifica quel gate operativo: Risk, capitali e inventario della sessione reale non vengono valutati o inventati qui.

Risultati/comandi: [TEST_RESULTS.md](TEST_RESULTS.md), [REPRODUCE.md](REPRODUCE.md). La riproducibilità è verificata su interi JSON/CSV/testo in due processi/hash seed, oltre a input invertiti e ties. Nessun test frozen è cambiato. Tutti i file preesistenti dei quattro repository controllati rimangono identici; le modifiche locali utente a selector, run_tests e patch Claude sono preservate ed escluse dalla pubblicazione.

## File e decisione finale

Nuovi file funzionali: `screen.py` (calcolo/diagnostica), `run_screen.py` (entry point e adapter pubblico limitato), `screening_config.json`, `test_screen.py`, fixture sintetica, documentazione e risultati. Nessuna nuova architettura portfolio/inventory, nessuna modifica ai contratti esistenti.

**Il passo pronto è una lettura manuale preliminare**, con istruzioni esatte in REPRODUCE. Nessuna lettura live è stata avviata dall'assistente. Una fase separata potrà qualificare dati temporali indipendenti e calibrare il ranking; questa preparazione non dimostra edge né autorizza trading.
