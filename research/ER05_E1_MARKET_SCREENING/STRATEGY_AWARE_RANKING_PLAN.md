# Ranking storico strategy-aware — protocollo da qualificare separatamente

**Progetto di protocollo, non un ranking implementato o calibrato.** Conservare strategia 3 livelli/k=step2/target300/decay1/skew0 e quote/Risk/OMS/Accounting invariati. Non scegliere bandwidth, frequenza di repricing, mercati o pesi sulla base del P&L della sessione ETH D1.4B-6. Non iniziare acquisizioni da questo documento.

## 1. Dati e unità di osservazione

Prima della raccolta/studio successivi fissare universo tecnico, orizzonti, durata/sessioni, quote observation cadence, latenze e regole di gap/coverage. Servono metadata storicizzati, tick/amount/minimi, fee dichiarate, top e depth con versioni/continuità, trade aggressor price/quantity/identity e clock exchange/receipt/availability distinti. Volume 24h è un filtro di attività, non profondità al livello.

Unità primaria: simbolo × finestra temporale qualificata, con observation cutoff D e ladder effettiva quantizzata usando gli owner esistenti. Conservare livelli teorici e i gruppi accorpati; i livelli rinumerati non sono lotti BUY/SELL. Per le proiezioni geometriche non occorre un ledger per banda; il programma economico mantiene Accounting pooled e un unico PaperExchange per la ladder.

Registrare durate valide, coverage simultanea di spread/depth/trades e frontiere causali. Il coverage_ratio storico di build_pair_profile usa il minimo dei tre tempi validi, **non la loro intersezione temporale esatta**: conservarlo per compatibilità e misurare separatamente la copertura congiunta. Nessun valore osservato dopo D entra nella sua decisione; indicatori futuri sono solo label di valutazione. Buchi/stale/UNKNOWN non diventano assenza di movimento o zero fill.

## 2. Quattro eventi distinti

| Evento | Definizione e dati necessari | Cosa non dimostra |
|---|---|---|
| Attraversamento teorico | Un trade/mid qualificato raggiunge un prezzo di una ladder specificata a D; distinguere segnale mid da print/aggressor reale | Non prova che esistesse un ordine resting, volume disponibile o priorità |
| Possibile fill resting | Termini ammessi, arrivo, lato aggressivo, coverage del livello, volume condiviso, cancels e passività qualificabili | Non certifica la FIFO venue o il matching Paper |
| Fill simulato | Evento prodotto dal PaperExchange del programma carried, con partial/residui/queue/latency/cancel e maker arrival classificati | Non è private execution evidence della venue |
| P&L netto a mark | Accounting realmente aggiornato da fill unici, fee già applicate, inventario residuo e mark dichiarato | Non equivale a crossing, markout, profitto liquidato o edge futuro |

Per crossing BID→ASK e ASK→BID fissare prima se la ladder resta congelata all'entry o segue le decisioni reali, e riportare entrambi come definizioni diverse se confrontati. detect_cycles_dynamic del Selector congela probe simmetriche all'entry: può servire da benchmark teorico, non rappresenta la ladder mid/spread continuamente riconciliata e non prova fill. Non adattarlo silenziosamente né sommare circuiti indipendenti come se condividessero volume/capitale.

## 3. Categorie e metriche candidate

Conservare le cinque categorie RANKING_CATEGORIES e le direzioni già implementate. Il Selector v1 normalizza i rank nel cohort eleggibile/rankable, media feature nella categoria e poi categorie: i pesi correnti restano quelli. Nessun dato temporale viene inventato per renderlo rankable.

| Categoria v1 | Osservazioni candidate da qualificare |
|---|---|
| Spread | Distribuzioni/persistenza time-weighted, spread/tick, distanze effettive dal touch; tempo di conservazione di geometrie 3/3 o accorpate |
| Depth | Depth pertinente in quote e quantità **ai prezzi effettivi**; participation rispetto al notional reale per livello/merged; coverage e bilanciamento dei lati |
| Replenishment | Tempo/quantità di ricostituzione dopo depletion. Differenze snapshot includono cancels: non etichettarle tutte come consumo aggressivo |
| Volatility-to-spread | Ritorni su orizzonti preregistrati, distribuzione sigma/spread e capacità di raggiungere distanze quantizzate; volatilità non implica oscillazioni sfruttabili |
| Post-fill move | Distribuzioni side-specific per orizzonte, move sfavorevole, persistente/gap-censored. Separare label dopo crossing, dopo possibile fill e dopo fill simulato |

Metriche ulteriori candidate, senza score/pesi nuovi: hit rate di ciascuna delle tre bande teoriche/effettive per tempo valido; opportunità bidirezionali; durata prima di timeout/cancel/movimento del livello; permanenza delle condizioni; first-passage times e finestre censurate; partecipazione depth/volume per ordine. Un trade attraverso più livelli è un solo print con volume totale condiviso, non tre volumi indipendenti.

Durata/persistenza: holding intervals fino all'osservazione successiva, max_gap dichiarato, ultimo intervallo censurato; queue/opportunità censurate per perdita di coverage o fine finestra. Missing e timeout non vanno aggregati senza contatori. Non chiamare completion ratio un fill probability.

## 4. Programma, latenze e maker arrival

Quando autorizzato separatamente, qualificare prima un replay causale con una sessione simultanea, inventario pooled, solo USDT iniziali, budget reale, tre viste capitale, projected guard, maker arrival e feedback contabilizzato. ASK funding compare soltanto da base effettiva; il riciclo del cash soltanto dopo Accounting. Non inventare ASK iniziali per ottenere opportunità bidirezionali.

Reference delle latenze ER05-C/D3: arrival/ACK 10/20 ms e cancel arrival/effective 30/60 ms. Sono parametri di test, non misure reali MEXC. Definire sensitivity grid prima degli outcome usando evidenze esterne di latenza, con misure per level lifetime, cancel race, crossing all'arrivo, rifiuti/UNKNOWN, capitale bloccato e reset coda. Una modifica della ladder è una sensitivity dichiarata, non una nuova policy promossa sulla stessa sessione.

ER05-D3 dimostra che maker rejection modifica anche Risk/stock e opportunità successive. Le letture historical-rest/maker-only vanno distinte, includendo UNVERIFIABLE; non filtrare a posteriori fill scomodi dal ledger. Il trade-through del modello resta una convenzione da qualificare separatamente; FIFO L3, hidden/replenishment e price bands non sono osservati dal solo top.

## 5. Calibrazione e gate prima di cambiare i pesi

Definire prima target statistico, orizzonti, gruppi temporali/simboli, minimum samples per lato, esclusioni per coverage e gestione di survival/delisting. Creare split cronologici train/validation/final holdout e una nuova verifica prospettica; impedire overlap delle label e usare blocchi coerenti con autocorrelazione/mercati correlati. Il cohort normalizzato influenza i rank: conservare composizione e tie rule.

Confrontare sempre: gate/sort snapshot, Selector v1 invariato e soli candidati futuri preregistrati. Calibrare eventuali pesi su train, scegliere su validation e congelare prima dell'holdout. Correggere il confronto per ricerca multipla e riportare incertezza, stabilità tra finestre/simboli, tempi censurati e risultati mancanti. L'holdout non può diventare una nuova validation dopo averne visto il P&L. La sessione ETH già usata in C/D1/D2/D3 è sviluppo/diagnostica, non holdout per pesi economici.

Prima di promuovere un ranking: verifica delle metriche di osservazione, realismo delle label simulatore, robustezza a fee/mark/latency e inventario residuo, superiorità fuori campione con intervalli credibili e stabilità del cohort. Pubblicare anche esiti negativi; nessun threshold numerico economicamente ottimo è proposto ora.

## 6. Test necessari prima della fase temporale

Fixture deterministiche per cutoff/lookahead, clocks differenti, gap/stale, dedup, merge/renumber, amount minimum, crossing teorico senza ordine/volume, volume che colpisce più livelli senza duplicazione, ahead UNKNOWN, maker crossed/reject/UNVERIFIABLE, cancel fill in flight, inventory comune/zero ASK iniziali, cash riusato dopo feedback e double-accounting. Test delle durate censurate, last interval, freeze-vs-dynamic probe, definizione di coverage congiunta e invarianti delle direzioni post-fill.

Falsificatori: largo spread ma nessun raggiungimento della prima banda; crossing rapido prima dell'arrivo; top depth elevata e banda non coperta; oscillazione unidirezionale; elevate completion proxy ma costi/inventario finale negativi; rank instabile per cohort o piccole finestre; condizioni perse con stock residuo. Non correggere contemporaneamente score, policy e matcher per farli passare.

**Gate attuale:** pronto soltanto il pre-screen manuale snapshot. Dati temporali, osservazioni di fill e calibrazione/pesi restano UNAVAILABLE/non eseguiti. Nessuna nuova architettura o ottimizzazione è necessaria per la consegna ER05-E1.
