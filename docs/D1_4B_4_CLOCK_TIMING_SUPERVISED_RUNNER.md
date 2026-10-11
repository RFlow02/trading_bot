# STARK — D1.4B-4 / Clock Qualification, Timing Envelope & Supervised Runner

Baseline: `8668052bab7f0a02cdb3b13e7b4a362ea7f7445d`, `master`, repository `RFlow02/trading_bot`. Evidenze: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/d1_4b4/`. Il software verificato viene pubblicato anche con gate sperimentali non superati, come richiesto. SHA e diff completo sono consegnati in `delivery.json` e `increment.diff` nella directory delle evidenze, dopo il commit.

**Experimental Paper Readiness: EXPERIMENT_UNQUALIFIED.**

**Operational Qualification: OPERATIONALLY_UNQUALIFIED.**

Il consumer Shadow finale è bounded, pubblico ed execution-disabled; acquisizione Clock, falsificazione, ricampionamento candidato, closure, conversione e conservazione allo shutdown sono verificati. Restano tre blocker concreti: il percorso ordinario riapre ordini che non completano entro 24 cicli; il budget completion di 100 ms ha un superamento misurato; manca nel MarketState il riferimento lastPrice necessario al filtro percentuale. P e completezza dei trade restano ipotesi pubbliche best-effort, con copertura esplicitamente limitata.

## Composizione e contratti

HEAD, `master`, `origin/master` e SHA remoto sono stati confrontati con la baseline prima delle modifiche. Sono stati letti i report D1.4A, D1.4B-0, D1.4B-1/2 e D1.4B-3; hash di tutti i file tracked, report, benchmark, test, file utente e Git hooks sono congelati in `repository_before.json`.

L'architettura A continua a usare un solo event loop e il book autorevole del driver CCXT pinned. La copia MarketState e Recovery restano sincroni, senza yield tra snapshot e preflight. La riconciliazione precede D; Health legge l'evidenza corrente del medesimo driver. I test della race, dei cutoff e del binding restano intatti.

```mermaid
flowchart LR
    M[MEXC pubblico ETH/USDT] --> D[MexcCausalDriver e book nativo]
    D --> A[MarketEventAdapter bounded]
    D --> S[Copia MarketState]
    S --> R[RecoveryCoordinator: observe_timed_shadow]
    C[ClockQualification originale] --> R
    D --> H[Health corrente]
    H --> R
    R --> J[GENESIS e SessionLease nativi]
    A --> E[Eventi conservati e non ammessi]
```

Il runner estende D1.4A tramite un osservatore diagnostico opzionale. Non duplica Risk, OMS, Accounting, Paper, Recovery, Journal o Supervisor. Il nuovo ingresso CLI non espone modalità execution, credenziali o endpoint privati. Il normale Shadow non chiama QuoteEngine, routing, `run_timed_cycle`, Paper.advance, START, PREPARED o CHECKPOINT. La riconciliazione osservata è della sessione piatta al GENESIS.

L'adapter viene legato al **frontier iniziale realmente creato dall'owner**, con un'osservazione originale precedente all'inizializzazione. Conserva il prefix ricevuto durante il warm-up delle feature e lo converte, in ordine, a lotti massimi di 64 frame prima della successiva copia MarketState. Capacità complessive restano esplicite. Nessun `offer/settle` viene simulato: tutti gli eventi successivi al frontier iniziale restano non ammessi fino allo stop. Non sono chiamati DEFER Paper né contati come admission.

La prima conversione monolitica di 1.265 frame ha richiesto 88,9713 ms e contribuito a un blocco totale di 110,731 ms, oltre il guard 100 ms. La divisione in lotti ha conservato gli stessi controlli, ordine e identità senza aumentare il guard. Il backlog iniziale massimo della prova finale è 1.246 frame; a fine conversione è zero.

Lo shutdown mantiene l'ordine degli owner esistenti. Il supervisor può yieldare mentre termina le task prima di chiamare driver.close. Un hook diagnostico bounded archivia nuovamente solo i receipt non già salvati al punto di close del driver; la chiusura nativa termina la finestra di ricezione prima del suo primo yield. Non si anticipa il driver e non si modifica il Supervisor. Il test inietta un receipt durante il teardown e ne verifica la conservazione. Il suffisso raw non viene promosso a disponibilità, prefix autorizzato o fill.

Risk, OMS, Accounting, QuoteEngine, Paper fill model, Clock/CycleClock matematico, Recovery, Journal/durabilità, SessionLease e source pin CCXT non sono modificati. Non è introdotto alcun rinnovo in-place dell'owner o nuovo protocollo di execution.

## Clock: originali, selezione e assunzioni

`acquire_clock` esegue un warm-up e 20–50 tentativi fissi, senza sostituire i tentativi respinti. Registra osservazioni wall/monotonic originali, serverTime, RTT completo, ragioni di rifiuto, anchor e campione scelto. Il recorder preserva anche request/response pubblici e riuso della connessione nativa. Un errore di continuità arresta la campagna. Le incertezze native dei campioni validi vengono confrontate a un **anchor comune originale**, senza medie; intervalli disgiunti arrestano la selezione. Il campione scelto conserva request/response e provenienza originali.

L'endpoint pubblico `/api/v3/time` restituisce serverTime; il formato non certifica da solo accuratezza o latenza monodirezionale. RTT include anche lavoro/attesa del client nativo. Nessun RTT/2 viene utilizzato come certezza. [MEXC Check Server Time](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/check-server-time).

| Campagna | Tentativi validi/respinti | Indice scelto (0-based) | RTT scelto ms | Intervallo al proprio anchor, ms exchange | Larghezza ms |
|---|---:|---:|---:|---|---:|
| Preliminare | 20/0 | 9 | 305,7140 | [1791721710462, 1791721710871] | 409 |
| Shadow finale, startup | 20/0 | 2 | 284,8080 | [1791723556743, 1791723557132] | 389 |
| Shadow finale, ricampionamento | 20/0 | 18 | 301,44575 | [1791723647183, 1791723647587] | 404 |

I confronti di selezione avvengono all'interno della singola campagna, allo stesso anchor. Le larghezze della tabella sono osservazioni ad anchor e tempi diversi, non una media o un bound unico per sessioni future. Le due campagne Shadow hanno warm-up indipendente e riuso HTTP osservato prima dell'avvio del feed. Il trace conta le connessioni della sessione HTTP nativa, incluso il WebSocket, quindi i totali finali non descrivono esclusivamente le richieste REST.

Assunzioni candidate: quantizzazione 1 ms, server/event skew 50 ms, drift 100 ppm, wall/monotonic tolerance 5 ms. Sono input espliciti della qualification, non valori dimostrati dalla campagna. La prova finale esegue 2.678 controlli runtime di continuità/freshness Clock anche prima della disponibilità delle feature. Il massimo disaccordo wall rispetto alla proiezione monotonic osservato nei row salvati è 1,9226 ms. Il controllo successivo dei row è una falsificazione diagnostica, non un'autorizzazione retroattiva.

Falsificazione runtime: `event_timestamp <= qualification.exchange_interval(receipt.monotonic_after_ns).upper`. Si applica a sendTime e ai timestamp individuali dei trade originali trasferiti: 1.683 publication check e 157 trade check, zero violazioni nella prova finale. Un superamento, regressione, Clock scaduto o disaccordo arresta il runner; non si correggono timestamp. Il suffisso ricevuto durante closure/teardown è preservato raw ed escluso da questo conteggio di controlli consumer.

Expiry fissata prima della campagna: deadline consumer +30 s per closure. La prova è 90 s consumer complessivi, inclusi acquisizione Clock e startup, più una closure bounded. Il feed termina dopo 97,8977 s; il teardown dura circa 495,6113 ms. La qualification precedente copre la closure. Non esiste fallback a Clock scaduto.

### Ricampionamento e closure

Una seconda campagna bounded da 20 campioni produce un candidato prima della scadenza. Si verificano monotonicità, sovrapposizione degli intervalli e accordo della proiezione locale entro la tolerance. Nella prova finale, al controllo:

- Intervallo precedente [1791723647174, 1791723647581].
- Intervallo candidato [1791723647183, 1791723647587].
- Tempo locale precedente 1791723647496, candidato 1791723647494: differenza 2 ms.
- Candidato non installato, frontier non cambiato, evidenze storiche non sostituite.

Una successiva richiesta `/time`, indipendente dalla selezione, restituisce 1791723647546 nell'intervallo precedente del bracket richiesta/risposta [1791723647174, 1791723647901]. Closure consistente, senza riparare cicli precedenti.

Il contratto frozen impone un anchor successivo alla risposta del proprio campione e rifiuta ricevute precedenti al campione/anchor. Un nuovo campione con anchor storico è quindi invalido; un nuovo anchor non può valutare tutti gli eventi deferred e le prove Health precedenti. Il codice valuta un candidato per una sessione futura, non rinnova una sessione attiva. Un rinnovo generale in-place richiederebbe una decisione di contratto prima dell'implementazione. Il breve orizzonte proposto deve stare nella qualification iniziale oppure arrestarsi.

## Publication delay e copertura trade

P resta **1000 ms candidato**. Sono separati bootstrap REST, receipt, decoding, disponibilità, exchange publication time, trade execution time e D. La fase ACTIVE delle statistiche è determinata da receipt successivi alla prima osservazione consumer ACTIVE; non si riclassificano i frame buffered del bootstrap.

| Prova finale, ms | n | p50 | p95 | p99 | max |
|---|---:|---:|---:|---:|---:|
| Bootstrap receipt→availability | 87 | 2046,8353 | 3846,6125 | 4048,0390 | 4048,0390 |
| ACTIVE receipt→availability | 1596 | 0,2029 | 2,9139 | 3,1484 | 4,5919 |
| ACTIVE U(availability)−publication | 1596 | 356 | 361 | 365 | 468 |
| ACTIVE U(availability)−trade time | 155 | 434 | 441 | 454 | 456 |

Gli ultimi due valori dipendono dalle assunzioni Clock: sono upper condizionali calcolati, non misure certe di latenza di rete. Nel bootstrap il corrispondente massimo publication arriva a 4395 ms e il massimo trade a 3530 ms: P1000 non qualifica la completezza del bootstrap. Nel perimetro ACTIVE osservato non c'è un superamento candidato; ciò non prova che nessun evento non ricevuto sia stato omesso. Conservazione del prefix **ricevuto** e completezza del mercato sono affermazioni diverse.

Metriche per canale, comprendenti bootstrap: depth receipt→availability p50 2,6403/max4048,0390 ms; book ticker p50 0,1305/max4047,6122 ms; trade frame p50 0,1931/max3146,9741 ms. Le code di disponibilità al bootstrap non vanno trasformate in latenze ACTIVE.

REST recent trades e REST aggregate trades sono stati acquisiti nella campagna preliminare, entrambi pubblici e bounded. La lista recente mantiene dati di trade individuali ma gli ID restituiti sono nulli; gli aggregati hanno semantica distinta e non identificano necessariamente un singolo fill streaming. Finestre/limiti di risposta non certificano retention o assenza di omissioni. [MEXC Recent Trades](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/recent-trades-list), [MEXC Aggregate Trades](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/compressedaggregate-trades-list).

La prova finale confronta 157 trade streaming con 201 righe REST: **0 verificati, 157 non confrontabili, 0 potenzialmente mancanti classificabili**, zero conflitti classificabili. Lo zero potenzialmente mancanti non prova completezza: nessun ID REST è confrontabile. Il comparatore richiede identità raw e uguali timestamp, prezzo, quantità e lato; una mera assenza con ID confrontabili sarebbe solo potenzialmente mancante. Nessun inserimento retroattivo o fill REST.

La documentazione streaming corrente mostra tradeId compositi e un campo version nel messaggio aggregate-deals. Il decoder pinned non espone tale campo come watermark di completezza verificabile; eventuale wire opaco resta evidenza. Non si modifica il pin e non si assume contiguità o perdita da gap Snowflake. Nessun feed A/B aggiunto. [MEXC Trade Streams](https://www.mexc.com/api-docs/spot-v3/websocket-market-streams/trade-streams).

Classificazione: **Clock CONDITIONAL**, **P ACTIVE_CANDIDATE_UNPROVEN**, **trade completeness PUBLIC_BEST_EFFORT_UNCERTIFIED**. Nessuna garanzia temporale dedotta da percentuali.

## Timing envelope e Risk candidato

Il forecast usa `CycleClock` originale per ogni decisione virtuale, non una nuova formula implementata separatamente. Osservazioni forecast sono esplicitamente sintetiche e non entrano in sensori live o journal come osservazioni reali.

Con L/U intervallo exchange nativo:

```
F_target = min(L(D.before) - P, F_previous + max_step)
C = max(0, U(D.before + B) - F_previous)
latenza Paper effettiva = base + C, una sola volta
effetto ACK/CANCEL = F_previous + rispettiva latenza effettiva
visibilità = primo feedback con F_target >= effetto
```

Un ACK diventa visibile nel feedback, dopo la decisione: un CANCEL basato su quell'ACK può essere deciso solo dal ciclo successivo. Questa distinzione è inclusa nell'envelope e impedisce un ciclo di ottimismo artificiale.

Parametri: P1000, routing B20, feedback100, max step200, base Paper arrival/ACK/cancel arrival/effective **40/70/30/60 ms**, 24 cicli. Si valutano cadence200 e cadence225; i 25 ms aggiuntivi sono un allowance sperimentale motivato dal lag D1.4A osservato, non un bound dello scheduler. Qualification preliminare originale con RTT305,7140 ms; valutazioni ad età0 e60 s. Margine deadline325 ms = cadence candidata225 + feedback100. Non si deduce garanzia da questo margine.

| Forecast a età60 s | Cadence200 | Cadence225 |
|---|---:|---:|
| Durata24 decisioni, ms | 4800 | 5400 |
| C iniziale/finale, ms | 1641/1642 | 1666/2242 |
| Min cicli primo PLACE→ACK→CANCEL→conferma | 18 | 19 |
| Ultimo ciclo PLACE con round trip visibile (0-based, CANCEL alla prima decisione utile) | 6 | 3 |
| Ultimo route ACK/CANCEL individualmente visibile | 15 | 13 |
| Deadline pending-new candidata, ms | 1925 | 2575 |
| Deadline cancel-pending candidata, ms | 1925 | 2575 |

I timeout100 ms sono incompatibili. **2000 ms non copre il forecast cadence225**. C cresce quando il frontier avanza di200 ms mentre le decisioni distano225 ms. I route finali non osservabili non sono usati per inventare un orizzonte: vengono dichiarati fuori forecast.

Configurazione Paper candidata: pending_new_timeout2575 ms, cancel_pending_timeout2575 ms; stessi enabled/action/unavailable policies originali. `trial_risk_config` restituisce un nuovo config esplicito e non modifica il config globale. `hard_stop_unresolved_after_ms` rimane separato e conserva100 ms: è una diagnostica di pending-new nel latch HARD_STOP_CANCELLING, non il timeout ordinary CANCEL. Recovery timed arresta/quarantena HARD_STOP; non viene aggiunto un percorso per drenarne effetti né dichiarare clean un halt irrisolto.

I test valutano le soglie candidate a2575 e2576 ms: scadenza autentica a2576, VETO nuove aperture e manual kill/HARD_STOP preservati. La configurazione completa è in `timing_envelope.json`. È un **candidato**, non un profilo live abilitato.

Sei traiettorie native, due cadence ×tre repliche,24 cicli ciascuna, utilizzano P1000, RTT sintetico300 ms, deadline2575 e Owner/Risk/OMS/Paper/Accounting/SQLite originali. Lo skew Health fixture è1.000.000 ms per domini temporali artificiali: non rappresenta la policy live1000 ms. In ciascuna: PLACE4, ORDER_ACCEPTED2, CANCEL2, CANCEL_CONFIRMED2; accounting base4 preservato. A fine trial restano2 ordini e4 eventi Paper pending perché la strategia riapre dopo le conferme. `halt()` rifiuta l'esposizione irrisolta. Non è prodotto un falso CANCEL_CONFIRMED.

**24 cicli bastano per il primo round trip, ma non per la chiusura dell'intero comportamento ordinario.** Non è introdotto un fence delle aperture, una modifica strategica o una nuova state machine. Un eventuale prossimo incremento deve decidere come terminare il trial tramite i contratti esistenti, verificare effetti/inventario e dimostrare nuovamente i budget. Estendere soltanto la durata non risolve il problema delle aperture nella nuova coda.

Perimetro proposto da riesaminare: ETH/USDT pubblico,24 cicli/5,4 s ACTIVE dopo disponibilità di tutte le feature, qualification iniziale con cap sufficiente per warm-up + ciclo + closure. In un esempio TTL120 s comprendente startup, i circa60 s di warm-up e il trial breve stanno nell'expiry; **non è approvato alcun esperimento economico** finché chiusura, lastPrice e budget non sono risolti.

## Runner Shadow finale e budget

Piano fissato prima delle prove:90 s consumer complessivi, poll25 ms, startup15 s, HTTPtimeout5 s; closure30 s; due campagne20 campioni, max50 GET, max8MiB evidenza REST; max10.000 frame/32MiB evidenza feed; driver512 frame/8MiB;10.000 trade ID/eventi normalizzati;100.000 eventi pending adapter; loop guard100 ms. REST allowlist: solo spot pubblico GET time/exchangeInfo/depth/trades/aggTrades, ETHUSDT dove applicabile, retries disabilitati. Nessuna richiesta privata/credenziale, zero PLACE/CANCEL live.

Sono preservati quattro tentativi separati, senza selezionare solo i risultati favorevoli:

1. `public_shadow`: stop loop guard110,731 ms durante conversione monolitica;4 receipt giunti durante il vecchio teardown non archiviati. Prova non valida per conservazione completa.
2. `public_shadow_bounded`: durata completata, conversione bounded;1 receipt non archiviato al teardown. Prova non valida per conservazione completa.
3. `public_shadow_final`: chiusura anticipata del driver, conservazione completa ma supervisor segnala `ticker cancelled unexpectedly` e FAIL_STOP durante teardown. Ordine owner ripristinato dopo questa prova.
4. `public_shadow_owner_close`: versione consegnata, durata completata e tutti i receipt conservati, senza driver failure o supervisor error.

L'ultima prova:1.847 frame ricevuti/decodificati/finalizzati;1.683 trasferiti e164 raw conservati allo stop, sequenze contigue uniche e nessun receipt mancante. Driver peak backlog164/512 durante closure; peak held bytes51.708/8MiB; zero unfinalized-on-close/overflow/duplicate trade. Conversione:157 trade,14.062 livelli,752 top;10.243 eventi pre-session e4.728 non ammessi allo stop, somma14.971; nessuna omissione o ammissione simulata. Buffer frame conversione finale vuoto.

46/50 REST GET;2.678 osservazioni consumer,168 bootstrap,1815 feature incomplete,695 preflight Shadow riusciti. Volatility e volatility_updated_ms diventano disponibili dopo il warm-up nativo; la loro assenza causa skip, senza sostituzione con valori fittizi.695 segnali ciascuno CURRENT_SHARED_FEED_BOOK_VERIFIED, FRESH_OWNERS_VERIFIED, QUALIFIED_CLOCK_INTERVAL_WITHIN_LIMIT. HEALTH_VETO, MARKET_BOOK_OBSERVATION_DIFFERS e FEED_NOT_AVAILABLE_AT_CUTOFF osservati:0 nel perimetro dei695 preflight; non sono garanzie future. Differenze top ticker/depth raw4/2510 confronti, solo diagnostiche: MarketState usa il book autorevole corrente.

Frequenze osservate (denominatore dalla selezione Clock alla ultima osservazione consumer):20,2202 frame/s,9,9840 pubblicazioni book/s,0,7809 cambiamenti effettivi top/s. Lateness dello scheduler misurata dal poll target; LATE e DEFER Paper in Shadow sono **N/A** perché Paper non avanza. I4.728 pending sono eventi non ammessi, non un conteggio di defer restituiti da Paper.

| Ultima Shadow, ms | n | p50 | p95 | p99 | max |
|---|---:|---:|---:|---:|---:|
| Ingestion→decoding | 1683 | 0,1096 | 0,3990 | 0,5385 | 14,6670 |
| Snapshot copy | 2510 | 0,1550 | 0,1809 | 0,2065 | 0,2668 |
| Adapter batch | 694 | 0,0033 | 0,4538 | 4,9750 | 6,2852 |
| Recovery Shadow | 695 | 0,5573 | 0,7005 | 0,7548 | 0,8352 |
| Reconciliation al GENESIS | 695 | 0,3409 | 0,4483 | 0,5166 | 0,5429 |
| Health | 695 | 0,0275 | 0,0337 | 0,0409 | 0,0474 |
| D→Shadow preflight | 695 | 0,1241 | 0,1505 | 0,1697 | 0,1971 |
| Receipt book→Shadow e2e | 695 | 56,6122 | 101,5244 | 192,9105 | 286,0662 |
| Snapshot→Shadow | 695 | 0,5935 | 0,7422 | 0,7987 | 37,3820 |
| Event-loop lag | 2678 | 5,8728 | 9,5390 | 11,9711 | 14,8810 |

Init owner/GENESIS35,6822 ms (n1), max loop blocking37,876 ms; owner shutdown4,8332 ms, totale495,6113 ms. Questi numeri non esercitano START/PREPARED/routing/feedback/checkpoint e non verificano B execution. Nessun percorso read-only QuoteEngine/Risk aggiunto o spacciato per il normale Shadow.

### Budget del percorso completo sintetico

144 cicli, tre repliche per cadence, medesimi owner e durabilità nativi; Clock/feed sintetici e CPU reale misurata separatamente. Nessuna acquisizione pubblica contemporanea ai benchmark.

| CPU misurata, ms | p50 | p95 | p99 | max | Superamenti |
|---|---:|---:|---:|---:|---|
| D→route | 9,2647 | 10,3675 | 10,9809 | 11,0395 | 0/144 rispetto20 |
| D→completion | 20,2156 | 23,2721 | 45,8814 | 142,7276 | 1/144 rispetto100 |
| Intera chiamata owner | 27,2982 | 33,9389 | 54,4040 | 153,6097 | non confrontabile solo con B route |

Il superamento completion include append CHECKPOINT123,0227 ms e checkpoint total128,6449 ms. Le letture e il journal originale restano invariati. La simulazione con Clock fixture registra completion a tempi sintetici predefiniti: il passaggio del suo guard temporale **non** annulla lo sforamento CPU misurato. Con Clock reale quel ritardo dovrebbe attivare il fail-closed testato. Non è eliminato l'outlier né ampliato feedback100 per farlo passare.

Riconciliazione al crescere dei checkpoint: mediana0,2881 ms al checkpoint0,5,8986 al10,10,7671 al23; ciascun punto n6. Questi numeri mostrano crescita anche con memo B3 e durabilità frozen. START mediana4,9268/max6,4285; PREPARED append mediana3,4431/max4,9740; checkpoint total mediana7,3914/max128,6449. Le fasi si sovrappongono: non sommare mediana inclusiva e sottofasi. I dati B3 dei primi10 cicli (0/231 sforamenti route) rimangono una baseline sintetica, non una garanzia operativa.

**Gate budget execution non superato:** Shadow manca del carico completo e una traiettoria completa supera feedback100. Nessuna campagna di ottimizzazione generale o alterazione della durabilità intrapresa.

## Replay D1.4A

I1.818 CausalFrame originali sono riletti e decodificati col pin corrente; raw hash, ordine, prefix digest e dati originali sono controllati. SHA256 originale frames: `a609b66fdf8a3538ee25fd80653caca1b787d6c10aea8900caf2152b0c817a76`.

Clock virtuale: ClockSample storico originale, una **ricevuta originale** come anchor del nuovo modello virtuale, D dalle availability originali; nessuna riscrittura o rescaling. Non è il mancante anchor della sessione storica. L'analisi iniziale che avanzava nel bootstrap incontrava correttamente LATE per receipt indisponibili oltre P1000. Il perimetro finale dichiarato parte dalla prima availability ACTIVE, preservando25 eventi pre-sessione; non inventa un seed REST storico.

20.621 eventi convertiti successivi al frontier iniziale:20.342 ammessi/processati una sola volta nel Paper nativo senza ordini,279 conservati pending;317.131 osservazioni DEFER ripetute, non317.131 eventi distinti.20.621=20.342+279. Zero Paper ordini o risposte. Frontier finale1791708246257. Il replay usa l'aritmetica di admission nativa e un solo frontier Paper; non fabbrica risultati Recovery/adapter settle.

Il dataset D1.4A non salva il seed REST e tutti i bracket di produzione delle feature, né l'anchor storico completo. Health/Recovery storico e le deadline reali della vecchia sessione restano **UNQUALIFIED**. Native Recovery, Health, deferred ownership, cancellazioni e quarantena sono verificati coi fixture deterministici, separatamente dal dataset. Il replay e la sua CPU per frame (p50 1,3349/p95 3,1614/p99 5,4025/max37,3383 ms) non qualificano retroattivamente la sessione. Nessuna prova a ritmo reale usata come autorizzazione storica.

Le nuove evidenze Shadow conservano ora anche request/response REST originali del seed e metadata: asset riutilizzabile per un replay successivo più completo, senza un secondo book.

## Filtri venue

Metadata ETHUSDT aggiornati prima delle campagne e durante l'ultimo startup: attivo spot, tick0,01 USDT, quantity step0,00001 ETH, minimum quantity0,0001 ETH, minimum notional1 USDT, maximum notional4.000.000 USDT, tradeSideType1, LIMIT consentito, maker0/taker0,0005. Il config Shadow esplicito è coerente con grid/minimi/commissioni osservati; nessun config globale viene cambiato.

Il preflight puro verifica grid con Decimal, quantità e notional, active/spot, lato/permessi e filtri conosciuti. La formula pubblicata per buy è prezzo≤lastPrice×(1+bidMultiplierUp); sell prezzo≥lastPrice×(1−askMultiplierDown). I valori osservati sono0,005 per entrambe le direzioni. Unknown filter o input mancante bloccano il candidato; nessuna correzione di prezzo/quantità. [MEXC Exchange Information](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/exchange-information).

Il candidato diagnostico read-only al minimo amount viene bloccato per minimum notional e **VENUE_LAST_PRICE_UNAVAILABLE**. Il book mid/top non è il latest trade price. MarketState non espone quel riferimento; non si usa un valore inventato o il REST acquisito successivamente a D. Questo preflight non genera comandi; per l'esperimento futuro occorrono un riferimento temporale coerente e la verifica del candidato effettivo. I filtri attuali sono osservazioni su metadata freschi, non garantiscono invariabilità futura o completezza dei filtri non pubblicati.

## Test, acceptance e limiti

21 nuovi test deterministici: selezione originale/nativa, window fixed/rejection/warmup, disaccordo, regressione, future-event, expiry anche senza feature, closure, candidato renewal e rifiuto della storia precedente,24vs10 cicli, compensazione una volta, scope Risk e soglie autentiche, filtri e fail-closed, comparatore trade, REST allowlist/capacity, callback lifecycle, ricezione durante teardown/conservazione, backlog bounded e CLI plan senza escape execution.

Regressione mirata finale: **332 test, PASS**,60,022 s. Rimangono intatti i test nativi richiesti:

| Caso richiesto | Verifica nativa |
|---|---|
| PLACE/ACK, CANCEL/conferma | timed_session, pending_cancel_continuity,6 traiettorie P1000 |
| Fill prima/durante cancel, partial, CANCEL_REJECTED | pending_cancel_continuity, supervised_session |
| Timeout autentico, manual kill, HARD_STOP/latch | nuovi test Risk2575/2576, risk_engine/rules, pending_cancel_continuity |
| Persistenza/commit ambiguo, quarantena | supervised_session, timed_session, pending_cancel_continuity |
| Clock expiry e nuovo candidato qualification | causal_clock, trial_qualification; nessun rinnovo storico simulato |
| LATE/admission/identità deferred/dedup | timed_session, market_event_adapter, replay parziale |
| Inventario residuo, halt irrisolto, restart negato | pending_cancel_continuity, supervised_session, traiettorie24 |
| Race worker/cutoff/binding e composizione A | shadow_consumer |

Suite completa: **3.301 test, 3.293 PASS, 2 FAIL e 6 ERROR**,277,472 s. Exit1 atteso per gli otto problemi Research preesistenti. Audit contro D1.4B-3: **identità, classificazione, cause e traceback degli otto esiti sono esattamente uguali**. Nessuna nuova regressione;21 nuovi test rispetto ai3280 della baseline. Risultati e comparazione completa in `full_suite.log`, `focused_suite.log` e `acceptance.json`. Acceptance software: **ACCEPTED**, distinta da readiness dell'esperimento.

L'audit verifica hash dei moduli frozen e tutti i test preesistenti, file utente e Git hooks. I file locali esclusi dal commit sono `pair_selection/selector_files/market_universe_updated.py`, `run_tests.py` e `Claude outputs/D1_3_3C_RECOVERY_CLOCK_UNAPPLIED.patch`; nessun file Project sincronizzato modificato. Baseline benchmark e gli otto problemi Research restano preservati. Raw feed, journal, evidenze originali e log sono fuori da Git.

### Readiness checklist

| Requisito | Stato e limite |
|---|---|
| Controlli runtime Clock/future event/expiry | Implementati e verificati |
| Clock fresco, assumption declaration | Sì nel perimetro della prova; garanzia operativa assente |
| P e completezza classificati | P1000 ACTIVE candidato; trade coverage non certificata |
| Deadline Risk candidato coerente |2575 ms condizionali al forecast225; globale intatto |
| Percorso completo Paper | Functional deterministico; shutdown24 con riaperture resta irrisolto |
| Budget sperimentale completo | Non superato: completion142,7276>100 ms; Shadow senza execution |
| Runner protetto/bounded/conservazione | Ultima prova completa1.847=1.683+164; nessun effetto live |
| Venue pretrade | Blocco corretto se lastPrice indisponibile; candidato effettivo non pronto |
| Rinnovo generale sessione attiva | Non implementabile come sostituzione semplice con contratto frozen |
| Economic trial | Non avviato e non autorizzato da questo report |

Il prossimo passo concreto è decidere e verificare la chiusura di un trial finito tramite gli owner esistenti, qualificare il riferimento lastPrice e risolvere il budget completion nel perimetro completo. Non basta aumentare i timeout o il numero dei cicli. Nessuna nuova state machine, ordine reale, sessione Paper live o campagna di ottimizzazione generalizzata è avviata qui.
