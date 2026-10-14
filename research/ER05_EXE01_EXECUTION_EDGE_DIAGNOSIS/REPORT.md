# ER05-EXE-01 — Diagnosi indipendente del modello di esecuzione e dell'edge economico

**Stato: completato.** Decisione preregistrata: **`PRIORITIZE_ORDER_LIFECYCLE_EXPERIMENT`**.

Nessun ordine reale, nessuna credenziale, nessuna rete, nessuna nuova acquisizione, nessun nuovo replay della strategia. Nessuna
modifica a Quote Engine, OMS, Risk, Accounting, PaperExchange, strategia, evidenze o risultati storici. Tutto quello che segue è
descrittivo e in-sample: una sola acquisizione MEXC di due ore, quattro mercati, modello di timing dichiarato e non misurato. Nulla
qui dimostra perdite o profitti reali.

Tabelle complete: [results/TABLES.md](results/TABLES.md). Audit del matching: [MATCHING_AUDIT.md](MATCHING_AUDIT.md). Valori
macchina: [results/EVALUATION.json](results/EVALUATION.json) e `results/runs/*/*/DIAGNOSIS.json`.

## Sintesi

- **Il modello non è difettoso nei punti verificabili.** Tutte le 9 invarianti passano su tutte le 16 run esistenti. La riesecuzione
  open-loop della PaperExchange non modificata riproduce identici fill, opportunità non modellate, valutazioni maker e stato finale
  degli ordini (§2).
- **Il modello non è uniformemente pessimista.**
  - È pessimista sui fill al prezzo esatto, perché la coda è sconosciuta all'arrivo per il 65–91% degli ordini.
  - È ottimista sugli incroci del book senza print: omette fill che un venue reale darebbe e che, in media, sono avversi.
  - L'aritmetica statica dice che l'omissione ottimista pesa più di quella pessimista: −0,3 / −3,0 / −17,0 / −3,2 USDT contro
    +0,07 / −0,06 / +0,14 / +0,43 USDT (APR / PAID / SMART / ETH).
- **Il trade-through non spiega le perdite come artefatto.** I fill trade-through sono il 93–100% del totale. Però sono gli eventi che
  un venue con priorità di prezzo eseguirebbe comunque, e la loro quantità è anzi sottostimata.
- **La meccanica delle perdite cambia per mercato.**
  - APR, PAID e SMART perdono soprattutto per il movimento dopo il fill e per la detenzione dell'inventario (C+D pari all'85–94% dei
    termini negativi), con quote che all'arrivo erano vantaggiose (A > 0).
  - ETH perde soprattutto per selezione: il mercato attraversa la quota prima del fill (B, 53% dei termini negativi).
  - Il gap di break-even di ETH (1,80 bps) è 90 volte il mezzo spread mediano (0,020 bps). Nessun miglioramento della quota può
    colmarlo con il solo spread.
- **L'unica inefficienza della politica con segno favorevole misurabile riguarda il ciclo di vita degli ordini.**
  - Su ETH il 31% dei trade avviene mentre siamo assenti per reject, cooldown, replace o ordini in volo.
  - Quei trade hanno un markout a 5 s favorevole al maker: +0,90 bps al print, IC [0,03; 1,71]; +0,96 al touch, IC [0,11; 1,78].
  - Nello stesso periodo i nostri fill hanno −1,38 bps.
  - È evidenza di selezione, non P&L, e il limite inferiore dell'IC è vicino a zero.
- **Non è dimostrato alcun edge.** Negli eventi in cui il nostro prezzo è stato raggiunto, a prescindere dal modello di fill, il
  markout a 5 s è negativo in tutti e quattro i mercati. È significativo su APR ed ETH, non su PAID e SMART, quindi H6 resta
  NOT_EVALUABLE secondo la regola preregistrata.

## 1. Metodo, input e deviazioni

Il protocollo [PROTOCOL.json](PROTOCOL.json) (SHA256 `16b5d6fb…f66c`) è stato scritto dopo aver letto il codice di matching e i
risultati aggregati già pubblicati di E3B-4 e INV-01. È stato scritto prima di calcolare qualunque classificazione, decomposizione,
opportunità o verdetto EXE-01. Usa solo le 16 run completate con seed 0, ognuna verificata con l'hash di SUMMARY, ORDERS e TRACE, e
il catalogo del venue (CATALOG.json verificato). Le run ETH TIMING_FAST e TIMING_SLOW erano terminate dopo il commit E3B-4 e non erano
mai state analizzate: qui servono solo alla dipendenza dal timing. La ripetizione deterministica ETH di E3B-4 resta PENDING e non è
stata ripetuta.

Costi misurati:

| Passo | Tempo |
|---|---|
| Diagnosi delle 16 run | circa 2 min complessivi |
| Strumento open-loop, APR | 2,5 min |
| Strumento open-loop, SMART | 3,8 min |
| Strumento open-loop, PAID | 13 min |
| Strumento open-loop, ETH | 32 min (soglia del protocollo: 45) |
| Nuovi replay della strategia | nessuno |

Deviazioni dichiarate:

1. **Prova su APR prima delle correzioni.** Durante lo sviluppo ho eseguito una prova su APR PRIMARY e ne ho visto le classi e la
   decomposizione prima di due correzioni tecniche della classificazione. Nessuna soglia o regola è cambiata.
   - Un ordine completato da un print precedente nello stesso millisecondo (sweep su più prezzi) non è più considerato attivo per i
     print successivi di quel millisecondo. Prima generava falsi THROUGH_NOT_FILLED.
   - L'inizio della sessione coincide con quello di E3B-4 (prima decisione della run).
2. **Robustezza aggiunta dopo aver visto i primi risultati.** Markout al touch prima del trade, scomposizione per causa dei buchi di
   ciclo di vita e limite statico degli incroci passivi. Sono riportati accanto alla decisione e non la cambiano.
3. **Esito misto di H3.** Il protocollo non definisce un verdetto quando i mercati sono in disaccordo. Riporto NOT_EVALUABLE con il
   dettaglio per mercato.
4. **Riferimento ambiguo nella riga 4 della tabella di decisione.** "Markout dal lato del touch" è implementato, come nel codice
   scritto prima dei risultati, al prezzo del print. Il riferimento al touch prima del trade dà lo stesso esito (§7).

## 2. Stage A — Audit del matching

L'audit completo, con il segno di ogni convenzione e 12 esempi minimi eseguibili, è in [MATCHING_AUDIT.md](MATCHING_AUDIT.md). Le
condizioni esatte sono queste:

- **Trade-through.** Un print strettamente oltre il prezzo di un nostro ordine attivo lo riempie al nostro prezzo, qualunque sia lo
  stato della coda. La quantità è al massimo quella del singolo print.
- **At-price con coda nota.** Un print esattamente al nostro prezzo riempie solo dopo aver consumato la coda davanti a noi.
- **Opportunità non modellata.** Se la coda è sconosciuta, il print al nostro prezzo viene registrato come opportunità e non produce
  fill.
- **Nessun fill.** Prezzo non raggiunto, coda non esaurita, print nel millisecondo dell'arrivo, ordine rifiutato all'arrivo, oppure top
  che incrocia l'ordine senza alcun print.

Lo strumento open-loop riesegue la PaperExchange non modificata con il catalogo e i tempi registrati di ogni PLACE e CANCEL, senza
agente né OMS. Funziona come verifica indipendente della traccia e come misura dello stato della coda:

| Mercato | Riproduzione (fill, opportunità, arrivi maker, ordini finali) | Coda nota / sconosciuta all'arrivo | Print al nostro prezzo: fill / coda davanti / coda sconosciuta |
|---|---|---|---|
| APR | identica | 515 / 5084 | 1 / 1 / 2 |
| PAID | identica | 1993 / 11658 | 0 / 0 / 2 |
| SMART | identica | 1165 / 10628 | 11 / 45 / 81 |
| ETH | identica | 2411 / 4407 | 52 / 48 / 124 |

Arriva con coda sconosciuta circa il 90% degli ordini su APR, PAID e SMART e il 65% su ETH. Le quote stanno dietro il touch, a
livelli che di rado ricevono un aggiornamento nel secondo precedente. Per costruzione quindi quasi solo il trade-through può riempire.
Quando la coda è nota e il print al nostro prezzo non basta:
- su SMART il rapporto mediano coda/print è 1,0: il print ha esaurito esattamente chi ci precedeva;
- su ETH è 38,8: davanti a noi c'erano decine di print di volume, e anche conoscendo la coda un fill at-price resterebbe raro.

## 3. Stage B — Qualità economica dei fill esistenti

Ogni fill è scomposto in modo esatto, verificato con aritmetica razionale contro la variazione di equity:

- **A**, vantaggio della quota all'arrivo: s·q·(mid all'arrivo − prezzo);
- **B**, selezione: movimento del mid tra arrivo e fill;
- **C**, movimento nei 5 s dopo il fill;
- **D**, rivalutazione successiva fino al mark finale.

A+B coincide con lo spread catturato di E3B-4, C+D con il movimento d'inventario. Valori in USDT, PRIMARY:

| Mercato | Fill (THROUGH / AT_PRICE) | A | B | C | D | P&L | Quota dei termini negativi B / C / D |
|---|---|---:|---:|---:|---:|---:|---|
| APR | 55 (54 / 1) | +11,60 | −5,45 | −10,73 | −20,85 | −25,44 | 15% / 29% / 56% |
| PAID | 42 (42 / 0) | +10,18 | −3,66 | −13,02 | −12,58 | −19,07 | 13% / 44% / 43% |
| SMART | 169 (158 / 11) | +0,65 | −0,29 | −1,88 | −2,43 | −3,95 | 6% / 41% / 53% |
| ETH | 1686 (1634 / 52) | +1,28 | −9,37 | −4,48 | −3,83 | −16,41 | 53% / 25% / 22% |

- **A, qualità della quota.** È positiva ovunque: all'arrivo le nostre quote erano dal lato giusto del mid. Su ETH vale 0,14 bps, ma
  il mezzo spread è 0,020 bps: le quote stanno da 1 a 3 tick dietro il touch.
- **B, selezione.** È negativa in tutti i mercati con IC sotto zero: APR −44,9 bps, PAID −39,6, SMART −3,2, ETH −1,03 [−1,12; −0,94].
  Il fill arriva dopo che il mercato si è mosso contro la quota. Su ETH il 92% del notional ha B < 0, su PAID il 48%, su SMART il 32%.
- **C, selezione avversa dopo il fill.** È negativa ovunque. Il markout a 5 s al nostro prezzo vale APR −37,8 bps, PAID −70,2 (IC che
  include zero), SMART −16,3 (IC che include zero), ETH −1,38 [−1,67; −1,14].
- **D, detenzione.** Domina APR, PAID e SMART: inventario comprato in mercati in discesa (−13,7%, −9,5% in E3B-4) e tenuto.

Sensibilità descrittive (TABLES §3):

- **Livello della scala.** Su APR ed ETH i livelli profondi vanno peggio (ETH: livello 1 −0,90 bps, 2 −2,34, 3 −3,07; APR: −178,
  −318, −424): un livello profondo viene raggiunto solo da movimenti ampi. Su PAID e SMART no, ma con pochi fill (9 e 20).
- **Lato.** I BID perdono e gli ASK guadagnano in APR, PAID ed ETH. È la firma della deriva d'inventario, non del matching.
- **Timing.** Tra le tre varianti T500, T1000 e T2000 non cambiano la quota THROUGH, il segno di A, B e C e il P&L di ETH (tra
  −1,44 e −1,80 bps; TABLES §7). Unica eccezione: SMART T2000, dove A e B cambiano segno (−0,70 e +0,56 bps).

Ogni fill con tutte le grandezze richieste è in `FILLS_CLASSIFIED.csv`: lato, trade nativo, classe, livello, tempi di decisione,
invio, arrivo ed esecuzione, età, prezzo, touch e mid all'arrivo, distanza dal touch, mid prima del fill, profondità del print,
rapporto d'inventario prima del fill, trend, terzile di volatilità, A/B/C/D, markout a 1/5/30 s.

## 4. Stage C — Opportunità non convertite in fill

Ogni trade nativo della sessione è classificato rispetto al nostro miglior ordine attivo sul lato colpito (`EVENTS.csv`, TABLES §4):

| Mercato | Trade | Fill THROUGH | Fill AT_PRICE | AT_PRICE coda sconosciuta | AT_PRICE coda davanti | Non raggiunti | Nessun ordine attivo |
|---|---:|---:|---:|---:|---:|---:|---:|
| APR | 847 | 54 | 1 | 2 | 1 | 415 | 374 |
| PAID | 718 | 40 | 0 | 2 | 0 | 388 | 288 |
| SMART | 3625 | 148 | 11 | 48 | 22 | 1403 | 1993 |
| ETH | 18294 | 1070 | 42 | 85 | 25 | 7226 | 9846 |

**Eventi al nostro prezzo esclusi dal modello** (coda sconosciuta o coda davanti):

- sono pochi in APR e PAID (3 e 2), 70 in SMART e 110 in ETH;
- su ETH sono migliori dei fill trade-through: +0,86 bps, IC [0,34; 1,44], appaiato per lato e blocco +1,17 su 36 celle;
- restano però negativi in media: gli eventi AT_PRICE su ETH valgono −0,50 bps, IC [−0,74; −0,24];
- su SMART la differenza non è significativa;
- se ogni evento escluso avesse avuto il markout medio dei trade-through, il limite statico sarebbe al massimo 0,43 USDT su ETH, il
  2,6% della perdita. Non è P&L e non attribuisce probabilità.

**Incroci passivi**: il top opposto raggiunge il nostro prezzo e non segue alcun fill prima della fine dell'ordine.

- Ordini interessati: 3 APR, 20 PAID, 275 SMART, 649 ETH.
- Markout a 5 s al nostro prezzo: −10,3 bps su SMART (IC [−16,9; −1,6]), −0,54 su ETH (IC [−0,72; −0,28]).
- Nel punto d'incrocio nessun top ricostruito è incrociato (bid < ask ovunque), quindi non sono artefatti del book.
- Un venue reale avrebbe eseguito almeno in parte questi ordini, a nostro svantaggio.
- Limite statico se fossero stati riempiti per intero: −0,28 / −3,03 / −16,97 / −3,15 USDT.

**Nessun ordine attivo**: cause, in ordine di priorità (TABLES §4).

- **Inventario e capitale.** Mancanza di base vendibile, o base sotto il minimo per tre livelli: ASK assente per questo motivo nel 47%
  (APR), 26% (PAID) e 61% (SMART) dei trade dal lato ASK. Su ETH 1542 trade.
- **Ciclo di vita.**
  - Cooldown dopo reject: ETH 3205 trade, SMART 186.
  - Replace con cancellazione prima del nuovo invio: ETH 1255, SMART 395, APR 148, PAID 153.
  - Ordini in volo: ETH 1140.
  - Reject maker: ETH 779.
  - Veto REJECT_BURST: ETH 604.
- **Guardia d'inventario proiettato.** ETH 674 trade.
- **Risk.** Il veto STALE_DEPTH è marginale qui: 2 trade.

Markout a 5 s al prezzo del print per i trade avvenuti in assenza di ordini (evidenza di selezione, non P&L):

| Mercato | Buchi di ciclo di vita, al print | Buchi di ciclo di vita, al touch | Altre assenze, al print |
|---|---|---|---|
| APR | −11,7 [−31,6; −2,8] | −9,5 [−23,5; 43,3] | −15,7 [−36,5; 17,0] |
| PAID | +4,6 [−2,4; 14,0] | +23,1 [10,6; 45,3] | +10,4 [−21,5; 50,1] |
| SMART | −17,3 [−34,5; 1,5] | −17,8 [−34,9; 0,8] | +24,0 [7,1; 48,3] |
| ETH | +0,90 [0,03; 1,71] | +0,96 [0,11; 1,78] | −0,64 [−1,63; 0,28] |

Su ETH la quota favorevole viene dal cooldown dopo un reject (+1,25 bps su 3205 trade, IC [−0,15; 2,24]) e dai reject maker
(+0,39 [0,04; 0,88]). Per
confronto, il maker medio al prezzo stampato su tutti i trade ETH vale −0,03 [−0,12; 0,09]. Su SMART il segno è opposto. Campioni
piccoli o IC larghi altrove: APR ha solo 3 blocchi di 300 s con fill.

## 5. Stage D — Break-even

Verifica indipendente: turnover e P&L ricalcolati da un ledger dei fill coincidono esattamente con E3B-4. ETH: 90 979,02 USDT,
−16,41 USDT, −1,80 bps.

| Mercato | Gap (bps del turnover) | A | B | C | D | Fee | Mezzo spread mediano | Gap ÷ mezzo spread |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| APR | 209,7 | +95,6 | −44,9 | −88,5 | −171,9 | 0 | 45,7 | 4,6 |
| PAID | 206,4 | +110,2 | −39,6 | −140,9 | −136,2 | 0 | 33,9 | 6,1 |
| SMART | 42,3 | +7,0 | −3,2 | −20,1 | −26,0 | 0 | 18,0 | 2,4 |
| ETH | 1,80 | +0,14 | −1,03 | −0,49 | −0,42 | 0 | 0,020 | 90,2 |

Lettura per livello di evidenza:

1. **Aritmetica statica sulla traccia fissa.**
   - ETH: A vale già 0,14 bps, sette volte il mezzo spread, perché le quote stanno dietro il touch. Anche raddoppiandolo, a parità
     di B, C e D, il gap resterebbe 1,66 bps.
   - Con fee maker 10 bps (FEE_STRESS) il gap ETH sale a 12,3 bps. Fee e rebate dominano qualunque altra leva.
   - APR e PAID: il gap è da 4 a 6 mezzi spread, quasi tutto C+D.
2. **Assunzioni di modello che potrebbero cambiare la traccia.**
   - Coda sconosciuta: il suo peso statico è ≤ 3,5% del P&L in ogni mercato.
   - Incroci passivi omessi: peso statico da 0,01 volte il P&L (APR) a 4,3 volte (SMART), di segno avverso.
   - Quantità limitata al singolo print: aggiungerebbe fill dello stesso tipo, avversi.
3. **Controfattuali causali che richiedono un nuovo replay.** Qualunque cambio dei fill modifica inventario, ordini, Risk e fill
   futuri. I numeri sopra non sono P&L alternativi.
4. **Meccanismi che richiedono esecuzione reale.** Posizione reale in coda, impatto dei nostri ordini sui mercati sottili, istante
   reale di un incrocio.

Vincoli di capitale e inventario: con zero base iniziale l'ASK manca per costruzione all'inizio. Su ETH il notional minimo lascia il
lato ASK scoperto per 1520 trade. Non è un costo diretto, ma riduce il riciclo dell'inventario.

## 6. Stage E — Sensibilità senza probabilità inventate

Le dimensioni preregistrate (classe, coda, età, distanza dal touch, lato, trend, volatilità, timing) sono calcolate solo sulle
tracce esistenti (TABLES §3 e §7). Non è assegnata nessuna probabilità di fill, e nessun evento non riempito riceve P&L. Separare
davvero il peso dei fill at-price richiederebbe un replay stateful: un fill in più cambia inventario, Risk e ordini successivi.
Questo replay non è stato eseguito, perché anche il limite statico più favorevole (0,43 USDT su ETH) è troppo piccolo per cambiare il
quadro e il segno medio degli eventi at-price è negativo.

## 7. Stage F — Ipotesi H1–H6

Il verdetto è l'applicazione meccanica delle regole del protocollo ([evaluate.py](evaluate.py)).

**H1 — Accumulo di inventario: SUPPORTED** (tramite APR).

| Voce | Contenuto |
|---|---|
| A favore | APR: notional BID 1007,8 contro ASK 205,3; C+D = −31,6 USDT su un P&L di −25,4. INV-01 mostra che lo skew simmetrico peggiora |
| Contro | PAID non soddisfa il criterio (BID 1,88 volte ASK); SMART ricicla |
| Dimostrato | Su questa sessione la politica accumula base in un mercato in discesa senza un freno economico |
| Non osservabile | Se succede in regimi non in discesa |
| Falsificazione | Controllo dell'accumulo preregistrato su sessioni nuove: la perdita deve scendere senza il pattern d'accumulo |

**H2 — Asimmetria del portafoglio iniziale: SUPPORTED.**

| Voce | Contenuto |
|---|---|
| A favore | Primo fill BID in APR, PAID e SMART; ASK assente per mancanza di base nel 47% / 26% / 61% dei trade lato ASK |
| Contro | ETH ricicla nonostante lo stesso avvio |
| Dimostrato | L'avvio a zero base toglie al lato ASK una quota ampia di opportunità |
| Non osservabile | Effetto sul P&L di un avvio bilanciato |
| Falsificazione | Stessa sessione con capitale iniziale bilanciato, tutto il resto congelato |

**H3 — Posizionamento delle quote: NOT_EVALUABLE** (esito misto).

| Voce | Contenuto |
|---|---|
| A favore | B è negativo con IC sotto zero in tutti e quattro i mercati; i livelli profondi vanno peggio |
| Contro | Solo il 48% (PAID) e il 32% (SMART) del notional ha B < 0, sotto la soglia del 60% |
| Dimostrato | I fill arrivano dopo movimenti avversi |
| Non osservabile | La quota di questa selezione dovuta alla posizione della scala rispetto al meccanismo di riempimento |
| Falsificazione | B per livello e AT_PRICE contro THROUGH su sessioni indipendenti |

**H4 — Ciclo di vita degli ordini: SUPPORTED.**

| Voce | Contenuto |
|---|---|
| A favore | ETH: il 31% dei trade cade in buchi di ciclo di vita (soglia 10%), con markout del maker positivo; 1140 reject maker su 7958 invii |
| Contro | APR 5,8%, PAID 5,6%, SMART 7,7%; su SMART il segno dei buchi è negativo |
| Dimostrato | Presenza persa per motivi di ciclo di vita, misurata senza ipotesi sui fill |
| Non osservabile | Se, presenti, avremmo ottenuto quei fill e a che prezzo |
| Falsificazione | Replay con meno buchi di ciclo di vita (vedi §10) |

**H5 — Selezione del modello di esecuzione: SUPPORTED, in due direzioni.**

| Voce | Contenuto |
|---|---|
| A favore | Quota THROUGH tra 93% e 100%. ETH: eventi at-price esclusi migliori di +0,86 bps (modello pessimista). SMART ed ETH: incroci senza print avversi e frequenti (modello ottimista) |
| Contro | Il lato pessimista pesa ≤ 3,5% del P&L; i segni medi degli eventi esclusi restano negativi |
| Dimostrato | Il modello seleziona e la selezione ha due segni |
| Non osservabile | La coda reale e l'istante reale di esecuzione |
| Falsificazione | Esecuzioni maker reali al touch, oppure un feed con dati per singolo ordine |

**H6 — Nessun edge sufficiente: NOT_EVALUABLE.**

| Voce | Contenuto |
|---|---|
| A favore | Markout a 5 s al nostro prezzo su tutti gli eventi raggiunti: APR −42,8 [−53,3; −16,0], ETH −1,39 [−1,80; −1,09]. Anche i soli eventi at-price di ETH sono negativi; il maker medio di ETH è a −0,03 |
| Contro | PAID −69,5 [−170,5; 29,4] e SMART −16,2 [−33,1; 0,8]: IC che includono zero |
| Dimostrato | Nessun segnale di edge |
| Non osservabile | L'assenza di edge fuori da questa sessione e da questo regime |
| Falsificazione | Un markout positivo e valutabile degli eventi raggiunti su sessioni indipendenti |

## 8. Validazione e confini software

- **Invarianti.** Le 9 invarianti del protocollo sono PASS in tutte le 16 run (TABLES §1).
  - Input con hash corretti; fill della traccia uguali alle risposte Paper.
  - Ogni fill corrisponde al trade nativo; prezzo del fill uguale a quello dell'ordine; ordine attivo all'istante del fill.
  - Somma dei fill per trade non superiore al print; opportunità a coda sconosciuta coerenti.
  - Identità A+B+C+D esatta; ledger uguale ad Accounting; turnover e P&L uguali a E3B-4.
  - Sono invarianti software e contabili: non dicono nulla sulla redditività reale.
- **Determinismo.** La diagnosi rilanciata con `PYTHONHASHSEED=12345` produce 40 file su 40 identici byte per byte ([results/DETERMINISM.json](results/DETERMINISM.json)).
- **Test.** 22 test in [test_exe01.py](test_exe01.py), tutti verdi. Sono 12 esempi minimi del matching attuale e 10 test di
  classificazioni e calcoli. La suite completa non è stata eseguita: nessun codice di produzione è cambiato.
- **Confini.** Nessun file fuori da questo pacchetto è stato modificato. Lo strumento open-loop usa solo API pubbliche di
  PaperExchange (`submit_place`, `submit_cancel`, `advance_to` con `on_event`, `get_order`, snapshot).

## 9. Risposte alle domande A–G

**A. Quanta parte dell'economia negativa dipende dalla convenzione trade-through?**

- Quasi tutto il P&L passa da fill trade-through: APR −25,9 su −25,4; PAID 100%; SMART −4,0 su −4,0; ETH −13,0 su −16,4.
- La convenzione però non è la parte fragile del modello. Un print oltre il nostro prezzo implica, con priorità di prezzo, che saremmo
  stati eseguiti prima. Il modello sbaglia semmai per difetto sulla quantità e per ritardo nell'istante.
- La parte che dipende davvero da assunzioni discutibili è piccola dal lato pessimista (≤ 3,5% del P&L in limite statico). Dal lato
  ottimista è comparabile o superiore alla perdita (incroci passivi).
- Conclusione: le perdite misurate non sono un artefatto pessimista del trade-through. Se il modello sbaglia, più probabilmente
  sottostima le perdite.

**B. Il modello omette opportunità potenzialmente favorevoli? Si possono quantificare senza inventare fill?**

- Sì, le omette: 3 / 2 / 70 / 110 eventi al nostro prezzo con coda sconosciuta o davanti.
- Si possono quantificare come evidenza di selezione: su ETH sono migliori dei fill trade-through (+0,86 bps, IC sopra zero) ma non
  favorevoli in assoluto (−0,50 bps).
- Il peso statico è ≤ 0,43 USDT. Su questa sessione l'omissione è economicamente irrilevante.

**C. Si può distinguere la selezione avversa della politica dagli artefatti del matching?**

- In parte. Gli indicatori che non dipendono dal modello di fill indicano una selezione avversa della politica stessa:
  - presenza misurata senza ipotesi di fill;
  - markout di tutti gli eventi raggiunti;
  - il maker medio di ETH a −0,03 bps contro i nostri eventi raggiunti a −1,39.
- La politica si espone a essere attraversata: ordini a 1–3 tick su ETH, scala profonda altrove, ordini vecchi che restano in book
  durante i movimenti.
- La grandezza esatta dipende dal modello: quantità dei trade-through, incroci omessi, istante.

**D. Quali perdite d'inventario sono deriva di mercato e quali selezione?**

- La selezione prima del fill (B) pesa per il 15% / 13% / 6% / 53% dei termini negativi.
- Movimento dopo il fill e detenzione (C+D) pesano per l'85% / 87% / 94% / 47%.
- APR, PAID e SMART sono soprattutto deriva d'inventario in mercati in discesa. ETH è soprattutto selezione.

**E. Cosa resta inefficiente anche riconoscendo l'incertezza del modello?**

- **Ciclo di vita.** Replace con cancellazione prima del nuovo invio (lato scoperto circa 1 s a ogni replace), cooldown di 5 s dopo
  ogni reject, 1140 reject maker su ETH (14% degli invii), 31% dei trade ETH persi per questi motivi.
- **Accumulo.** Accumulo di base senza freno economico (APR) e asimmetria d'avvio che toglie l'ASK.
- **Livelli profondi.** Peggiori del primo su APR ed ETH.
- **ETH.** La politica non può guadagnare con lo spread (mezzo spread 0,020 bps) e paga la selezione per circa 1 bps per unità di
  turnover.

**F. INV-02 è giustificato come prossimo esperimento, o la validazione dell'esecuzione ha priorità?**

- Nessuno dei due viene per primo secondo la tabella preregistrata.
- La validazione dell'esecuzione non è prioritaria perché l'omissione pessimista è troppo piccola per cambiare il segno (riga 2 non
  soddisfatta).
- INV-02 (riga 5) viene dopo il ciclo di vita (riga 4). L'accumulo è reale (H1, H2), ma un esperimento d'inventario sulla stessa
  sessione in discesa rischia di adattarsi a quel regime. Inoltre lo skew simmetrico ha già peggiorato i risultati (INV-01).

**G. Qual è l'esperimento meno costoso capace di ridurre la maggiore incertezza rimasta?**

- Un replay chiuso preregistrato, a variabile singola, sul ciclo di vita, con la stessa pipeline E3B-4 (§10).
- Costo: circa 10 minuti per APR, PAID e SMART e circa un'ora per ETH, nessun dato nuovo, rischio nullo (offline).
- Verifica se ridurre i buchi di ciclo di vita trasforma la selezione favorevole osservata in fill migliori, oppure aggiunge solo fill
  trade-through avversi.

## 10. Raccomandazione

**`PRIORITIZE_ORDER_LIFECYCLE_EXPERIMENT`**

Perché è il passo con il miglior rapporto tra informazione e costo:

- **È l'unico meccanismo controllato dalla politica che mostra un segnale di selezione favorevole valutabile.** Su ETH +0,90 bps,
  robusto al riferimento (+0,96 al touch). Tutti gli altri segnali sono negativi o non valutabili.
- **È il più grande dei meccanismi misurati senza ipotesi di fill.** Il 31% dei trade di ETH, contro il ≤ 3,5% del P&L che pesa
  l'omissione pessimista del matching.
- **Costa poco.** Nessun dato nuovo, nessuna modifica al matching, un solo parametro, durata nota (circa un'ora per ETH).
- **Ha un esito falsificabile e utile in entrambi i casi.** Se meno buchi non migliorano B e C nel ciclo chiuso, H4 perde rilevanza
  economica e resta la verifica su dati indipendenti, perché H6 è NOT_EVALUABLE.

Cosa richiede, e cosa non va fatto adesso:

- **Va autorizzato separatamente.** `reject_cooldown_ms` esiste in `build_oms_plan`
  ([oms_engine.py:61](../../oms/oms_files/oms_engine.py)) ma nessun chiamante lo propaga. Anche il replace con piazzamento prima della
  cancellazione è comportamento OMS. Entrambi richiedono una modifica minima di produzione, con default invariato e test, e un
  protocollo preregistrato derivato da E3B-4 con una sola differenza dichiarata.
- **Non va fatto in EXE-01**, e qui non è stato fatto.

Limiti della raccomandazione:

- Il limite inferiore che fa scattare la riga 4 è 0,03 bps, vicino a zero.
- Su SMART il segno è opposto.
- L'evidenza è di selezione e su una sola sessione.
- Più presenza in book può aggiungere anche fill avversi e incroci omessi, quindi l'esperimento deve riportare entrambi.

Nessuna conclusione autorizza il trading reale.

## 11. Limiti

- **Una sola acquisizione.** Due ore, quattro mercati, tre dei quali in discesa. Nessun risultato è replicato su campioni
  indipendenti.
- **Timing fittizio.** Il clock del venue è una finzione dichiarata. I risultati qualitativi reggono su tre varianti, ma l'istante
  reale di arrivo e di incrocio non è osservabile.
- **IC fragili.** APR concentra i fill in 3 blocchi di 300 s; PAID ha 42 fill.
- **Book proxy.** Il book è una ricostruzione dalle pubblicazioni del depth stream. Coda reale, ordini nascosti e impatto dei nostri
  ordini non sono osservabili.
- **Limiti statici.** Sono limiti superiori di grandezza, non P&L alternativi.
