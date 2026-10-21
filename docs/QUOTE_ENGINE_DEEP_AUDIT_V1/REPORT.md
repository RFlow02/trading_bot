# STARK — Quote Engine Deep Audit & Strategy Optimization V1

19 ottobre 2026. Branch `audit/quote-engine-deep-v1`, dalla baseline `master` **9dcc77d3777784d240b1c481b1817c9f5c64120f**. Audit esclusivamente diagnostico: nessuna modifica produttiva, nessun test esistente alterato, nessun wallet, chiave, firma o ordine; percorso MEXC qualificato preservato.

## Conclusione

Il Quote Engine è una policy pura e modulare con geometria coerente nel dominio ordinario. Le sonde non hanno rilevato errori di segno dello skew o conversioni percentuali/bps errate nelle formule correnti. **3.000 casi generati**, proprietà mirate e cinque mutanti artificiali verificano parti importanti, non una prova matematica esaustiva. Restano difetti di totalità/validazione agli estremi e limiti strategici espliciti. Non è dimostrato un edge economico, né è qualificata l'integrazione Hyperliquid Spot.

Finding: **0 CRITICAL, 4 HIGH, 4 MEDIUM, 3 LOW**. HIGH indica blocker del futuro contratto live (precisione, TIF, fee, identità/feed), non un incidente mainnet già accaduto. I difetti confermati del core, le debolezze del modello e i limiti economici sono distinti in [FINDINGS](FINDINGS.md).

Suite comune ai due audit: **4.386 PASS, 3 SKIP**, 4.389 test identificati in 255 moduli, 292,41 s; una sola esecuzione full sulla baseline pulita. Nuove sonde con seed hash 0/12345 danno JSON identico per ciascuno script. [TEST_EVIDENCE](TEST_EVIDENCE.md) contiene limiti, comandi e risultati grezzi. Nessuna percentuale coverage o profitto stimata.

## Baseline, architettura e dipendenze

La copia operativa era su master con sole tre righe vuote finali rimosse in `pair_selection/selector_files/market_universe_updated.py` e cinque untracked (patch recovery e output ER05_E1). Il clone di audit parte dai byte committati; tali modifiche non sono incluse o sovrascritte. [Manifest](evidence/BASELINE_MANIFEST.json) e [verifica](evidence/SOURCE_PRESERVATION.json): 1.898 file tracked invariati durante la suite. [Inventario AST](evidence/ARCHITECTURE_INVENTORY.json): 727 Python, 159.037 righe fisiche; l'AST non equivale a review manuale di tutte le righe.

[Stato Git](evidence/GIT_STATE.json) e [hash degli artefatti](evidence/ARTIFACT_SHA256.json) permettono di verificare provenienza e byte pubblicati.

```mermaid
flowchart LR
 MD[Feed e market integrity] --> MS[MarketState: prezzi, depth quote, sigma bps]
 MS --> G[Gate mercato e input opzionali]
 INV[Inventario totale e capacità] --> G
 G --> V[Volatility widening]
 V --> I[Inventory skew e limiti lato]
 I --> S[Depth sizing riduttivo]
 S --> L[Geometria multilivello e budget]
 L --> T[Tick: merge e filtro min notional]
 T --> Q[QuoteDecision]
 Q --> N[OMS normalizer: quantità e minimi]
 N --> R[Risk e capital gate]
 R --> O[OMS e Paper]
 O --> A[Accounting e nuovo snapshot]
 A --> INV
```

Quote Engine importa MarketState come DTO e inventory/volatility/sizing; non ha client exchange, networking, state persistente o responsabilità sui fill. Freshness e stream health sono precondizioni del caller: un timestamp stale passato direttamente al core non costituisce una bypass dimostrata del percorso Risk/Coordinator. L'assetto richiesto da AGENTS è preservato: total inventory, executable capacity e available balance hanno tre funzioni diverse.

| Componente | REUSE / ADAPT / ADD / UNKNOWN | Valutazione |
| --- | --- | --- |
| Geometria e allocazione V1 | REUSE | Formule riproducibili; dominio operativo finito da esplicitare |
| Inventory ratio/skew | REUSE | Segni corretti; non è un limite di esposizione proiettata di ogni fill futuro |
| Volatility e depth sizing | REUSE / ADAPT | Opzionali e riduttivi; calibrazione/horizon ancora da validare |
| Quote DTO | REUSE | Bid/ask strettamente ordinati; semantica notional in quote |
| Tick fisso / ExecutionConstraints | ADAPT | Griglia prezzo HL dinamica e termini canonici prima del Risk |
| MarketState e freshness | REUSE / ADAPT | Stesso significato di unità; nuovo adapter snapshot L2 e clock |
| Instrument e registry | ADAPT | Identità oggi MEXC USDT-only; nessun supporto USDC con semplice string replacement |
| Fee/marketability contract | ADD | Fee effettive e maker-only provato nel payload finale |
| Hysteresis / economic veto | ADD sperimentale | Non cambiare V1 senza evidenza e profilo versionato |
| Queue / adverse selection / net edge | UNKNOWN | Ricerca disponibile, nessuna calibrazione live sufficiente |
| REPLACE core | Non giustificato | Adeguamenti modulari e nuovi adapter bastano come direzione |

Il precedente [audit Hyperliquid](https://github.com/RFlow02/trading_bot/blob/f7528df933d746fa185e461db55142689a332f9e/docs/HYPERLIQUID_INFRASTRUCTURE_AUDIT_20261019/REPORT.md) è stato consultato. Gli aspetti rilevanti sono riconfermati da nuove fixture sull'adapter **CCXT 4.5.78 effettivamente installato**, con sorgenti/hash inclusi, e dalla lettura della documentazione ufficiale corrente.

## Ricostruzione formale delle formule

Notazione: b=best bid, a=best ask, m in quote/base, quantità x in base, N/T in quote, sigma e distanze in bps; 1 bp = 1/10.000. I budget non sono quantità base o percentuali. Sia j=1..L.

**Geometria mercato.** Per 0<b<a finiti:

```text
m = (b+a)/2
S = 10000*(a-b)/m
H = S/2
d_bid,j = H*(k_bid_eff + step_bid*(j-1))
d_ask,j = H*(k_ask_eff + step_ask*(j-1))
p_bid,j = m*(1-d_bid,j/10000)
p_ask,j = m*(1+d_ask,j/10000)
```

Fonte: [quote_engine/quote_files/quote_engine.py:212–271](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L212-L271). Con k e step positivi, i bid decrescono e gli ask crescono prima di arrotondamento, e stanno ai due lati del mid. k=1 al primo livello replica il touch teorico; k<1 migliora il touch, mantenendosi passivo **sul BBO di decisione**. Ciò non assicura passività dopo latenza. Gli incrementi j non vanno confusi con moltiplicazioni percentuali del prezzo.

**Volatility.** Se abilitata e disponibile:

```text
u = sigma_bps/S
w = min(1 + widening_strength*u, max_widening_factor)
k_bid_v = k_bid*w
k_ask_v = k_ask*w
```

Fonte: [quote_engine/quote_files/volatility.py:22–83](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/volatility.py#L22-L83). È simmetrica sui k, non moltiplica gli step dei livelli. Perciò `d_j = H*(k*w + step*(j-1))`, non `w*d_j_baseline`. Prima della saturazione e dell'inventory, il primo livello dista `k*S/2 + k*strength*sigma/2` bps; dopo il cap diventa `k*max_factor*S/2`. Non c'è floor assoluto indipendente dallo spread. A spread molto stretto il cap può lasciare distanze piccole rispetto a sigma: scelta di modello da valutare, non errore algebrico dimostrato.

**Inventario totale.** B=base posseduta, Q=quote posseduta, tau target in (0,1):

```text
r = B*m/(B*m+Q)                       se valore totale > 0
z = (r-tau)/tau                       se r < tau
z = (r-tau)/(1-tau)                   se r > tau
z = 0                                se r = tau
k_bid_eff = k_bid_v*(1 + strength*z)
k_ask_eff = k_ask_v*(1 - strength*z)
T_bid = min(T_bid_config, capacità_quote)
T_ask = min(T_ask_config, capacità_base*m)
r <= min_ratio  => T_ask = 0
r >= max_ratio  => T_bid = 0
```

Fonte: [quote_engine/quote_files/inventory.py:111–169](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/inventory.py#L111-L169), [quote_engine/quote_files/inventory.py:210–282](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/inventory.py#L210-L282), [quote_engine/quote_files/quote_engine.py:689–721](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L689-L721). z è in [-1,1], strength in [0,1), quindi k rimangono positivi nel dominio rappresentabile. Più base: bid più lontano, ask più vicino; segno corretto per favorire riduzione della base. Simmetria esatta rispetto a r=.5 vale quando tau=.5 e config laterali uguali; con tau diverso la normalizzazione è deliberatamente asimmetrica. Se si fornisce capacità eseguibile, cambia il cap fisico, **non r**. Nessun inventario azzera tutto: reason `no_inventory`.

ASK budget a valore mid diviso per prezzo ask>mid impiega meno base della capacità; è conservativo. BID budget non include fee in QE: il finanziamento con fee avviene dopo, nel budget OMS. Sostituire Q con disponibile nel calcolo di r falserebbe skew e desired già finanziato.

**Depth sizing opzionale.** D_bid/D_ask sono profondità in **quote notional**, non best quantity base. Per rho in (0,1]:

```text
T_bid_eff = min(T_bid_inventory, rho*D_bid)
T_ask_eff = min(T_ask_inventory, rho*D_ask)
```

Fonte: [quote_engine/quote_files/sizing.py:20–63](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/sizing.py#L20-L63). Il cap riduce, non aumenta. La profondità MEXC è calcolata da `price*quantity`; il nuovo feed deve preservare l'unità e la finestra di profondità, non riciclare la size al touch come D.

**Allocazione multilivello.** Per lato, decay c in (0,1]:

```text
w_j = c**(j-1)
N_j = T_eff * w_j / sum(w_i)
```

Fonte: [quote_engine/quote_files/quote_engine.py:274–330](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L274-L330). In aritmetica reale somma N_j=T_eff; float introduce piccoli residui, coperti dalle tolleranze della sonda, non una prova di uguaglianza esatta. c=1 uniforme; c<1 più notional al primo livello. Stesso notional non significa stessa quantità base fra prezzi/lati diversi.

**Prezzo eseguibile V1 e merging.** `p/tick` è calcolato tramite Decimal(str(...)); BID floor, ASK ceiling salvo snap al più vicino entro 1e-6 tick. Prezzi collassati sono aggregati sommando il notional; sort e livelli ripartono da 1. Distanza pubblicata è ricalcolata `abs(p_quant-m)*10000/m`. I livelli sotto min notional sono scartati e **non redistribuiti**. Quindi L effettivo può essere minore di L configurato e il budget usato inferiore al target. Fonti: [quote_engine/quote_files/quote_engine.py:182–209](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L182-L209), [quote_engine/quote_files/quote_engine.py:604–686](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/quote_engine/quote_files/quote_engine.py#L604-L686).

**Quantità OMS.** Dopo QuoteDecision:

```text
x_raw = N_j / p_j                      divisione float
x = floor_to_lot(x_raw)                Decimal(str), snap entro 1e-12 lotti
scarta se x <= 0, x < min_amount o x*p_j < min_notional
```

Fonte: [oms/oms_files/order_normalizer.py:77–169](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/oms/oms_files/order_normalizer.py#L77-L169). Il normalizer mantiene il prezzo. Il Risk/budget vede queste quantità, non il notional teorico. Un serializer successivo non può aumentare x o aggressività; questo è un requisito nuovo essenziale per HL.

**Volatilità di input dal feed MEXC.** Su n rendimenti log dei più recenti n+1 campioni:

```text
y_i = 10000*ln(mid_i/mid_(i-1))
sigma = sqrt(sum((y_i-mean(y))**2)/n)
```

È sigma di popolazione per campione, non annualizzata, non RMS e non misura di drift. Campioni mancanti non sono interpolati o riscalati. Finestra incompleta produce None. Fonte: [market_data/market_files/mexc_client.py:338–382](https://github.com/RFlow02/trading_bot/blob/9dcc77d3777784d240b1c481b1817c9f5c64120f/market_data/market_files/mexc_client.py#L338-L382). Un trend a rendimento costante può avere sigma zero pur muovendo molto il prezzo: debolezza del modello se usata da sola come protezione, non formula implementata erroneamente.

## Gate, qualità e casi limite

Precedenza: pairing inventory/capacity e loro validazione → BBO invalido/crossed/locked, nessun lato attivo, spread sotto minimo → no inventory → input volatility → input depth → adattamenti **volatility → inventory → depth** → geometria positiva/finita → quantizzazione → minimi → QuoteDecision. Non rendere intercambiabili reason strings o ordine dei gate senza nuova approvazione.

QuoteDecision verifica ordinamento stretto e `best_own_bid < best_own_ask`; è una validazione finale, non una prova di maker-only all'arrivo. Empty/crossed BBO e zero depth con sizing attivo non generano ordini. Piccoli prezzi ordinari sono supportati dalla sonda; underflow dei pesi/budget, k evanescente e overflow del mid generano eccezioni su input accettati (Q01). La purezza non significa totalità per ogni float.

La strategia combina spread corrente, opzionale sigma, inventario e depth. Non legge imbalance/flow per anticipare la direzione: campi presenti nel MarketState non sono una feature strategica implementata. Non usa fee o probabilità di fill nel quoting. Queue position, markout e fill appartengono a Paper/ricerca; i fill proxy V1/V2/R1/R2 sono esperimenti separati e dichiarano i propri limiti. [STRATEGY_OPTIMIZATION](STRATEGY_OPTIMIZATION.md) propone confronti con baseline e test holdout senza attribuire rendimenti a queste formule.

## Hyperliquid Spot

La [specifica tick/lot](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size) usa limiti congiunti di cifre significative/decimali del prezzo e szDecimals della quantità, con eccezione per interi. Un tick fisso globale non basta: normalizzare prima Risk e conservare i termini canonici sino al wire. La fixture nuova conferma amount `0.0016→0.002`, price `12.34567→12.346` e `postOnly+Gtc→Gtc`; non consentire correzioni silenziose o fallback taker.

Per Spot: massimo **5 cifre significative**, non oltre **8−szDecimals** decimali; i prezzi interi sono ammessi anche con più cifre significative. Size ha al massimo szDecimals decimali. I minimi vanno verificati su quantità e prezzo canonici: `MinTradeSpotNtl` documenta **10 unità del quote token**, quindi 10 USDC nel profilo iniziale USDC, non un generico 10 USD da applicare a ogni mercato. I livelli piccoli vengono scartati senza aumentare quelli superstiti. [Errori e minimi ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/error-responses).

Per l'insieme iniziale USDC vanno preservati identità metadata di asset/token e vincoli effettivi; il contratto Instrument corrente rifiuta quote diversa da USDT. L2 HL è snapshot: la nuova fixture sostituisce completamente 10/11 con 9/12, senza lasciare vecchi livelli. Il feed deve produrre BBO, depth notional e clock coerenti, non delta MEXC inventati. [Formato feed](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

Fee/rebate dipendono dal conto e dallo strumento; nessuno schedule dell'utente è stato consultato. I parser installati divergono sulla valuta e sul builder nella fixture, e Accounting Paper assume maker fee positiva in quote. Non calcolare redditività sulla fee WS hardcoded né su una tariffa inventata: [fee ufficiali](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees). L'integrazione richiede questi contratti e la qualificazione OMS parallela; i due audit non rendono operativo il live.
