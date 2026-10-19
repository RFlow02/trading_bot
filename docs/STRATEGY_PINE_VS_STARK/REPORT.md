# Strategia: Pine KAMA-grid contro Quote Engine STARK su Hyperliquid Spot

Data: 2026-10-19. Branch `feat/hyperliquid-spot-foundation`.

- **Dataset:** pubblico Hyperliquid, scaricato con autorizzazione dell'utente (nessun account, nessun ordine). Sono
  29 coppie USDC con più di 20.000 $ di volume giornaliero; per ogni coppia le ultime 5.000 candele a 1m, 5m e 15m e
  uno snapshot L2.
- **Dove sono i dati:** `stark_evidence/hyperliquid_public_20261019` (manifest SHA-256), fuori dal repository.
- **Codice:** `research/research_files/grid_strategy_lab.py` e `grid_strategy_analysis.py`.
- **Risultati completi:** `stark_evidence/hyperliquid_public_20261019_strategy_lab.json`.

## Domanda

La tua Pine (bande attorno a `min(KAMA20, KAMA75)` sul timeframe 15m di riferimento, spaziatura 1%, 10 livelli,
inventario distribuito sulle bande) "cavalca il rumore" su Hyperliquid? E il Quote Engine attuale di STARK?

## Candidati e regole

I candidati sono stati fissati prima di analizzare il dataset completo; i commit lo dimostrano.

| ID | Cosa simula |
|---|---|
| S0 | Il vero `generate_quotes` di STARK con la configurazione ER05-E1 (3 livelli, k=2, step=2, 300 per lato), su BBO = chiusura precedente ± metà spread L2 della coppia |
| S1 | Lo stesso Quote Engine con livelli a 1%, 2% e 3% dal mid: cambia solo la spaziatura |
| P0 | La Pine come la calcola TradingView: livelli dalla chiusura della stessa barra (look-ahead), fill al tocco, nessuna fee |
| P1 | La Pine corretta: livelli dalla barra precedente, fill solo se il prezzo attraversa il livello, fee maker 4 bp, ordini solo passivi, minimo 10 USDC, ordini decisi all'apertura della barra |
| P2 | P1 con l'opzione ATR della Pine |
| U1 | La tua pratica manuale come l'hai descritta: ordini sempre attivi su tutte le bande, quote/10 per banda bid e coin/10 per banda ask. Aggiunta dopo la tua spiegazione e dopo aver visto un campione parziale: definizione tua, parametri Pine, nessuna ottimizzazione |
| H1 | Ibrido: scala di bid della Pine, ma ogni lotto comprato ha il proprio take profit +1% dal suo prezzo d'ingresso |

Due correzioni dichiarate, fatte prima dei risultati completi:

- **Ordini decisi all'apertura della barra.** La prima versione permetteva in P1 e H1 un riacquisto nella stessa barra
  dopo una vendita. Questo presuppone che il massimo arrivi prima del minimo, cosa che all'apertura non si sa.
- **Coppie senza scambi.** Una coppia senza scambi nella finestra mandava in errore S0; ora risulta semplicemente
  senza trade.

Ogni candidato riparte da capitale fresco (1.000) all'inizio di ciascuna metà: in-sample e poi holdout successivo.

- 5m: circa 8,3 giorni per metà.
- 15m: circa 25,6 giorni per metà.
- 1m: circa 1,3 giorni per metà.

## La metrica che conta: alpha a parità di esposizione

Le griglie long-only tengono una parte del capitale in coin, quindi seguono in parte il mercato. In questo periodo il
coin mediano è sceso (holdout 5m −8,3%, 15m −10,3%), e perdere meno del buy & hold non prova niente. La metrica è:

`alpha = rendimento − esposizione_media × rendimento_del_coin`

Misura quanto la griglia guadagna comprando i cali e vendendo i rimbalzi rispetto a tenere passivamente la stessa
esposizione. È esattamente "cavalcare il rumore".

Una prima versione usava invece un P&L coperto barra per barra. Era sbagliata per questo scopo: elimina proprio il
guadagno di timing. Resta nei dati come `hedged_pnl_pct`, che misura solo l'esecuzione rispetto alla chiusura.

## Risultati (mediane su 29 coppie; "pos" = coppie con alpha > 0; p = sign test)

Il sign test conta quante coppie hanno alpha positivo. Le coppie però si muovono insieme col mercato, quindi non sono
indipendenti: i p-value sono ottimisti.

Alpha mediano (%):

| | S0 STARK | S1 STARK 1% | P0 Pine TV | P1 Pine corretta | P2 ATR | U1 bande | H1 ibrido |
|---|---|---|---|---|---|---|---|
| 5m in-sample | −26,15 (0/29) | −0,13 | 0,00 | −0,17 (7/29) | −4,13 | −1,27 | 0,09 (16/29) |
| 5m holdout | −44,58 (0/29) | −0,06 | 0,36 | 0,29 (16/29) | −6,57 | 0,00 | **0,48 (22/29, p 0,008)** |
| 15m in-sample | −65,64 (0/29) | 0,37 | 3,21 | **1,42 (21/29, p 0,024)** | −3,88 | 0,78 | 1,12 (18/29) |
| 15m holdout | −53,72 (0/29) | −0,87 | 2,91 | 0,57 (16/29) | −2,22 | 0,33 | 0,15 (17/29) |
| 1m in-sample | −5,26 | 0,00 | 0,33 | 0,34 (19/29) | −1,96 | 0,57 | 0,18 (19/29) |
| 1m holdout | −8,76 | 0,00 | 0,14 | 0,17 (20/29) | −3,74 | 0,15 | 0,11 (19/29) |

Esposizione al prezzo, capitale impegnato e drawdown (mediane):

| | P1 | U1 | H1 |
|---|---|---|---|
| Esposizione media al prezzo (5m / 15m / 1m) | 0,29–0,41 | 0,17–0,42 | **0,04–0,23** |
| Esposizione a fine finestra (holdout) | 0,20–0,36 | 0,17–0,27 | **0,00–0,19** |
| Capitale impegnato (inventario + bid finanziati a riposo) | 1,00 | 0,99–1,00 | 0,98–1,00 |
| Drawdown mediano holdout (5m / 15m) | 5,9% / 12,4% | 7,8% / 14,6% | **3,0% / 7,4%** |

## Cosa dicono i dati

1. **Lo STARK attuale (S0) su Hyperliquid perde, e non solo per le fee.** L'alpha è positivo in 0 coppie su 29 in
   ogni finestra a 5m e 15m.
   - Ragione strutturale, valida a prescindere dal modello: con `k=2` un giro bid+ask cattura al massimo circa 2
     spread (2–6 bp con spread di 1–3 bp), contro 8 bp di fee maker.
   - Ragione dimostrata anche con fee zero (alpha holdout −23,6% a 5m e −34,5% a 15m): livelli a 1–3 spread dal mid
     si riempiono dal lato contro cui il prezzo si muove a ogni barra. È adverse selection.
   - Il modello a barre è il più debole proprio per S0, perché non vede la cattura di spread dentro la barra: i
     livelli assoluti di S0 non vanno presi alla lettera, il segno sì.
   - Basta cambiare la spaziatura (S1) per recuperare +29/+67 punti (p < 1e-7).
   - È il miglioramento più grande e più solido trovato, ma S1 ha comunque alpha circa zero: non raccoglie rumore,
     smette solo di perderlo in fee.
2. **La tua logica Pine raccoglie davvero un po' di rumore, ma poco.** P1 ha alpha mediano tra +0,17% e +1,42% in 5
   finestre su 6, positivo in 16–21 coppie su 29. È significativo solo a 15m in-sample, e ogni finestra dura pochi
   giorni o settimane.
3. **TradingView sovrastima.** P0 meno P1 vale da +0,02 a +1,67 punti di alpha: look-ahead, fill al tocco e niente
   fee. A 15m la differenza è sistematica (p 0,002).
4. **L'opzione ATR(3) è dannosa ovunque.** La spaziatura diventa troppo stretta rispetto alla fee: è lo stesso errore
   di S0.
5. **H1 raccoglie circa lo stesso rumore della Pine con meno della metà dell'esposizione al prezzo e del drawdown.**
   La differenza di alpha tra H1 e P1 non è significativa (mediana tra −0,5 e +0,95 punti). È l'unico candidato con
   alpha positivo nella maggioranza delle coppie in tutte e sei le finestre.
   - **Correzione rispetto alla prima versione di questo report:** H1 *non* usa meno capitale. Inventario più bid
     finanziati a riposo impegnano circa il 100% del capitale, come in P1 e U1.
   - Il vantaggio di H1 è di rischio di prezzo (meno coin tenuto, drawdown più basso), non di capitale libero o di
     rendimento atteso.
6. **La pratica a bande U1 è un po' peggiore della Pine a contatori** a 5m e simile negli altri casi.
7. **Le soglie dello screener (+10% in 72 h, 10–30 cicli) non si trasferiscono.** Selezionano 0–1 coppie: erano
   tarate su microcap MEXC molto rumorose. Sulle coppie liquide di Hyperliquid vanno ricalibrate su dati nuovi, non
   su questi.

### Diagnostica senza fee

Ho rilanciato con fee maker 0 (livelli fee alti o rebate); risultati in
`stark_evidence/hyperliquid_public_20261019_strategy_lab_fee0.json`. Per le griglie all'1% l'alpha mediano holdout
sale di pochi decimi:

| Candidato | 5m (fee 4 bp → 0) | 15m (fee 4 bp → 0) | 1m (fee 4 bp → 0) |
|---|---|---|---|
| P1 | 0,29 → 0,31 | 0,57 → 0,68 | 0,17 → 0,20 |
| H1 | 0,48 → 0,53 | 0,15 → 0,21 | 0,11 → 0,15 |

Quindi la fee non è il collo di bottiglia a questa spaziatura. Per S0 la fee pesa circa metà della perdita a 5m;
il resto è adverse selection.

## Verifica avversariale di H1 (seconda iterazione)

Tre categorie, tenute separate.

**Errori dimostrati, corretti:**
- *Riacquisto nella stessa barra* (prima iterazione): un livello venduto poteva essere ricomprato nella stessa barra.
  Corretto prima dei risultati completi.
- *Finanziamento retroattivo* (latente): H1 e P1 finanziavano un bid con il saldo letto *dopo* le vendite della stessa
  barra.
  - Misurato con un `Book` strumentato su circa 430.000 barre: **0 occorrenze**. Con lotto = capitale/10 e la regola
    di occupazione, il saldo di apertura non scende mai sotto un lotto.
  - Ora ogni candidato finanzia i bid solo col saldo di apertura, prima il livello più vicino al prezzo.
  - Un test con lotto vincolante (400 su 1.000) lo verifica.
  - Le 5.030 metriche già pubblicate sono rimaste identiche (una sola differenza, alla 14ª cifra).

**Assunzioni ottimistiche, uguali per tutti i candidati:**
- fill completo appena il prezzo attraversa il livello: nessun fill parziale, nessuna coda;
- vendita al take profit esatto;
- nessuna adverse selection dentro la barra oltre all'ordine conservativo (vendite solo da inventario di apertura);
- universo scelto col volume a fine periodo (leggero look-ahead di selezione);
- fee tier 0.

**Sensibilità ai fill parziali** (fill solo se la barra attraversa il livello di 5 o 20 bp; alpha mediano holdout):

| Attraversamento | P1 5m / 15m / 1m | H1 5m / 15m / 1m | S1 5m / 15m |
|---|---|---|---|
| 0 bp | 0,29 / 0,57 / 0,17 | 0,48 (22/29) / 0,15 / 0,11 | −0,06 / −0,87 |
| 5 bp | 0,30 / 0,57 / 0,17 | 0,47 (22/29) / 0,64 / 0,11 | −0,06 / −0,84 |
| 20 bp | 0,40 / 0,00 / 0,13 | 0,27 (22/29) / 0,08 / 0,15 | 0,00 / −0,22 |

Con 20 bp l'alpha a 15m si azzera per P1 e quasi per H1. A 5m H1 resta positivo in 22 coppie su 29 (p 0,008).
Il vantaggio è piccolo e sensibile al modello di fill.

**Caratteristiche deliberate, non errori:**
- solo long su spot;
- un lotto non viene mai venduto sotto il proprio take profit, quindi può restare inventario residuo (esposizione
  finale mediana fino a 0,19);
- ancora sul minimo delle due KAMA (sbilanciata verso acquisti più bassi);
- lotto fisso pari a capitale/10.

## Limiti

- **Modello a barre ottimistico per tutti i candidati:**
  - fill completo appena il prezzo attraversa il livello;
  - nessuna coda;
  - nessuna adverse selection dentro la barra oltre alle regole d'ordine.

  I confronti relativi sono il punto; i livelli assoluti no.
- **Periodo:** un solo periodo (circa 2 mesi a 15m), prevalentemente in calo. Nessun regime rialzista lungo in
  holdout.
- **Fee:** tier 0 di Hyperliquid (4 bp maker). Tier o rebate diversi cambiano soprattutto i candidati stretti.
- **Freschezza dei dati:** Hyperliquid pubblica `l2Book` al massimo ogni 0,5 s, mentre i limiti di freschezza del
  Risk di riferimento sono di 100 ms (tarati su MEXC). Un profilo Hyperliquid dal vivo richiede limiti misurati sulla
  cadenza reale, ad esempio col canale `bbo` per blocco. È una decisione aperta, non da prendere allentando i limiti
  in silenzio.
- **Universo:** 29 coppie per volume, correlate tra loro; le statistiche per coppia non sono indipendenti.

## Cosa entra nel codice (opt-in, nessun runner lo usa di default)

- **`quote_engine/quote_files/anchored_grid.py`:** la policy H1 in forma di produzione, pura e senza stato come il
  Quote Engine. L'ancora e i lotti aperti arrivano come input. Un test dimostra che un loop guidato da questa policy
  riproduce esattamente, bit per bit, la simulazione H1 valutata qui. I take profit sono fissi per lotto, quindi gli
  ask non si muovono a ogni tick: churn basso, tema Q10/O08 degli audit.
- **`market_data/market_files/pine_kama.py`:** l'ancora `min(KAMA veloce, KAMA lenta)` della tua Pine, calcolata
  solo da candele chiuse. Il laboratorio usa la stessa funzione, e il risultato dell'analisi è identico byte per byte
  prima e dopo lo spostamento.

## Prossimo passo empirico consigliato

L'edge stimato è piccolo e il modello a barre non vede la coda. Prima di qualsiasi capitale reale servono:

1. Una registrazione pubblica del book L2 e dei trade di Hyperliquid su 2–3 coppie per qualche giorno, per misurare
   la probabilità reale di fill a 1% di distanza e l'adverse selection dopo i fill.
2. Uno shadow/paper di H1 e P1 sugli stessi dati, con fill basati sui trade reali, non sulle candele.
3. Solo se l'alpha resta positivo fuori campione, il gateway live. Il gateway richiede decisioni tue su account,
   signer e revoca (vedi `docs/HYPERLIQUID_SPOT_FOUNDATION/README.md`).
