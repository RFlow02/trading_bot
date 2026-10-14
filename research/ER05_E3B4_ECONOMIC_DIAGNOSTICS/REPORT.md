# STARK — ER05-E3B-4: diagnostica economica condizionale

**Sintesi.**

- **Risultato.** Con maker fee 0 la strategia congelata perde su tutti e quattro i mercati della sessione E2A di 2 ore:
  APR −25,44, PAID −19,07, SMART −3,95, ETH −16,41 USDT su 1000. La perdita ha due meccanismi diversi.
  - **Mercati larghi (APR, PAID, SMART).** Accumulo direzionale di inventario. Lo spread catturato è positivo
    (+50 / +71 / +4 bps per fill), ma il movimento successivo del prezzo è molto più grande (selezione avversa a 5 s:
    −88 / −141 / −20 bps). La strategia, partita senza base e senza skew, compra mentre il mercato scende: APR −13,7%,
    PAID −9,5%. Chiude con un rapporto di inventario fino a 0,9.
  - **ETH.** Ricicla davvero (1686 fill, 156 cicli BUY→SELL→BUY, 1660 round trip FIFO), ma ogni fill avviene in media
    −0,9 bps sotto il mid: 1634 fill su 1686 sono trade-through. A fee 0 perde 1,8 bps sul turnover; con fee 0,1% il
    riciclo diventa insostenibile e la perdita fa scattare il limite Risk di sessione.
- **Natura del risultato.** È condizionale al modello (clock di scenario, latenze, coda, matching trade-through) e a
  un'unica acquisizione: è descrittivo, non un'evidenza di redditività né di perdita reale.
- **Verifiche.**
  - Audit indipendenti PASS su tutte le 14 run completate; decomposizione del P&L esatta (residuo 0).
  - Determinismo verificato per APR, PAID e SMART; **ETH PENDING/NOT_EVALUABLE** (ripetizione interrotta su richiesta).
  - Le due run ETH di sensibilità temporale non erano concluse alla stesura: PENDING.
- **Decisione: `CONTINUE_TO_NEXT_VALIDATION`, provvisoria** (dettagli in §9). La "prossima validazione" non è
  operativa né live.

Base `b98bbe8d`; protocollo preregistrato `PROTOCOL.json`, SHA256
`f84c827d79bb8ab133cede5a47fb52e20cb754eb319a9bdcb31fbd8d860c625a`, congelato prima di qualsiasi run economica E3B-4
([PREREGISTRATION.json](PREREGISTRATION.json)). Nessuna modifica a strategia, parametri, matching, owner o protocollo
dopo gli esiti.

## 1. Revisione indipendente di E3B-3 (Fase 1)

Esito **PASS**, nessun difetto da correggere. Dettagli in [PHASE1_REVIEW.md](PHASE1_REVIEW.md).

- **Riproduzione esatta.** Il runner E3B-4 rigenera la finestra ETH di 300 s di E3B-3 con la stessa contabilità e gli
  stessi conteggi.
- **Audit indipendente.** Rilegge i byte nativi, ricostruisce il ledger dalle risposte grezze del Paper e ricalcola
  barriere e arrivi. Le sue 13 iniezioni di difetti vengono tutte rilevate.
- **`on_event`.** È solo osservativo; con `None` il percorso è invariato.
- **Oracle contabile E3B-3.** Verifica l'aritmetica, ma parte dai fill applicati dall'OMS; per questo E3B-4 aggiunge un
  ledger indipendente e l'attribuzione ai byte nativi.

## 2. Protocollo, campione e copertura

- **Campione.** Intera sessione dei quattro simboli catturati: decisioni da +5 s a +7201 s ogni secondo, kill finale e
  drain di 2 s. Nessuna selezione di finestre.
- **Copertura.** 7195–7197 decisioni per mercato. Cutoff censurati: 0 per APR e PAID; 1 per ETH e 2 per SMART (book
  non ancora attivo all'inizio). Catalogo venue di 4 312 822 eventi; 23 499 trade nativi su 23 511, i 12 restanti oltre la
  fine dell'archivio (censura a destra).
- **Run.** PRIMARY (maker 0, timing T1000 = scenario E3B-3), FEE_STRESS (maker 0,001), TIMING_FAST (offset 500 ms),
  TIMING_SLOW (offset 2000 ms).

| Stato delle run | |
|---|---|
| PRIMARY ×4, FEE_STRESS ×4 | Completate; audit PASS |
| TIMING_FAST e TIMING_SLOW per APR, PAID, SMART | Completate; audit PASS |
| TIMING_FAST e TIMING_SLOW per ETH | **PENDING** alla stesura (in corso, non attese per priorità) |
| Determinismo (seed 12345) | APR, PAID, SMART **PASS** (traccia, summary e ordini byte-identici); ETH **PENDING/NOT_EVALUABLE**, interrotta a ~4287 s su 7201 |

Lo scenario T500 non è stato falsificato dal gate di visibilità sui tre mercati completati.
In `results/RUN_STATUS.json` le due run ETH di timing compaiono come `MISSING`: significa che non erano concluse al
momento dell'analisi (PENDING), non che siano fallite.

**Equity iniziale e mark.** Capitale iniziale 1000 USDT e base 0. Equity a ogni decisione = quote + base × mid della vista
dell'agente (causale). Mark finale = mid dell'agente all'ultima decisione. La liquidazione è stimata separatamente:
vendita immediata sui bid visibili ricostruiti alla fine, con taker 0,2%.

## 3. Risultati per mercato (PRIMARY, maker 0)

| | APR | PAID | SMART | ETH |
|---|---:|---:|---:|---:|
| Deriva del mid nella sessione | −13,70% | −9,51% | +0,22% | −0,64% |
| Fill (BUY/SELL) | 55 (46/9) | 42 (25/17) | 169 (102/67) | 1686 (805/881) |
| Trade nativi distinti | 55 | 40 | 159 | 1112 |
| Turnover | 1 213 | 924 | 934 | 90 979 |
| P&L realizzato | −3,60 | −13,93 | +0,11 | −16,04 |
| Non realizzato | −21,84 | −5,14 | −4,06 | −0,37 |
| **P&L totale (mark-to-market)** | **−25,44** | **−19,07** | **−3,95** | **−16,41** |
| Rendimento sul capitale | −2,54% | −1,91% | −0,40% | −1,64% |
| Max drawdown | 59,09 | 21,86 | 6,64 | 16,82 |
| Esposizione residua a mid | 777,1 | 263,3 | 352,3 | 885,2 |
| P&L se liquidato sui bid visibili | −24,66 | −22,91 | −7,90 | −18,18 |

- **Riconciliazione.** In ogni run:
  - il ledger esatto coincide con l'Accounting (cash, base e fee);
  - realized + unrealized coincide con la variazione di equity.
- **Equity e cash.** La quote residua non è mai trattata come equity.
- **Liquidazione.** Il P&L se liquidato di APR è leggermente migliore del mark: il mid dell'agente all'ultima decisione
  (0,045785) è sotto il mid della venue alla fine del drain (0,046305). Le due valutazioni sono separate e nessuna
  delle due è garantita.

Tabelle complete, anche per gli altri scenari: [results/TABLES.md](results/TABLES.md). Grafico P&L e inventario nel
tempo: [results/PRIMARY_EQUITY.svg](results/PRIMARY_EQUITY.svg). Fill uno per uno, con trade nativo, tempi, livello,
classificazione e markout: `results/runs/<scenario>/<mercato>/FILLS.csv`.

## 4. Decomposizione del P&L

Identità esatta in aritmetica razionale:

    variazione equity = Σ s·q·(mid_fill − prezzo)  +  Σ s·q·(mark_finale − mid_fill)  −  fee

Il primo termine è lo spread catturato rispetto al mid precedente al trade; il secondo è il movimento dell'inventario;
il residuo è 0 in tutte le run.

| PRIMARY | Spread catturato | Movimento inventario | Fee | Totale |
|---|---:|---:|---:|---:|
| APR | +6,15 | −31,58 | 0 | −25,44 |
| PAID | +6,53 | −25,60 | 0 | −19,07 |
| SMART | +0,36 | −4,31 | 0 | −3,95 |
| ETH | −8,09 | −8,31 | 0 | −16,41 |

- **Mercati larghi.** Lo spread catturato è positivo: i BID stanno in mediana 46 bps (APR), 34 bps (PAID) e 20 bps
  (SMART) dietro il touch, quindi un fill compra sotto il mid. Il movimento dell'inventario però lo annulla da 4 a 12
  volte.
- **ETH.** Entrambi i termini sono negativi. Con spread di un tick, quotare al touch e riempirsi solo quando il
  mercato attraversa il prezzo significa comprare sopra il mid già spostato.

## 5. Selezione avversa (markout, PRIMARY, pesati per notional)

Segno: positivo = favorevole alla posizione presa. Statistiche complete (quantili 5–95, cluster per trade nativo,
bootstrap a blocchi) nella tabella 3 di `results/TABLES.md`.

| PRIMARY | Spread catturato | Esecuzione 1 s | Esecuzione 5 s (media / mediana / % sfav.) | Esecuzione 30 s | Movimento mid 5 s |
|---|---:|---:|---|---:|---:|
| APR (55) | +50,7 | −39,6 | −37,8 / −16,0 / 75% | +14,0 | −88,5 |
| PAID (42) | +70,7 | −47,8 | −70,2 / −28,2 / 64% | −99,8 | −140,9 |
| SMART (169) | +3,8 | −17,5 | −16,3 / −3,4 / 54% | −6,3 | −20,1 |
| ETH (1686) | −0,9 | −1,25 | −1,38 / −1,10 / 84% | −1,46 | −0,49 |

- **La selezione avversa è visibile ovunque.** Il mid si muove contro il fill subito dopo l'esecuzione.
  - Mercati larghi: il movimento a 5 s è da 5 a 2 volte lo spread catturato.
  - ETH: il markout è piccolo ma sistematico, sfavorevole nell'84% dei casi.
  - Bootstrap a blocchi di 5 minuti dell'esecuzione a 5 s su ETH: −1,67 / −1,14 bps su 25 blocchi; l'intervallo non
    contiene zero.
- **Peso dei fill trade-through.** È la causa meccanica della selezione avversa nel modello: 54/55 APR, 42/42 PAID,
  158/169 SMART, 1634/1686 ETH. La convenzione frozen riempie un ordine quando un trade lo attraversa, cioè quando il
  prezzo si è già mosso oltre. I fill al prezzo con coda nota sono rari, e la coda ignota non produce mai fill.
  Questa parte della selezione avversa è un **effetto del modello di matching**, non misurato sulla venue.
- **Dipendenza dei campioni.** I fill APR cadono tutti in 2 blocchi di 5 minuti, negli ultimi 500 s della sessione.
  Su APR e PAID le medie dipendono da pochi episodi; il bootstrap è descrittivo e non è inferenza.

## 6. Inventario: accumulo in APR, PAID e SMART; riciclo in ETH

| PRIMARY | Cicli BUY→SELL→BUY | Round trip FIFO (P&L) | Permanenza mediana di un lotto | Base ancora aperta | Rapporto base max / medio | ASK attiva (% del tempo) | BID attivo (% del tempo) |
|---|---:|---|---:|---:|---|---:|---:|
| APR | 2 | 14 (−8,53) | 293 s | 16 972 APR | 0,90 / 0,04 | 4,9% | 82,0% |
| PAID | 3 | 34 (−14,42) | 2865 s | 57 602 PAID | 0,30 / 0,19 | 54,1% | 75,2% |
| SMART | 11 | 132 (+0,12) | 298 s | 79 558 SMART | 0,38 / 0,18 | 57,2% | 74,5% |
| ETH | 156 | 1660 (−16,12) | 51 s | 0,354 ETH | 0,90 / 0,42 | 50,9% | 58,3% |

**Pattern di accumulo (APR, PAID, SMART).** Non c'è un ledger per banda né una regola che lo produca: è la
combinazione di quattro proprietà della strategia congelata con il mercato osservato.

1. **Partenza senza base.** Senza base non si possono emettere ASK, quindi il primo fill è sempre un acquisto. In APR
   6694 decisioni su 7197 non hanno ASK per `NO_BASE_INVENTORY`.
2. **Skew 0.** L'inventario non sposta le quote: dopo un acquisto i BID restano alla stessa distanza dal mid. Solo la
   guardia proiettata e il rapporto massimo di 0,9 frenano l'accumulo; in APR la guardia interviene 344 volte.
3. **Mercati in discesa.** I BID vengono attraversati dai venditori; le ASK sopra il mid non vengono raggiunte. In
   APR 408 trade non raggiungono le nostre quote (111 sul lato ASK), a una distanza mediana di 104 bps.
4. **Polvere sotto il minimo.** Quando la base è poca, la ladder di 3 ASK scenderebbe sotto il notional minimo di
   1 USDT per livello, quindi non esistono ASK: 678 decisioni in PAID, 886 in SMART.

Esito: APR non ha nessun fill per 6693 s, poi 46 BUY durante la discesa finale e chiude al limite di 0,9. PAID accumula
gradualmente durante un calo del 9,5%. SMART, in un mercato piatto, ricicla per un'ora (11 cicli) e poi resta con
352 USDT di base, senza fill dopo 5248 s. Il P&L di questi mercati è dominato dalla direzione del prezzo
sull'inventario accumulato, non dalla cattura dello spread.

**Sostenibilità del riciclo ETH.**

- **Quanto ricicla.** ETH ricicla davvero: 156 cicli, permanenza mediana di 51 s, 91× il capitale in turnover.
- **Quanto costa.** Ogni round trip costa in media 0,0097 USDT (P&L FIFO −16,12 su 1660 round trip, a fee 0). Il costo
  viene dallo spread catturato negativo (−0,9 bps) più il drift sfavorevole (−0,5 bps a 5 s).
- **Fee necessaria.** Per pareggiare servirebbe una fee negativa (rebate) di almeno ~1,8 bps sul notional, con lo
  stesso modello di fill.
- **Vincoli d'esecuzione.**
  - **Rifiuti maker e cooldown.** I 1140 rifiuti maker (ordini arrivati incrociati) attivano il cooldown OMS di 5 s:
    6804 PLACE pianificati bloccati e 246 veti `REJECT_BURST`.
  - **Guardia proiettata.** Interviene 3235 volte.
  - **Copertura.** BID e ASK sono attivi solo il 58% e il 51% del tempo.
- **Inventario finale.** A fine sessione resta 0,354 ETH (885 USDT, rapporto vicino al massimo): anche ETH chiude
  esposto, in un mercato sceso dello 0,64%.

## 7. Fee 0% contro 0,1%

| Mercato | Fill 0% / 0,1% | Fill comuni | Prima divergenza dei comandi | Δ P&L (0,1% − 0%) | Δ fee | Δ spread + movimento |
|---|---|---:|---|---:|---:|---:|
| APR | 55 / 55 | 50 | 6965 s | −1,22 | 1,21 | −0,01 |
| PAID | 42 / 42 | 42 | mai | −0,92 | 0,92 | 0 |
| SMART | 169 / 169 | 169 | mai | −0,93 | 0,93 | 0 |
| ETH | 1686 / 800 | 714 | 205 s | −33,98 | 40,84 | +6,86 |

- **Mercati larghi.** La fee cambia quasi solo la contabilità: stessi comandi e stessi fill (APR diverge negli ultimi
  4 minuti per capitale disponibile diverso). Δ P&L ≈ fee pagate.
- **ETH: la fee cambia il programma.**
  1. Contabilità divergente dal primo fill (24 s); comandi divergenti da 205 s (riserve e capacità calcolate con la
     fee).
  2. La perdita realizzata cresce di circa 10 bps per fill.
  3. A circa 3518 s raggiunge il limite Risk `SESSION_REALIZED_LOSS_LIMIT` di 50 USDT: HARD_STOP permanente per le
     3678 decisioni successive.
  4. Il run a 0,1% ha quindi 800 fill invece di 1686 e chiude a −50,39 USDT, praticamente al limite. Δ spread e
     movimento è positivo solo perché la sessione si interrompe prima della discesa finale.
- **Conclusione sulle fee.** Sommare le fee al risultato a fee 0 sarebbe sbagliato per ETH. Le due simulazioni sono
  separate per protocollo.

## 8. Mancata esecuzione e cancel/replace

E3B-3 non aveva fill per APR, PAID e SMART perché le finestre erano di 15 e 300 s. Sulla sessione completa ci sono fill
in tutti e quattro i mercati, ma rari nei tre mercati larghi.

| PRIMARY | Trade nativi nella sessione | Raggiunti (THROUGH / al prezzo) | Non raggiunti (distanza mediana) | Nessun nostro ordine sul lato colpito | Rifiuti maker | Opportunità a coda ignota | Veti `STALE_DEPTH` | CANCEL inviati |
|---|---:|---|---|---:|---:|---:|---:|---:|
| APR | 847 | 75 / 2 | 408 (−104 bps) | 362 | 5 | 2 | 177 | 5595 |
| PAID | 718 | 55 / 1 | 374 (−48 bps) | 288 | 6 | 2 | 0 | 13 646 |
| SMART | 3625 | 152 / 81 | 1399 (−9 bps) | 1993 | 222 | 48 | 473 | 11 780 |
| ETH | 18 294 | 1317 / 156 | 7207 (−0,1 bps) | 9614 | 1140 | 94 | 0 | 6219 |

Cause, in ordine di peso.

1. **Quote lontane dal touch nei mercati larghi.** La geometria k = 2 / step = 2 rispetto al mid mette il primo BID
   circa mezzo spread dietro il touch (APR 46 bps, PAID 34 bps). La maggior parte dei trade colpisce il touch e non
   raggiunge le nostre quote: in APR i non raggiunti distano in mediana 104 bps.
2. **Ordine assente sul lato colpito.**
   - Lato ASK: manca la base (partenza in sola quote).
   - Lato BID: c'è un buco fra il cancel e il nuovo PLACE. Il REPLACE è un cancel seguito da un nuovo ordine solo alla
     decisione successiva, quindi a ogni spostamento del mid di un tick la quota sparisce per circa un ciclo. CANCEL e
     PLACE sono quasi uno per decisione (APR 5595 CANCEL su 7197 decisioni; PAID 13 646).
3. **ETH: rifiuti maker e cooldown** (§6). Tolgono circa il 40% del tempo di quotazione.
4. **Risk `STALE_DEPTH` nei book silenziosi** (semantica storica, depth non rinnovata dal ticker): 177 veti APR, 473
   SMART.
5. **Coda ignota e capitale: secondari.** Opportunità UNKNOWN da 2 a 94; `insufficient_available_balance` raro (APR 4,
   ETH 26).

L'assenza di fill non è un difetto software: deriva da geometria delle quote, lifecycle del REPLACE, convenzione di
matching e mercato osservato. Nessun parametro è stato cambiato per forzare esecuzioni.

## 9. Risposte richieste

1. **P&L netto condizionale a fee zero.** Negativo in tutti e quattro i mercati (da −3,95 a −25,44 USDT, cioè da
   −0,4% a −2,5% in 2 ore), sotto le ipotesi dichiarate.
2. **Componenti del P&L.**
   - Mercati larghi: lo spread catturato è positivo (+0,4…+6,5); il movimento dell'inventario è negativo e dominante
     (−4,3…−31,6).
   - ETH: spread −8,1 e movimento −8,3.
   - Fee: 0 nello scenario primario. A 0,1% su ETH valgono 40,8 USDT e, tramite il limite Risk, cambiano la durata
     effettiva della sessione.
3. **Selezione avversa.** Sì, chiaramente: markout a 5 s negativi in tutti i mercati, con movimento del mid contrario
   di 20–141 bps nei mercati larghi e quota sfavorevole dell'84% su ETH. In buona parte è prodotta dalla convenzione
   trade-through; non è una misura della venue.
4. **Riciclo dell'inventario.**
   - **ETH:** ricicla spesso (156 cicli), ma ogni ciclo perde.
   - **APR e PAID:** quasi non riciclano (2–3 cicli) e accumulano.
   - **SMART:** ricicla per un'ora in un mercato piatto, poi resta con inventario.
5. **Mercati con esecuzioni simulate.** Tutti e quattro sulla sessione completa: ETH 1686, SMART 169, APR 55, PAID 42
   fill.
6. **Cosa impedisce l'esecuzione negli altri.** Distanza delle quote dal touch, assenza di ASK senza base, buco del
   cancel→place, veti `STALE_DEPTH`, minimi di notional per ASK piccole.
7. **Sensibilità alle ipotesi di esecuzione.** Alta, e non monotona, sui mercati larghi:
   - APR: −25,4 (T1000), −38,4 (T500), −65,0 (T2000), con 2 soli fill comuni fra T1000 e T2000. Tutto dipende
     dall'episodio di discesa finale.
   - PAID: −19,1 / −13,8 / −7,2.
   - SMART: stabile (da −3,6 a −7,5).
   - ETH: non valutabile; le run di timing erano ancora in corso.

   Le differenze passano soprattutto dal movimento dell'inventario (fill diversi nel trend), non dallo spread. Nessuno
   scenario è "vero" e nessuno è stato scelto come primario per il P&L.
8. **Descrittivo o supportato.** Tutto è descrittivo: una sola acquisizione di 2 ore; finestre interne dipendenti;
   fill APR concentrati in 2 blocchi. Solo la contabilità, la causalità e il determinismo (3 mercati su 4) sono
   verificati come proprietà dell'implementazione. Nessuna conclusione è supportata da campioni indipendenti.
9. **Principali minacce alla validità esterna.**
   1. Matching trade-through e coda ignota: decidono il segno dello spread catturato, soprattutto su ETH.
   2. Clock di scenario fittizio (offset di 1 s) e latenze dichiarate, non misurate.
   3. Una sola sessione, con trend forti su APR e PAID.
   4. Completezza dei trade pubblici non dimostrata.
   5. Fee del conto non verificate.
   6. Impatto dei nostri ordini non modellato: rilevante nei book sottili, dove 100 USDT per livello sono una frazione
      importante della profondità visibile.
   7. Lifecycle del REPLACE (cancel e poi place) e cooldown dei reject, che riducono la presenza delle quote.
10. **Esperimento singolo più utile.** Misurare su sessioni nuove e indipendenti la probabilità di fill al prezzo
    contro trade-through con evidenza di esecuzione reale. La via minima: pochi ordini LIMIT_MAKER di taglia minima su
    ETH, con autorizzazione separata.
    - **Perché è il più utile.** È l'unica evidenza che può dire se lo spread catturato negativo di ETH è una proprietà
      del mercato o del modello di matching, e da essa dipende la sostenibilità del riciclo.
    - **Alternativa senza esecuzione.** Ripetere la stessa diagnostica su più sessioni pubbliche e verificare almeno la
      stabilità del segno dei meccanismi.

**Decisione: `CONTINUE_TO_NEXT_VALIDATION`, provvisoria.**

- **Condizioni preregistrate soddisfatte.** Audit PASS su tutte le run completate. Almeno un mercato supera la soglia
  di distribuzione (≥ 30 fill su ≥ 20 trade nativi): ETH (1686/1112) e SMART (169/159), oltre ad APR (55/55) e PAID
  (42/40).
- **Condizione non ancora soddisfatta: il determinismo.** È PASS per APR, PAID e SMART; per ETH è PENDING/NOT_EVALUABLE.
  Finché non viene completato, ETH non è qualificato sul determinismo.
- **Significato.** È una decisione di metodo, non di prodotto: la misura è affidabile abbastanza da passare alla
  validazione successiva (sessioni indipendenti, evidenza di esecuzione). Non giustifica trading live né modifiche
  alla strategia motivate dal P&L negativo.

## 10. Validazione

| Verifica | Esito |
|---|---|
| Test E3B-4 (economia, segni, identità, pareggi, prezzi mancanti, duplicati, liquidazione, copertura, cause ASK) e 13 falsificazioni dell'audit | 12 test + 13 subtest PASS |
| Test E3B-2/E3B-3/E3B-4 in due processi (seed 0 e 12345) | 205 PASS ciascuno |
| Regressioni degli owner (Paper, OMS, Accounting, Integration, Risk, Quote) | 1378 test + 708 subtest PASS |
| Suite completa | Non eseguita: nessun owner condiviso modificato. Restano noti i 2 FAIL e 6 ERROR storici, non rieseguiti |
| Audit indipendente delle 14 run completate | PASS (`results/runs/*/*/ANALYSIS.json` → `audit`) |
| Determinismo | APR, PAID, SMART PASS; ETH PENDING/NOT_EVALUABLE (`results/DETERMINISM.json`) |

Log in `results/logs/`. Run, catalogo e tracce (circa 6 GB) restano in `stark_evidence/er05_e3b4`, fuori dal repository.
Riproduzione: [REPRODUCE.md](REPRODUCE.md).

| Proprietà | Stato |
|---|---|
| Causalità, attribuzione dei fill, contabilità, nessun duplicato | PASS |
| Decomposizione esatta del P&L | PASS |
| Determinismo APR/PAID/SMART | PASS |
| Determinismo ETH | NOT_EVALUABLE (PENDING) |
| Sensibilità temporale ETH | NOT_EVALUABLE (PENDING) |
| Probabilità reali di fill, FIFO, clock e latenze fisiche, fee del conto, redditività reale | NOT_EVALUABLE |
| Suite globale verde | FAIL storico noto (2 FAIL + 6 ERROR), non rieseguita |
