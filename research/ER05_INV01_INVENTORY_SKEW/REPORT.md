# STARK — ER05-INV-01: esperimento controllato sullo skew d'inventario

**Esito preregistrato: `NOT_PROMISING`.**

- **Risultato.** Lo skew esistente a 0,30 non riduce l'accumulo. Peggiora esposizione, drawdown e P&L in entrambi i
  mercati primari, APR e PAID, e lievemente nel secondario SMART.
- **Meccanismo.** Con base iniziale zero e target 0,5, lo skew porta il primo BID più vicino al touch per quasi tutta
  la sessione: si compra di più e prima, in mercati che scendono. Lo stesso skew fa ciò per cui è pensato solo quando
  l'inventario supera il target (ASK più vicine, più vendite, più riciclo). Quella fase però è breve in APR e assente
  in PAID e SMART.
- **Diagnosi.** Lo skew attuale è un meccanismo di riequilibrio verso il 50% di base, non un freno all'accumulo.
  L'ipotesi iniziale confondeva "accumulo" con "deviazione dal target".

Esperimento esplorativo, a variabile singola, in-sample, su una sola acquisizione di 2 ore: nessuna significatività
statistica, nessuna implicazione per la redditività reale o per l'operatività.

Base `78b2e8c0`. Protocollo [PROTOCOL.json](PROTOCOL.json), SHA256
`23868d81dbd96b6acf1e6bebc13c20c385e64c45422f7767504e6f80ed45c36d`, congelato prima di qualsiasi esito
([PREREGISTRATION.json](PREREGISTRATION.json)).
- **Derivazione.** È derivato dal protocollo E3B-4 (`f84c827d…`); l'unica differenza d'esecuzione dichiarata e
  verificata dal runner è `policy.inventory.k_skew_strength` 0,0 → 0,30.
- **Baseline.** Le run E3B-4 PRIMARY, riusate senza rieseguirle e verificate per hash.

## 1. Quattro livelli da tenere distinti

| Livello | Esito |
|---|---|
| Correttezza dell'implementazione | PASS: skew 0 riproduce esattamente 8 decisioni E3B-4 registrate; skew 0,30 segue le formule esistenti; tick, minimi, limite di rapporto, guardia e funding invariati; audit indipendenti PASS su tutte le 6 run; decomposizione esatta; determinismo APR/PAID PASS |
| Miglioramento comportamentale | NO: esposizione media più alta in tutti i mercati, più decisioni vicino al massimo in APR; il riequilibrio migliora solo nella fase di eccesso di APR |
| Miglioramento economico | NO: P&L, drawdown e P&L per notional peggiori in APR e PAID; quasi invariati in SMART |
| Validità reale | NOT_EVALUABLE: stessi limiti di E3B-4 (matching trade-through, clock e latenze di scenario, una sessione, nessuna esecuzione reale) |

## 2. Implementazione

- **Nessun owner produttivo modificato.** La configurazione viene dal protocollo: `InventoryConfig(k_skew_strength=0.3)`
  arriva al Quote Engine esistente tramite il percorso causale E3B-4 invariato.
- **Unica modifica al codice: il runner E3B-4.** Accetta `--parent-protocol`, con cui un protocollo derivato riusa il
  catalogo venue del padre.
  - Il riuso è ammesso solo se il protocollo nomina il padre per SHA256 e se ogni differenza nelle sezioni d'esecuzione
    (dati, sessione, timing, fee, cap, policy) coincide con quella dichiarata.
  - Durante lo sviluppo il controllo ha intercettato una differenza non dichiarata, la descrizione testuale della
    policy, che ho poi ripristinata.
  - Senza protocollo derivato il comportamento è byte-identico: riproduzione E3B-4 rieseguita, riepilogo, ordini e
    traccia identici.
- **Test** ([test_skew.py](test_skew.py): 8 test + 42 subtest).
  - Skew 0 riproduce le quote registrate.
  - Skew 0,30 segue le formule.
  - Con base zero il BID è più aggressivo ma mai dentro lo spread, e non esistono ASK.
  - Con base alta il BID si allontana e l'ASK si avvicina.
  - Griglia del tick, notional minimo e rapporto massimo (0,9 disattiva i BID) restano rispettati.
  - Nel closed loop guardato funding e guardia restano attivi.
  - Binding del protocollo derivato e regole di decisione.

**Geometria esistente.** Distanza del livello = semispread × (k + step·(livello − 1)).
- **Fattore di skew.** Vale (rapporto − 0,5)/0,5 sotto il target e (rapporto − 0,5)/0,5 sopra.
- **Formule.** bid_k = 2·(1 + 0,3·skew), ask_k = 2·(1 − 0,3·skew).
- **Base zero (skew −1).** BID a k = 1,4, cioè a 0,7 spread dal mid anziché 1; ASK a 2,6.
- **Rapporto 0,9 (skew +0,8).** BID a 2,48, ASK a 1,52.

## 3. Risultati appaiati (fee maker 0, timing T1000, intera sessione)

| | APR baseline | APR skew | PAID baseline | PAID skew | SMART baseline | SMART skew |
|---|---:|---:|---:|---:|---:|---:|
| P&L totale | −25,44 | **−46,19** | −19,07 | **−25,77** | −3,95 | −4,17 |
| Max drawdown | 59,09 | 75,14 | 21,86 | 29,58 | 6,64 | 7,11 |
| Esposizione media a mid | 35,0 | 44,6 | 189,8 | 240,9 | 181,3 | 192,3 |
| Esposizione residua a mid | 777,1 | 758,0 | 263,3 | 372,5 | 352,3 | 373,1 |
| Decisioni con rapporto ≥ 0,85 | 89 | 144 | 0 | 0 | 0 | 0 |
| Fill BUY / SELL | 46 / 9 | 62 / 19 | 25 / 17 | 34 / 15 | 102 / 67 | 116 / 72 |
| Notional scambiato | 1 213 | 1 621 | 924 | 911 | 934 | 979 |
| P&L per notional (bps) | −210 | −285 | −206 | −283 | −42,3 | −42,6 |
| Spread catturato (USDT) | +6,15 | +7,57 | +6,53 | +5,37 | +0,36 | +0,38 |
| Movimento inventario (USDT) | −31,58 | −53,76 | −25,60 | −31,14 | −4,31 | −4,55 |
| Markout 5 s (bps, media) | −37,8 | −40,1 | −70,2 | −81,9 | −16,3 | −16,0 |
| Markout 30 s (bps, media) | +14,0 | −11,5 | −99,8 | −112,9 | −6,3 | −7,2 |
| Cicli BUY→SELL→BUY / round trip | 2 / 14 | 5 / 40 | 3 / 34 | 2 / 34 | 11 / 132 | 12 / 137 |

Tabelle complete, comprese copertura, distanze, cancel/replace, Risk, riserve e quarti di sessione:
[results/PAIRED_TABLES.md](results/PAIRED_TABLES.md). Serie di rapporto d'inventario e P&L nel tempo:
[results/INVENTORY_EQUITY.svg](results/INVENTORY_EQUITY.svg).

## 4. Ingresso precoce e inventario in eccesso, separati

| Fascia del rapporto prima del fill | APR fill (baseline → skew) | APR markout 5 s | PAID fill | PAID markout 5 s |
|---|---|---|---|---|
| ENTRY (< 0,25) | 9 → 17 | −6,2 → **−61,4** | 31 → 28 | −82,5 → −91,2 |
| BALANCED (0,25–0,75) | 34 → 34 | −58,1 → −61,5 | 11 → 21 | +20,5 → −67,4 |
| EXCESS (> 0,75) | 12 → 30 | −27,2 → **+2,0** | 0 → 0 | — |

| Distanza mediana dal touch (bps) | APR BID | APR ASK | PAID BID | PAID ASK |
|---|---|---|---|---|
| Fascia ENTRY (baseline → skew) | 46,1 → 19,0 | 46,7 → 73,9 | 40,0 → 21,7 | 24,7 → 71,6 |
| Fascia EXCESS | 63,6 → 86,9 | 63,6 → 34,8 | — | — |

- **Ingresso.** Lo skew avvicina i BID al touch e allontana le ASK finché il rapporto è sotto 0,5, cioè per il 93% delle
  decisioni APR, il 28% PAID e il 53% SMART in fascia ENTRY, e per tutte le decisioni PAID e SMART sotto il target.
  - **APR.** Il primo fill anticipa da 6693 a 6615 s, nella stessa discesa finale del 13,7%, e gli acquisti d'ingresso
    raddoppiano con markout molto peggiore.
  - **PAID.** L'inventario medio cresce (rapporto medio da 0,19 a 0,24, massimo da 0,30 a 0,39) durante un calo del
    9,5%.
- **Eccesso (solo APR).** Il meccanismo funziona: BID più lontani, ASK quasi dimezzate in distanza, vendite da 9 a 19,
  round trip FIFO da 14 a 40, markout dei fill in eccesso da −27 a +2 bps. Non compensa però l'inventario accumulato
  prima: il P&L FIFO peggiora da −8,5 a −25,7 e il movimento dell'inventario da −31,6 a −53,8.

## 5. Risposte alle domande appaiate

1. **Cosa è cambiato nelle quote.**
   - Sotto il target: BID più vicini e ASK più lontane.
   - Sopra il target: il contrario.
   - Nella fascia intermedia: quasi invariate (APR BALANCED 51,6 → 51,2 bps).
2. **Ordini nuovi, cancellati, riempiti, rifiutati.**
   - Invii: PLACE/CANCEL APR da 5604/5595 a 5239/5232; PAID da 13 657/13 646 a 14 177/14 167.
   - Rifiuti maker uguali (APR 5, PAID 6; SMART da 222 a 231).
   - Fill: APR da 55 a 81, PAID da 42 a 49, ma solo 3 e 4 fill coincidono per trade, prezzo e quantità. I fill sono in
     gran parte diversi, perché cambiano i prezzi degli ordini.
3. **Prima divergenza.** I comandi divergono alla prima decisione (5 s; SMART 7 s), perché la geometria cambia subito.
   La contabilità diverge al primo fill (APR 6621 s, PAID 684 s, SMART 635 s).
4. **L'esposizione è diminuita?** No.
   - Esposizione media più alta in tutti e tre i mercati.
   - Decisioni vicino al massimo in APR da 89 a 144.
   - Esposizione finale più bassa solo in APR (da 777 a 758), ottenuta però dopo essere arrivati al limite.
5. **P&L migliore per esecuzione o per minor turnover?** Nessuno dei due: il P&L peggiora.
   - Non è un effetto del turnover: APR scambia di più (da 1213 a 1621) e PAID quasi uguale (da 924 a 911).
   - Il P&L per notional peggiora (APR da −210 a −285 bps, PAID da −206 a −283).
   - Il peggioramento viene quasi tutto dal movimento dell'inventario, non dallo spread.
6. **Markout.**
   - Peggiorano in PAID a tutti gli orizzonti (5 s da −70 a −82 bps) e in APR a 5 e 30 s.
   - Invariati in SMART.
   - Lo spread catturato per fill scende (APR da 51 a 47 bps, PAID da 71 a 59), perché le quote sono più vicine al mid.
7. **Nuovi fallimenti d'inventario o di rischio.**
   - Nessuno: azioni e ragioni Risk identiche, nessun HARD_STOP aggiuntivo, guardia e limite 0,9 rispettati.
   - Cala il disponibile minimo in PAID (da 384 a 294).
8. **Il BID iniziale più aggressivo aumenta la selezione avversa?** Sì: in APR i fill d'ingresso passano da −6 a −61 bps
   a 5 s, in PAID da −82 a −91.
9. **Dipendenza da un episodio.**
   - **APR.** Tutto il P&L, in entrambe le run, nasce nell'ultimo quarto (il crollo finale): il confronto APR è un
     singolo episodio.
   - **PAID.** Lo skew è peggiore in ognuno dei quattro quarti (Q1 −1,00 → −1,44, Q2 −6,21 → −7,68, Q3 −6,05 → −7,48,
     Q4 −5,81 → −9,17): il segno è stabile, ma resta la stessa sessione in calo.
   - **SMART.** La differenza è piccola e concentrata nel terzo quarto.

## 6. Decisione preregistrata

| Criterio (per mercato) | APR | PAID | SMART (secondario) |
|---|---|---|---|
| A: accumulo migliorato (esposizione finale più bassa e decisioni ≥ 0,85 non superiori) | NO | NO | NO |
| R: drawdown migliorato | NO | NO | NO |
| E: P&L non peggiore | NO | NO | NO |
| F: nessun nuovo fallimento e fill ≥ 50% della baseline | SÌ | SÌ | SÌ |

A fallisce in entrambi i mercati primari, e anche E e R falliscono in entrambi: **NOT_PROMISING**. L'esito riguarda
l'ipotesi sperimentale su questi dati; non è un giudizio sullo skew in generale.

## 7. Limiti

- **Matching e scenario.** Il matching trade-through decide la maggior parte dei fill (APR 80/81, PAID 49/49); clock e
  latenze sono di scenario.
- **Campione.** Una sola sessione di 2 ore, con trend ribassisti forti in APR e PAID; un esito simile in un mercato al
  rialzo potrebbe invertirsi. APR dipende da un solo episodio.
- **Una sola forza testata (0,30).** Nessuna conclusione su altre forze. Non è stata cercata la forza "migliore".
- **ETH non eseguito.** Stima: circa 64 minuti di calcolo (E3B-4 PRIMARY ETH 3835 s), più audit e analisi.
  - **Guadagno informativo atteso: basso per questa ipotesi.** ETH tiene un rapporto medio di 0,42, vicino al target:
    lo skew lì è piccolo e il problema di ETH è la selezione avversa per fill, non l'accumulo.
  - Va deciso separatamente.
- **Determinismo.** Verificato per APR e PAID; per SMART la ripetizione non era preregistrata. Il determinismo ETH di
  E3B-4 resta PENDING e non è stato rieseguito.

## 8. Esperimento successivo più informativo

L'esperimento mostra che lo skew spinge verso `target_base_ratio`: con skew 0 il target non ha alcun effetto, con skew
attivo diventa la variabile che decide dove si accumula. Il test isolato successivo più informativo è quindi:
- **Che cosa cambia.** Solo `target_base_ratio` (per esempio da 0,5 a 0,2), con `k_skew_strength` fisso a 0,30.
- **Contro che cosa.** SKEW_030 come baseline.
- **Che cosa misura.** Se un riequilibrio ancorato a un inventario basso riduce l'accumulo, il drawdown e
  l'aggressività d'ingresso nei mercati in calo.

Il valore 0,2 va preregistrato prima di vedere esiti e non va scelto per ottimizzazione.

Alternativa altrettanto isolata, che agisce sulla causa a monte (partenza in sola quote, sempre lunga): un capitale
iniziale bilanciato a skew 0. Cambia però la composizione del capitale e il confronto economico con la baseline, quindi
la considero seconda.
