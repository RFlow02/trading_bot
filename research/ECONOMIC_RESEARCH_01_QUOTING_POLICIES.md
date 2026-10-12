# STARK — Economic Research 01: politiche di quotazione ed execution quality

Baseline `cb8d120225d2633255f38417134b724e8d84fa18`. Ricerca offline: nessuna Paper execution-enabled, nessun ordine, nessuna modifica a codice produttivo, piano o evidenze storiche.

Script, dati intermedi e risultati sono fuori dal repository, in `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/econ_research_01/`:

- `econ01.py`, `validate_baseline.py`, `qe_price_rule.py`;
- `microstructure.py`, `analyse.py`, `postprocess.py`, `expected_pnl.py`;
- `out/`, `results.json`, `fill_summary.json`, `expected_pnl.json`.

## Esito

**UNFAVORABLE** per l'ipotesi economica su ETH/USDT. Con le latenze reali e il modello PaperExchange congelato, nessuna delle tre politiche ha un P&L atteso per decisione non negativo: tutti gli intervalli di confidenza al 95 % escludono lo zero.

L'alternativa C (miglioramento di prezzo) non differisce in modo misurabile dalla baseline sulle stesse decisioni. L'alternativa B (ingresso guidato dagli eventi) migliora molto la qualità dell'evidenza: la coda passa da KNOWN nel 40 % dei casi al 95 %. Non migliora però l'economia.

**Raccomandazione:** passare a una ricerca comparativa su altre coppie con il Pair Selector. Su ETH/USDT lo spread strutturale è di un tick (0,04 bps); al touch se ne cattura al massimo metà, 0,02 bps per fill. La selezione avversa misurata sui fill (−0,6…−0,9 bps a 1 s) è 30–45 volte più grande: non è un problema di campione o di taratura.

| Asse | Verdetto |
| --- | --- |
| Feasibility tecnica | **Sì.** Harness causale validato esattamente contro il Trial 5 nativo |
| Execution quality | B migliora la conoscenza FIFO (KNOWN 95 %, opportunità non modellate da 44 % a 0,5 %); C aumenta i fill senza ridurre in modo dimostrabile la selezione avversa |
| Edge economico | **Assente** per A, B e C su ETH/USDT nel campione |

## 1. Ipotesi e dati

**Ipotesi.** Una politica maker alternativa può offrire condizioni di esecuzione migliori della baseline, con gli stessi dati, latenze, capitale e controlli.

**Dati.** Catture pubbliche registrate dal runner, tutte verificate con `captured_events`: byte originali, envelope, catena `prefix_sha256`, identità nativa dei trade.

| Insieme | Catture | Book attivo | Uso |
| --- | --- | --- | --- |
| Microstruttura (osservazionale) | 21 (d1_4b4 … Trial 5; d1_4b3 esclusa, formato frame precedente) | 1.971 s (~33 min) | Gate B |
| Controfattuale (con qualifica Clock Q0 ricostruibile) | 14 (d1_4b7 … Trial 5) | ~15 min | Gate A, C, E, F |

Sulle 14 catture: 3.907 decisioni causali su griglia di 200 ms, di cui 3.120 ammissibili. Il campione approssimativamente indipendente conta 167 blocchi non sovrapposti di 5 s.

## 2. Vincoli causali (Gate 0)

**Prezzo bid.** La QuoteEngine calcola `mid × (1 − k·½spread)`. Il fattore k è ridotto dallo skew di inventario (0 ETH contro un target del 50 %) e il prezzo è arrotondato per difetto al tick. L'ho verificato con la QuoteEngine nativa e i parametri del piano: **bid = best bid per spread fino a 9 tick**, un tick dentro solo da 10 tick in su (`qe_price_rule.py`).

**Keep, cancel, replace.** L'OMS (`diff_engine`, `action_planner`) applica tre regole:

- KEEP se prezzo e quantità desiderati coincidono con l'ordine vivo;
- altrimenti REPLACE, cioè CANCEL seguito da un nuovo PLACE;
- nessun CANCEL finché l'ordine è PENDING_NEW, cioè prima dell'ACK (~1,6 s).

Alla chiusura della finestra si ha target zero e quindi CANCEL.

**FIFO KNOWN/UNKNOWN.** All'arrivo, un ordine al best price ha coda nota solo se il livello al suo prezzo ha avuto un aggiornamento con tempo exchange ≥ arrivo − 1.000 ms (`max_book_age_ms`); altrimenti la coda è UNKNOWN. Dentro uno spread fresco la coda è EMPTY, cioè nota e vuota. Un aggiornamento successivo positivo non ricostruisce una coda UNKNOWN.

**Fill certificato.** Due casi:

- un trade che attraversa il prezzo (SELL sotto il nostro bid): fill anche con coda UNKNOWN;
- con coda KNOWN, il volume al prezzo che supera la coda davanti.

Con coda UNKNOWN i trade al prezzo diventano solo `UnmodeledFillOpportunity`.

**Dati disponibili prima di D.** Sono gli eventi con availability ≤ D:

- top of book con quantità;
- delta L2 aggregati a 100 ms, che contengono solo i livelli cambiati;
- trade con lato aggressore;
- volatilità campionata a 1 Hz.

Mancano invece:

- la coda per ordine (L3);
- i livelli non cambiati dopo l'avvio della sessione, perché il Paper vede solo i delta in sessione;
- tutto ciò che è pubblicato dopo D.

Ritardo di pubblicazione osservato: ~270 ms.

**Tempi.** Arrivo = `upper(D + Broute) + 40 ms`, cioè la regola nativa del CycleClock (compensation + `place_arrival`). L'ordine arriva ~100 ms (tempo exchange) dopo D, con informazione vecchia di ≥ ~270 ms.

## 3. Riproduzione della baseline (Gate A)

- **Replay nativo V2 del Trial 5:** FAITHFUL (TRIAL5_REPORT).
- **Harness controfattuale, al D reale del ciclo 0 del Trial 5** (`validate_baseline.py`), riproduce esattamente:
  - prezzo 2546,76, quantità 0,00785;
  - arrivo `…135695` e arrivo del cancel `…140292` (uguali al journal);
  - coda UNKNOWN;
  - 1 opportunità non modellata da 0,01031 ETH;
  - 0 fill, stato finale REMOVED.
- **Durata generica:** la regola D + 23 cadenze differisce dal cancel reale di 6 ms (jitter della cadenza). È dichiarata.

I Trial 3 e 4 entrano solo come catture osservazionali e controfattuali, non come replay certificati.

**L'harness è un prototipo di ricerca isolato.** Riusa in sola lettura gli owner nativi: decoder verificato, Clock (`exchange_interval`), PaperExchange congelato, QuoteEngine per la verifica del prezzo. **Non è equivalente a una Paper nativa.** Invarianti non verificati nel sistema integrato:

- veti Risk per freschezza di ticker, depth e volatilità (sostituiti dal solo controllo venue sull'età dell'ultimo trade, ≤ 2 s);
- REPLACE dell'OMS su variazione del best bid (qui la durata è fissa, come nei trial);
- Health, Recovery e journal;
- interazione tra ordini e inventario: ogni decisione è un ordine indipendente in un proprio PaperExchange.

## 4. Microstruttura ETH/USDT (Gate B, 21 catture, osservazionale)

| Misura | Valore |
| --- | --- |
| Spread di 1 tick (0,04 bps) | **87,8 %** del tempo; 2 tick 2,5 %; ≥ 3 tick 9,7 % (code fino a decine di tick nei transitori) |
| Profondità al best bid / ask (mediana per cattura) | da 0,1 a 94 ETH, tipicamente 2–5 ETH al bid e 5–50 ETH all'ask |
| Order book imbalance (mediana per cattura) | da −1,00 a +0,87: forte eterogeneità tra regimi |
| Età del livello al best bid alla pubblicazione del top | ≤ 1.000 ms nel **43,6 %** dei casi; mai aggiornato in sessione nel 6,3 % (fino al 73 % in sessioni calme) |
| Durata di un top invariato (mediana per cattura) | 100–300 ms in sessioni attive; fino a 28–36 s in sessioni calme |
| Trade | ~167 al minuto; volume SELL 20,8 ETH/min, BUY 18,7 ETH/min |
| Variazione del mid a 1 s / 5 s | quota zero 50–100 % / 9–100 % secondo la cattura; p90 a 5 s fino a ~3 bps |

**Domanda centrale.** Con le latenze attuali, quanto spesso un ordine maker al best bid arriva con il livello abbastanza fresco da avere una coda nota?

- **39,5 %** delle decisioni ammissibili (IC95 bootstrap per cattura 28,8–50,9 %);
- per cattura varia dallo **0 %** (trial3_prep, livello fermo) al **95 %** (d1_4b8_s1).

**Età prevista all'arrivo, calcolata solo con informazioni a D:**

- p10 542 ms, p50 1.576 ms, p90 9.774 ms;
- 209 decisioni senza alcun aggiornamento del livello in sessione.

Limiti distinti:

- **Mercato:** in regimi calmi un best bid profondo e stabile non riceve delta, quindi la coda risulta UNKNOWN anche con ordini identici.
- **Feed:** L2 aggregato solo per livelli cambiati, nessun L3, ritardo di pubblicazione ~270 ms, storia pre-sessione invisibile al Paper.
- **Modello PaperExchange:** finestra di freschezza di 1.000 ms, nessuna ricostruzione di una coda UNKNOWN, nessun fill al prezzo con coda UNKNOWN.
- **Politica:** sempre al touch, nessun condizionamento sugli eventi, un livello, durata fissa.

## 5. Confronto delle politiche (Gate C, D, E)

Le politiche sono dichiarate prima di guardare gli esiti; nessuna soglia è stata scelta sugli esiti.

- **A — baseline:** bid al best bid (prezzo nativo QuoteEngine), 20 USDT, durata 23 cadenze, poi CANCEL.
- **B(T) — event-driven:** come A, ma entra solo se l'ultimo aggiornamento del livello al best bid **disponibile a D** implica un'età all'arrivo ≤ T. Soglie pre-dichiarate: 750, 1.000 (soglia del modello) e 1.250 ms (scommessa su aggiornamenti successivi). Gli esiti FIFO non sono mai usati come segnale.
- **C — miglioramento condizionato:** solo con spread ≥ 2 tick, bid = best bid + 1 tick, sempre sotto l'ask (maker). Con spread di un tick non quota. Il campione è sufficiente per testarla: 14,7 % delle decisioni ammissibili, 460 decisioni, 27 blocchi indipendenti.

Le tre politiche hanno stesso feed, timeline, PaperExchange, latenze, budget, fee (maker 0) e controllo venue.

| Metrica (tutte le decisioni ammissibili) | A | B750 | B1000 | B1250 | C |
| --- | --- | --- | --- | --- | --- |
| Decisioni in cui entra | 3.120 (100 %) | 654 (21 %) | 970 (31 %) | 1.215 (39 %) | 460 (15 %) |
| **FIFO KNOWN all'arrivo** | **39,5 %** | 95,4 % | **95,4 %** | 83,5 % | 82,0 % (EMPTY o LEVEL) |
| FIFO UNKNOWN | 60,5 % | 4,6 % | 4,6 % | 16,5 % | 18,0 % |
| Fallimenti dell'ipotesi (entrata con previsione fresca, arrivo UNKNOWN) | — | 30 | 45 | 201 | — |
| Decisioni con fill certificato | 28,9 % | 39,6 % | 39,1 % | 37,2 % | **63,5 %** |
| Quota del fill per attraversamento del prezzo | 80 % | 70 % | 68 % | 71 % | 63 % |
| Decisioni con opportunità non modellate | **43,8 %** | 0,5 % | 0,5 % | 8,1 % | 4,1 % |
| Coda davanti, se nota (mediana) | 5,2 ETH | 4,1 | 4,1 | 4,4 | 0,0 |
| Frazione media riempita (esposizione d'inventario) | 0,29 | 0,39 | 0,39 | 0,37 | 0,62 |
| Tempo a riposo | ~4,6 s, salvo fill | idem | idem | idem | idem |

**Markout per fill certificato, in bps rispetto al prezzo di fill** (IC95 bootstrap per cattura). Include la cattura dello spread: con un tick di spread, il massimo dal mid è 0,02 bps.

| Politica | 1 s | 5 s | 10 s | Fill al prezzo (coda nota), 1 s | Fill per attraversamento, 1 s |
| --- | --- | --- | --- | --- | --- |
| A | −0,735 [−0,93; −0,58] | −0,85 | −1,064 [−1,35; −0,85] | −0,036 [−0,12; 0,01] | −0,907 [−1,19; −0,74] |
| B1000 | −0,591 [−0,90; −0,32] | −0,74 | −0,889 [−1,28; −0,56] | −0,032 | −0,854 |
| C | −0,184 [−0,44; 0,01] | −0,24 | −0,415 [−0,67; −0,24] | +0,090 [−0,06; 0,27] | −0,343 |

**P&L atteso per decisione**, in bps del nozionale dell'ordine: somma dei fill × markout, 0 senza fill; le opportunità UNKNOWN non contano né come guadagno né come perdita.

| Politica | 1 s | 5 s | 10 s |
| --- | --- | --- | --- |
| A | −0,212 [−0,28; −0,13] | −0,250 [−0,35; −0,16] | −0,311 [−0,42; −0,20] |
| B1000 | −0,226 [−0,35; −0,10] | −0,291 [−0,42; −0,16] | −0,359 [−0,50; −0,21] |
| C | −0,128 [−0,29; −0,02] | −0,155 [−0,34; −0,05] | −0,307 [−0,47; −0,17] |
| **C − A appaiato**, stesse 460 decisioni | +0,022 [−0,009; +0,062] | −0,019 [−0,058; +0,011] | −0,038 [−0,123; +0,043] |

**Selezione avversa.**

- Variazione del mid nei 5 s dopo l'arrivo:
  - incondizionata: −0,04 bps;
  - dopo un fill di A: **−0,77 bps**;
  - dopo un'opportunità non modellata: −0,15 bps.
- I fill arrivano soprattutto quando il prezzo scende attraverso il nostro bid: è selezione avversa, non spread catturato.
- I fill dalla coda nota hanno markout circa 0 a 1 s, ma negativo a 10 s (−1,1 bps per A).

## 6. FIFO KNOWN/UNKNOWN

- **A:** 39,5 % KNOWN, 60,5 % UNKNOWN; per cattura da 0 a 95 %. In coerenza, gli ordini reali dei Trial 3, 4 e 5 sono stati tutti UNKNOWN. Nelle loro catture il tasso KNOWN controfattuale è 36 %, 44 % e 40 %.
- **B1000:** **95,4 %** KNOWN (IC95 93,7–97,2 %), con il 31 % delle opportunità di quotazione. I 45 fallimenti dell'ipotesi sono registrati, non esclusi.
- **C:** 82 % KNOWN, soprattutto EMPTY (coda davanti mediana 0).

## 7. Fill certificati e opportunità non modellate

- **A:** 1.015 fill su 3.120 decisioni; volume aggressivo al prezzo non modellato nel 43,8 % delle decisioni (685 ETH sommati su decisioni sovrapposte, che contano più volte gli stessi trade).
- **B1000:** 410 fill, opportunità non modellate quasi azzerate (0,95 ETH). Con B il modello «vede» quasi tutto ciò che accade al nostro prezzo: le simulazioni diventano certificabili.
- **C:** il numero di fill raddoppia rispetto ad A sulle stesse decisioni (63,5 % contro 37,2 %). Il P&L atteso però non migliora in modo dimostrabile.

Nessuna opportunità UNKNOWN è stata trattata come fill o come mancato guadagno.

## 8. Limiti statistici (Gate F)

- **Dimensione:** 14 catture, ~15 minuti di book attivo, 167 blocchi indipendenti di 5 s. Ordini consecutivi si sovrappongono e condividono gli stessi trade, quindi tutti gli IC sono bootstrap per cattura.
- **Eterogeneità:** è forte tra i regimi (KNOWN 0–95 %, fill 0–58 % per cattura). Quattordici cluster bastano per il segno del P&L di A e B, non per differenze piccole.
- **Fuori campione:** confronto cronologico tra le prime 7 catture (esplorazione) e le ultime 7 (conferma). Le soglie erano pre-dichiarate, quindi nulla è stato stimato sul primo blocco.
  - Il P&L negativo si conferma per A, B1000 e C in entrambe le metà: A −0,17/−0,26 bps a 1 s, B1000 −0,21/−0,25, C −0,03/−0,23.
  - Il vantaggio di C visto in esplorazione **non si conferma**.
- **Modello:** il PaperExchange certifica i fill solo per attraversamento o con coda nota. Con coda UNKNOWN i fill reali al prezzo sono ignoti: possono esistere nel mercato vero e non vanno trattati né come zero né come positivi. È l'unica fonte di sottostima di A, e B la riduce quasi a zero. Anche così il P&L di B resta negativo.
- **Dati aggiuntivi necessari:**
  - per distinguere C da A a 1 s (differenza osservata 0,022 bps, semi-ampiezza dell'IC ~0,035 bps) servirebbero circa 6–7 volte più decisioni con spread largo, cioè ~3.000 decisioni, ~2 ore di book attivo;
  - anche con un C significativamente migliore, il suo P&L resterebbe negativo (IC a 10 s [−0,47; −0,17]);
  - per invertire il segno su ETH/USDT servirebbe ridurre la selezione avversa di un ordine di grandezza: non è una questione di campione.

## 9. Decisione raccomandata

**Passare a una ricerca comparativa su altre coppie con il Pair Selector.** Le evidenze:

1. Su ETH/USDT lo spread è di un tick per l'88 % del tempo, pari a **0,04 bps**: il massimo catturabile al touch è 0,02 bps per fill.
2. La selezione avversa misurata sui fill certificati è di −0,6…−0,9 bps a 1 s e circa −1 bps a 10 s: **30–45 volte lo spread catturabile**. Il P&L atteso per decisione è negativo con IC lontano dallo zero.
3. Nessuna delle alternative causali semplici cambia il segno: B migliora l'osservabilità, C i fill, nessuna l'edge.
4. Il Pair Selector (`prescreen_market_making_candidates`) filtra già le coppie per spread in bps (min/max), volume e storia. Una coppia con spread relativo più ampio rispetto alla volatilità a breve è la variabile economica che qui manca.

**Raccomandazioni secondarie** (da autorizzare):

- Se si fanno altre Paper su ETH/USDT a scopo **tecnico**, B1000 è la politica di misura più informativa: coda KNOWN nel 95 % dei casi, opportunità non modellate quasi assenti. Cambia la strategia operativa, quindi richiede un task esplicito.
- Prima di qualsiasi Paper su un'altra coppia, serve una **campagna read-only execution-disabled**: catture pubbliche di 10 minuti per ciascuna di 3–5 coppie candidate del Pair Selector, ripetute in 3 fasce orarie, analizzate con gli stessi script. Va prima verificato che il runner, oggi vincolato a ETH/USDT nel piano e nell'adapter, supporti altri simboli: è un task separato.
- Non proseguire su ETH/USDT con la politica attuale aspettandosi un'evidenza economica: misurerebbe soprattutto selezione avversa e code UNKNOWN.

Nessuna modifica a QuoteEngine, PaperExchange, Risk, OMS, Accounting, piano o strategia. Nessuna redditività dichiarata.
