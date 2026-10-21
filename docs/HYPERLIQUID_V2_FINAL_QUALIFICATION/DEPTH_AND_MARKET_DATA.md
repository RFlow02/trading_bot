# Profondità e Market Data — analisi empirica

## Definizioni e denominatori

La banda originale è10bps **dal touch di ciascun lato**, non dal mid:
`low=best_bid*(1-.001)`, `high=best_ask*(1+.001)`. La profondità in quote asset
è la somma `price*base_size` dei livelli entro il rispettivo limite. Il contratto
nativo richiede un livello esterno strettamente oltre ciascun margine: l'uguaglianza
non basta. Il nuovo test verifica formule, unità e witness senza alterarle.

Ogni snapshot sostituisce interamente il precedente. Se l'ultimo dei20livelli
non supera il margine, la depth completa è UNKNOWN; la somma visibile è al più
un lower bound. Non si tratta di liquidità zero. Anche meno di20livelli non
certifica l'esaurimento del book senza un flag esplicito del protocollo.

La proporzione di snapshot geometricamente completi e la coverage nel tempo sono
metriche diverse. La seconda integra gli intervalli effettivamente osservati,
troncati dalla scadenza sia del source time sia della ricezione. Nessun dato
prericezione viene reso disponibile retroattivamente. Le tabelle sotto hanno
45s come denominatore per finestra. Le estensioni in tabella sono mediane;
il numero di livelli è il minimo osservato BID/ASK, con min/max completi nel CSV.
Gli ultimi checkpoint non vengono prolungati
artificialmente fino alla fine nella diagnostica.

| Finestra | Coin / label metadata | BID/ASK livelli | Ultimo BID bps | Ultimo ASK bps | Snapshot full-band | QUOTE coverage |
|---|---|---|---|---|---|---|
| smoke_1 | PURR/USDC / PURR | 20/20 | 65.73 | 82.27 | 100% | 23.08% |
| smoke_1 | @1 / HFUN | 20/20 | 235.50 | 247.49 | 100% | 0.00% |
| smoke_1 | @107 / HYPE | 20/20 | 5.82 | 6.31 | 0% | 0.00% |
| smoke_1 | @142 / UBTC | 20/20 | 3.51 | 3.45 | 0% | 0.00% |
| smoke_1 | @151 / UETH | 20/20 | 8.78 | 8.78 | 0% | 0.00% |
| smoke_1 | @704 / QQQX | 20/11 | 1905.15 | 198035.73 | 100% | 96.21% |
| smoke_2 | PURR/USDC / PURR | 20/20 | 60.26 | 89.87 | 100% | 77.09% |
| smoke_2 | @1 / HFUN | 20/20 | 235.50 | 247.49 | 100% | 0.00% |
| smoke_2 | @107 / HYPE | 20/20 | 6.00 | 6.62 | 0% | 0.00% |
| smoke_2 | @142 / UBTC | 20/20 | 3.51 | 3.99 | 0% | 0.00% |
| smoke_2 | @151 / UETH | 20/20 | 8.57 | 8.98 | 0% | 0.00% |
| smoke_2 | @704 / QQQX | 20/12 | 1906.94 | 197952.09 | 100% | 93.68% |
| smoke_3 | PURR/USDC / PURR | 20/20 | 60.15 | 89.97 | 100% | 61.22% |
| smoke_3 | @1 / HFUN | 20/20 | 235.50 | 247.49 | 100% | 0.00% |
| smoke_3 | @107 / HYPE | 20/20 | 5.37 | 7.12 | 0% | 0.00% |
| smoke_3 | @142 / UBTC | 20/20 | 3.27 | 3.63 | 0% | 0.00% |
| smoke_3 | @151 / UETH | 20/20 | 8.57 | 9.39 | 0% | 0.00% |
| smoke_3 | @704 / QQQX | 20/10 | 1910.31 | 197882.92 | 100% | 88.14% |

Ogni strumento ha28snapshot nel totale; i livelli effettivi min/max e le
distribuzioni sono in DEPTH_TABLE.csv/JSON e nel DIAGNOSTICS.json dei raw.
HYPE/UBTC/UETH mostrano troncamento prima della banda; non è un errore bps o un
delta non applicato. PURR/HFUN raggiungono la banda, ma l'ampiezza non implica
notional sufficiente: per esempio il bid HFUN osservato nella banda vale circa
39USDC, lontano dai1000USDC di depth necessari a un ordine100 con partecipazione
massima10%. È un insufficiente notional **per quel sizing e quella banda**,
non una conclusione sulla liquidità globale. I prezzi remoti di QQQX dimostrano
che raggiungere geometricamente la banda non identifica un mercato utilizzabile.

## Fasce, persistenza e attività

Le tre nuove finestre appartengono aUTC_2. Il precedente capture verificato di
UBTC inUTC_1 ha anch'esso coverage0; è una seconda osservazione esplorativa,
con sorgenti/piano propri, non una finestra aggiunta alla validazione. UTC_0 non
osservato. Non generalizzare questi pochi minuti a ogni fascia o regime.

Per ciascuna delle18celle asset/finestra, DIAGNOSTICS conserva l'integrale di
freshness per canale, full-depth, QUOTE_READY, MARKOUT_READY e simultaneità di
tutti e tre i canali. La coverage nativa richiede book completo+ticker; la
simultaneità a tre è riportata separatamente e non sostituisce la definizione.
Correlazioni esplorative su blocchi10s fra quota snapshot completi, spread e
numero trade sono nel JSON; in molte celle la quota è costante0o1 e la
correlazione è UNKNOWN per varianza nulla. Pochi blocchi dipendenti non consentono
inferenza cross-asset o causale. Volume24h è uno strato del campione, non misura
diretta della liquidità della banda e non un ranking di opportunità.

## Cadenza, ritardi e markout

| Coin | Frame L2 | Frame BBO | Frame trades | Trade unici correnti | Trade pre-window unici | Max p95 L2 source age ms | Max p95 bus→worker ms |
|---|---|---|---|---|---|---|---|
| PURR/USDC | 28 | 70 | 6 | 4 | 90 | 1051 | 20 |
| @1 | 28 | 0 | 3 | 0 | 90 | 998 | 8 |
| @107 | 28 | 489 | 53 | 95 | 89 | 1021 | 10 |
| @142 | 28 | 606 | 32 | 41 | 87 | 1021 | 14 |
| @151 | 28 | 502 | 7 | 4 | 90 | 1216 | 15 |
| @704 | 28 | 133 | 3 | 0 | 90 | 907 | 17 |

L2 p95 interarrivo raggiunge5712ms nel campione; p95 source age all'arrivo arriva
a1216ms per UETH. I campioni sono troppo piccoli per una SLA o una stima robusta
della coda estrema. Nessun cambiamento della Research freshness8000ms, né del
Risk Paper5000ms. Il secondo può correttamente vietare periodi che la Research
analizza ancora. Le due funzioni non devono coincidere.

Il BBO HFUN è assente, mentre L2 continua: un canale event-driven quieto non
dimostra una disconnessione globale. Nel profilo originale manca comunque
TICKER_READY. Per PURR la copertura QUOTE_READY è23.08%,77.09%,61.22% nelle tre
finestre, nonostante full-band geometrica100%. Le assenze non vengono curate
allungando la freshness o usando deadline come heartbeat.

| Coin | Lato | Horizon s | Proxy | Valid post-fill | Censurati | Missing osservabili |
|---|---|---|---|---|---|---|
| PURR/USDC | BID | 1.0 | 2 | 0 | 0 | 2 |
| PURR/USDC | BID | 5.0 | 2 | 0 | 0 | 2 |
| PURR/USDC | ASK | 1.0 | 2 | 0 | 0 | 2 |
| PURR/USDC | ASK | 5.0 | 2 | 0 | 0 | 2 |
| @1 | BID | 1.0 | 0 | 0 | 0 | 0 |
| @1 | BID | 5.0 | 0 | 0 | 0 | 0 |
| @1 | ASK | 1.0 | 0 | 0 | 0 | 0 |
| @1 | ASK | 5.0 | 0 | 0 | 0 | 0 |
| @107 | BID | 1.0 | 28 | 6 | 3 | 19 |
| @107 | BID | 5.0 | 28 | 8 | 3 | 17 |
| @107 | ASK | 1.0 | 67 | 28 | 0 | 39 |
| @107 | ASK | 5.0 | 67 | 9 | 2 | 56 |
| @142 | BID | 1.0 | 26 | 16 | 0 | 10 |
| @142 | BID | 5.0 | 26 | 8 | 2 | 16 |
| @142 | ASK | 1.0 | 15 | 7 | 0 | 8 |
| @142 | ASK | 5.0 | 15 | 6 | 0 | 9 |
| @151 | BID | 1.0 | 1 | 0 | 0 | 1 |
| @151 | BID | 5.0 | 1 | 0 | 0 | 1 |
| @151 | ASK | 1.0 | 3 | 2 | 0 | 1 |
| @151 | ASK | 5.0 | 3 | 1 | 2 | 0 |
| @704 | BID | 1.0 | 0 | 0 | 0 | 0 |
| @704 | BID | 5.0 | 0 | 0 | 0 | 0 |
| @704 | ASK | 1.0 | 0 | 0 | 0 | 0 |
| @704 | ASK | 5.0 | 0 | 0 | 0 | 0 |

Per HYPE47/95proxy hanno entry mid strettamente pre-trade entro250ms; UBTC34/41,
UETH3/4, PURR0/4. CHANNEL_METRICS distingue source age dei trade correnti dallo
storico iniziale; la distribuzione grezza in DIAGNOSTICS include anche lo storico
e non va interpretata come staleness del trade corrente. La missingness dei
markout osservabili supera ampiamente20% in diverse celle. La censura a fine
finestra è distinta. Nessun futuro viene imputato da un mid invariato o da L2
successivo fuori lag. Trade pubblici sono proxy, non fill U1.

Le metriche `messages` del primo diagnostico contano millisecondi di ricezione
distinti e possono coalescere messaggi simultanei. CHANNEL_METRICS riporta invece
il numero esatto dei frame per coin/canale; è la fonte per i conteggi della tabella.
Nessuna metrica diagnostica autorizza ordini o sostituisce il motore statistico.

## Continuità e risorse

2072frame,2112eventi normalizzati; raw iniziali pre-window conservati,144proxy
correnti complessivi, una duplicazione trade identica. Gap osservati0, reconnect0,
overflow0. Questa è osservazione della connessione, non prova di perdita wire0.
Tutti i frame hanno wire hash verificato e ordine trasporto<=bus<=processing.
Drift e massimi per finestra sono in CLOCK_RECONCILIATION.

| Finestra | Frame / eventi | CPU processo s | Wall finestra s | RSS MiB osservata | Coda max | Disco byte |
|---|---|---|---|---|---|---|
| smoke_1 | 685/701 | 0.859375 | 45.098 | 154.0 | 9 | 1828126 |
| smoke_2 | 788/814 | 1.140625 | 45.218 | 153.92 | 16 | 1848606 |
| smoke_3 | 599/597 | 1.015625 | 45.168 | 154.73 | 8 | 1709219 |

Il footprint su disco è circa5.14MiB per i tre capture; la CPU è CPU processuale,
non wall time. RSS campionata massima circa155MiB, non picco OS garantito. Lo
storage dello smoke non giustifica abbassare i massimali della campagna lunga:
profilo eventi, finestre, griglie e serializzazione possono aumentare il costo.
La prova a carico concorrente conservata nella review precedente aveva perso
deadline checkpoint: non eseguire FULL e acquisizione insieme.

## Esperimento separato sui livelli aggregati

Il protocollo ufficiale descrive snapshot e opzioni aggregate; REST rimane
limitato a20livelli. Fonti: [subscriptions](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions),
[L2 REST](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint).

È stato preregistrato un esperimento REST distinto,36richieste massime,
due ripetizioni×sei strumenti×full precision/nSigFigs5/nSigFigs4, banda invariata10bps,
massimo180s. Effettivamente36risposte HTTP200 in10.22s. Il parser originale rifiuta
24risposte aggregate per il campo aggiuntivo `spread`; risultati e raw conservati.

La successiva **proiezione offline POSTHOC**, dichiarata separatamente, conserva
coin/time/levels e archivia il campo aggiuntivo; non cambia adapter, raw, piano
o risultati iniziali. Misura solo estensione geometrica, non depth nativa esatta.

| Coin | Profilo REST | Estensione BID bps,2query | Estensione ASK bps,2query | Reach10bps geometrico |
|---|---|---|---|---|
| @107 | FULL_PRECISION | 5.13–5.13 | 6.00–7.38 | 0/2 |
| @107 | SIGFIG5 | 4.50–5.00 | 6.12–7.38 | 0/2 |
| @107 | SIGFIG4 | 23.75–23.75 | 23.75–23.75 | 2/2 |
| @142 | FULL_PRECISION | 3.63–4.11 | 3.39–3.87 | 0/2 |
| @142 | SIGFIG5 | 4.11–4.72 | 3.39–3.39 | 0/2 |
| @142 | SIGFIG4 | 22.99–22.99 | 22.99–24.20 | 2/2 |
| @151 | FULL_PRECISION | 9.40–10.62 | 8.99–10.21 | 0/2 |
| @151 | SIGFIG5 | 9.40–9.80 | 8.99–9.39 | 0/2 |
| @151 | SIGFIG4 | 81.70–81.70 | 77.58–77.58 | 2/2 |

Sigfig4 permette di raggiungere geometricamente10bps per questi tre strumenti,
ma non identifica il notional preciso nella banda. Le query REST sono sequenziali
e i source time possono differire; non attribuire differenze a un solo fattore.
Prezzo aggregato, limiti del bucket e prezzo dei suoi costituenti non sono
intercambiabili. `bucket_price*sum_size` non è automaticamente il quote-notional
esatto dei livelli originali. Non usare questa proiezione per far passare V2.

## Profili e prossimo esperimento

| Profilo | Stato | Motivazione / accettazione |
|---|---|---|
| HL_NATIVE_V2_8S_10BPS_500MS | Conservato e qualificato offline | Originale, full band reale; nessun candidato nello smoke. Nessuna SLA prolungata |
| HL_RISK_PAPER_5S_U1 | Conservato | Veto operativo separato; mai allargato per adattarlo al feed lento |
| AGG_SIGFIG4_GEOMETRY_EXPLORATORY | Solo diagnostica | Estensione osservata; bucket/notional non provati, vietato come input qualificante |
| RAW_BBO_PLUS_AGG_DEPTH_CONSERVATIVE | PROPOSTA/OPEN, non implementata | Feed separati e profilo nominato; provare rounding, intervalli dei bucket e lower bound della somma nella banda10bps senza overstatement |
| L2_DERIVED_BBO_RESEARCH | PROPOSTA/OPEN, non implementata | BBO derivato solo da snapshot realmente disponibili, propri clock; non inventa aggiornamenti fra snapshot e non risolve automaticamente markout250ms |

Prima di una promozione di variante: specificare semantica e identificatore feed,
conservare raw/agg distinti, testare tutti i confini di quantizzazione e0quote
notional sovrastimato rispetto a un oracle sintetico completo; verificare ogni
livello raw osservabile contro gli intervalli dichiarati del bucket e rifiutare
qualsiasi violazione. Un test osservazionale non prova i costituenti invisibili:
serve un contratto primario verificabile o il limite resta OPEN. Poi nuova qualifica
del codice/profilo, nuove finestre preregistrate e statistiche native invariate.
Nessuna riduzione arbitraria della banda, dei blocchi, della missingness o dei gate.
