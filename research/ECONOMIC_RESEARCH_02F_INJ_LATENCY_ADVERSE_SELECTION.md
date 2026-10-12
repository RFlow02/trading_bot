# Economic Research 02F — INJ/USDT: Latency & Adverse Selection Diagnostics

**Classificazione (regole pre-registrate): H3 — Inconclusive.**

1. **Latenza d'arrivo.** Non è il collo di bottiglia, nell'intervallo identificabile 0–200 ms. Portarla da 105 a 0 ms recupera solo il 3,6 % (Q0) o l'8,7 % (L_p1) della perdita per decisione, con IC che includono zero. Anche a 0 ms il markout medio a 5 s resta negativo: −1,42 bps (Q0) e −1,14 bps (L_p1).
2. **Ritardo informativo.** Non è identificabile. Q0 colloca il ritardo di trasporto del feed solo fra ~0 e ~470 ms.
3. **Selezione avversa.** Nessuna condizione pre-decisione separa in modo statisticamente affidabile i fill buoni dai cattivi, quindi H2 non è soddisfatta.

Emergono però tre meccanismi descrittivi:

- **Ordini incrociati all'arrivo.** Un 0,3 % di ordini arriva incrociato: con `LIMIT_MAKER` verrebbe rifiutato, ma il motore lo esegue. Questi ordini pesano il **17 %** della perdita.
- **Eventi rapidi.** Le perdite si concentrano sugli eventi che colpiscono pochi ordini, cioè movimenti veloci.
- **Momentum e flusso favorevoli.** Dopo un movimento o un flusso a favore dell'ordine, i fill tendono a essere peggiori. È un'associazione, non significativa.

**Risposta alla domanda.** Su INJ i fill di STARK sono sfavorevoli soprattutto per la composizione degli eventi che li eseguono: una coda sinistra di movimenti rapidi, non compensata dalla metà destra. Non per il ritardo d'invio. Con una sola sessione di 29 blocchi non si può però attribuire la perdita a una causa specifica.

Nessuna richiesta MEXC, nessuna cattura, nessun ordine, nessuna Paper, nessuna modifica al codice. Il report ER02E dei risultati è stato committato (`210a166`), questo no.

## 1. Integrità e riproduzione della baseline

- **Stato:** HEAD = master = origin = GitHub = `210a166`; ccxt 4.5.78 = pin, 3 source pin.
- **Hash ER02E verificati:** pre-cattura 17/17, cattura 6/6, analisi 13/13.
- **Riproduzione:** ho rieseguito `micro02e.py` su INJ con gli stessi argomenti (cattura, Q0 pre/post, summary, griglia di 200 ms). JSON e righe Q0/L_p1 sono **identici byte per byte**. Tolleranza dichiarata: 0 (accettato ≤ 1e-12).

| Metrica | Baseline ER02E | Riprodotta |
| --- | --- | --- |
| FIFO KNOWN C | 92,1 % | 92,08 % |
| Decisioni con fill C | 15,6 % | 15,57 % |
| Markout 5 s C dedup [IC95] | −1,71 [−3,84; +0,23] | −1,708 [−3,842; +0,229] |
| Per fill | −0,88 | −0,884 |
| Pesato per nozionale | −0,63 | −0,629 |
| Programma non sovrapposto | −1,07 | −1,074 |

**Collaudo del nuovo script.** Lo scenario Q0 a 105 ms di `lat02f.py` riproduce **esattamente** le 17.680 righe C della baseline: prezzi, KNOWN, coda, fill e markout, con 0 differenze.

## 2. Protocollo delle ipotesi

Congelato prima dei nuovi scenari: `PROTOCOL.md` `17e427a9…`, `lat02f.py` `45b5576b…`, più gli hash di `micro02e.py` e `micro02d.py`.

- **Base invariata:**
  - politica C (+1 tick con spread ≥ 3 tick), ordini da 20 USDT, griglia di 200 ms, informazione con ricezione ≤ D;
  - markout dal mid del book ticker, unità dedup (lato, istante del trade, prezzo);
  - bootstrap per blocchi di 60 s, 2.000 ricampionamenti, seme 9.
- **Scenari di latenza d'arrivo:** L = 0, 50, 105, 200 ms, appaiati per D e lato, vita dell'ordine costante.
  - Q0: arrivo = upper(D + max(L − 40, 0)) + min(L, 40);
  - L_p1: (wall − L_p1) + L.
- **Condizioni pre-decisione:** 7 variabili con gruppi fissati prima; ogni evento è assegnato alla decisione più precoce. Una regola d'evidenza (`INSUFFICIENT_EVIDENCE` sotto 30 eventi o 10 blocchi) e 7 contrasti pre-registrati.
- **Classificazione:**
  - **H1** se, con Q0 e con L_p1, (L0 − L105) per decisione vale ≥ 50 % della perdita e ha IC > 0;
  - **H2** se non H1, la media a L0 è < 0 con entrambi i timing e almeno un contrasto differenzia;
  - **H3** altrimenti.
- **Elaborazione aggiunta dopo l'analisi** (`post02f.py`): esiti per stato all'arrivo. Le categorie erano pre-registrate, le statistiche sono descrittive.

## 3. Decomposizione temporale (8.949 decisioni)

| Componente | p10 | p50 | p90 | Identificabile? |
| --- | --- | --- | --- | --- |
| Età locale dell'ultimo record di profondità a D | 72 ms | 170 ms | 790 ms | Sì; misura il tempo dall'ultimo **cambiamento**, non un ritardo |
| Età locale dell'ultimo ticker a D | 5 ms | 81 ms | 96 ms | Sì; cadenza di ~100 ms |
| Età locale dell'ultimo trade a D | 0,4 s | 3,1 s | 12,1 s | Sì |
| Ricezione locale − tempo exchange, book (offset + trasporto) | 271 ms | 279 ms | 285 ms | **Solo la somma** |
| Idem, trade | 315 ms | 324 ms | 348 ms | Solo la somma |
| Ritardo di trasporto, limiti Q0 [lower; upper] | — | [−117; 470] ms | — | **No**: compatibile con ~0 e con ~470 ms |
| Ampiezza Q0 a D | 418 ms | 561 ms | 704 ms | — |
| Ritardo ticker → profondità (stesso top) | 0 ms exchange; profondità ricevuta ~0,25 ms prima | | | Sì: nessun ritardo fra canali su INJ (2.110 di 2.114 cambi trovati) |

- **Arrivo dell'ordine:** baseline = upper(D + 65 ms) + 40 ms.
- **Limite Q0:** è prudente. L'arrivo stimato può essere fino a ~0,4–0,7 s più tardi del vero, perché l'intervallo cresce con il drift ipotizzato di 100 ppm.

## 4. Sensitività alla latenza d'arrivo

**Timing Q0 (primario):**

| L | Eseguibili (non incrociati) | KNOWN | Decisioni con fill | Eventi | Markout 5 s dedup [IC95] | 1 s dedup [IC95] | Per fill | Per decisione (bps dell'ordine) [IC95] |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 17.629 | 92,2 % | 15,5 % | 461 | −1,42 [−3,27; +0,31] | −1,43 [−2,96; +0,01] | −0,86 | −0,078 [−0,251; +0,093] |
| 50 | 17.630 | 92,0 % | 15,6 % | 457 | −1,48 [−3,28; +0,26] | −1,48 [−3,04; −0,03] | −0,87 | −0,080 |
| **105** | 17.629 | 92,1 % | 15,6 % | 461 | **−1,71 [−3,84; +0,23]** | −1,66 [−3,51; −0,01] | −0,88 | **−0,081** [−0,255; +0,085] |
| 200 | 17.616 | 91,9 % | 15,6 % | 459 | −1,78 [−3,81; +0,14] | −1,66 [−3,35; −0,07] | −0,91 | −0,084 |

**Differenze appaiate contro L = 105** (stesse D, stesso lato):

| Scenario | Δ per decisione [IC95] | Quota della perdita a 105 | Δ media dedup [IC95] | Eventi comuni / persi / nuovi (markout medio) |
| --- | --- | --- | --- | --- |
| Q0 L0 | +0,0029 [−0,0011; +0,0071] | 3,6 % | +0,29 [−0,06; +0,68] | 450 (−1,49) / 11 (**−10,6**) / 11 (+1,5) |
| Q0 L50 | +0,0011 [−0,0026; +0,0050] | 1,4 % | +0,22 [−0,03; +0,55] | 452 / 9 (−10,4) / 5 (+3,1) |
| Q0 L200 | −0,0028 [−0,0068; +0,0011] | −3,5 % | −0,07 [−0,36; +0,14] | 447 / 14 (−3,6) / 12 (−6,7) |
| L_p1 L0 | +0,0056 [−0,0003; +0,0153] | 8,7 % | +0,11 [−0,11; +0,35] | 408 / 29 (−6,1) / 17 (−6,8) |
| L_p1 L50 | +0,0046 [+0,0009; +0,0101] | 7,1 % | +0,12 [+0,05; +0,19] | 426 / 11 (−4,8) / 11 (−0,1) |
| L_p1 L200 | −0,0058 [−0,0097; −0,0025] | −9,0 % | −0,18 [−0,30; −0,06] | 424 / 13 (−1,5) / 21 (−5,2) |

**Separazione degli effetti:**

1. **Numero di fill:** quasi invariato fra 0 e 200 ms (4.187–4.220 con Q0).
2. **Composizione:** **è l'unico canale della differenza della media dedup.** Lo stesso evento ha lo stesso markout in ogni scenario. Il miglioramento di +0,29 a L0 viene tutto da 11 eventi molto avversi (−10,6 bps) che a 0 ms non vengono eseguiti, e da 11 eventi nuovi.
3. **Markout condizionato:** a parità di evento non cambia.
4. **Per decisione:** variazione dello 0–9 %, con segno coerente (più latenza è peggio), significativa solo con L_p1 a 50 e 200 ms.
5. **Programma non sovrapposto:** sempre fra −0,99 e −1,13 (Q0) e fra −0,83 e −1,33 (L_p1), senza un andamento.

**La latenza ha un effetto monotono ma piccolo.** Non spiega la perdita.

## 5. Latenza informativa: limiti d'identificabilità

- **La regola del protocollo dà `IDENTIFIABLE`**, perché l'ampiezza Q0 mediana (561 ms) è minore dell'età exchange massima mediana del book (616 ms).
- **Ma la regola è inadeguata.** Quell'età è composta soprattutto da tempo trascorso dall'ultimo cambiamento del book (locale, mediana 170 ms) e dalla prudenza di Q0. Un feed più veloce non li toglierebbe.
- **La componente rimovibile è il trasporto,** compreso fra ~0 e ~470 ms secondo Q0: **non identificata**.
- **Il protocollo non aveva pre-registrato uno scenario** da simulare in quel caso. Non ho inventato un feed più veloce né simulato scenari non registrati. **Lacuna dichiarata.**
- **Cosa si può dire:**
  - ticker e profondità sono sincroni su INJ;
  - dopo l'ultimo record il book è continuo, quindi l'età locale non è informazione persa;
  - per misurare il trasporto serve un clock con un intervallo più stretto, non nuovi scenari.

## 6. Condizioni all'arrivo (Q0, L = 105)

| Stato del top all'arrivo | Righe | Fill rate | KNOWN | Eventi | Markout 5 s dedup [IC95] | Quota della perdita totale |
| --- | --- | --- | --- | --- | --- | --- |
| INSIDE (ancora dentro lo spread) | 15.566 (88 %) | 16,0 % | 92,5 % | 392 | −1,40 [−3,28; +0,35] | 70 % |
| AT_TOUCH (un altro al nostro prezzo) | 1.391 (7,9 %) | 13,0 % | 100 % | 47 | −1,27 [−3,24; +0,75] | 8 % |
| BEHIND (superati) | 672 (3,8 %) | 7,7 % | 73 % | 8 | −5,39 (insufficiente) | 6 % |
| **CROSSED** (`LIMIT_MAKER` rifiutato) | 51 (0,3 %) | **69 %** | 0 % | 14 | **−9,76 [−14,98; −2,59]** | **17 %** |

- **Diagnostica `LIMIT_MAKER` esterna** (le righe CROSSED non producono fill, motore invariato):
  - dedup −1,48 [−3,36; +0,27] invece di −1,71;
  - per decisione −0,064 invece di −0,081, cioè **−21 % di perdita**;
  - a L0: −1,18 [−2,81; +0,36].

  **Il motore congelato sovrastima la selezione avversa** perché esegue ordini che sarebbero rifiutati. Anche senza questi ordini la media resta negativa.
- **Fill eseguiti con il prezzo ancora dentro lo spread:** −1,40 bps in media. La perdita non viene solo da ordini «arrivati tardi»; sono avversi anche i fill puliti.

## 7. Diagnosi BID/ASK, momentum, flusso e imbalance (Q0, L = 105)

Gruppi definiti prima dei dati; AGAINST = sfavorevole al lato dell'ordine passivo.

| Variabile | Gruppo | Righe | Fill rate | Eventi / blocchi | 5 s dedup [IC95] | 1 s dedup [IC95] |
| --- | --- | --- | --- | --- | --- | --- |
| Lato | BID | 8.840 | 15,1 % | 190 / 26 | −2,44 [−4,78; +0,20] | −2,73 [−6,20; +0,16] |
| | ASK | 8.840 | 16,0 % | 271 / 28 | −1,19 [−3,30; +0,88] | −0,92 [−1,94; +0,25] |
| Momentum 1 s | AGAINST | 3.417 | 15,3 % | 139 / 27 | −1,66 [−3,79; +0,96] | −1,37 |
| | FLAT | 10.846 | 14,9 % | 121 / 27 | −2,36 [−4,38; −0,24] | −2,83 |
| | WITH | 3.417 | 18,0 % | 201 / 26 | −1,35 [−3,78; +0,42] | −1,17 |
| Momentum 5 s | AGAINST | 6.118 | 15,7 % | 162 / 26 | +0,07 [−1,50; +1,66] | −0,81 |
| | FLAT | 5.444 | 12,3 % | 59 / 22 | −2,77 [−6,31; −0,06] | −2,12 |
| | WITH | 6.118 | 18,4 % | 240 / 28 | −2,65 [−6,56; +0,65] | −2,12 |
| Flusso aggressivo 5 s | AGAINST | 4.045 | 17,0 % | 133 / 22 | +0,01 [−1,40; +1,26] | −0,59 |
| | NEUTRAL | 3.376 | 21,9 % | 99 / 24 | +0,24 [−1,90; +1,89] | −0,67 |
| | WITH | 4.045 | 14,9 % | 132 / 21 | **−5,04 [−11,8; +0,34]** | −3,85 |
| | NO_TRADES | 6.214 | 11,6 % | 97 / 26 | −1,53 [−2,94; −0,14] | −1,17 |
| Book imbalance 25 bps | AGAINST | 999 | 28,0 % | 43 / 9 | `INSUFFICIENT_EVIDENCE` | |
| | NEUTRAL | 15.682 | 14,7 % | 385 / 29 | −1,39 [−3,28; +0,40] | −1,24 |
| | WITH | 999 | 17,1 % | 33 / 6 | `INSUFFICIENT_EVIDENCE` | |
| Spread | 3–6 tick (6,7 bps) | 4.460 | 24,3 % | 174 / 28 | −2,48 [−4,12; −1,06] | −2,78 |
| | 7–9 tick (10,4 bps) | 8.422 | 15,1 % | 204 / 27 | −1,23 [−3,20; +0,76] | −1,40 |
| | ≥ 10 tick (14,5 bps) | 4.798 | 8,2 % | 83 / 16 | −1,26 [−6,24; +3,73] | +0,03 |
| Freshness | ≤ 100 ms | 8.160 | 16,9 % | 352 / 28 | −1,90 [−4,16; +0,22] | −1,69 |
| | 100–500 ms | 6.454 | 15,2 % | 86 / 24 | −1,29 [−3,00; +0,31] | −1,85 |
| | > 500 ms | 3.066 | 12,9 % | 23 / 18 | `INSUFFICIENT_EVIDENCE` | |

| Contrasto pre-registrato (5 s) | Differenza [IC95] | Differenzia? |
| --- | --- | --- |
| BID − ASK | −1,25 [−3,28; +0,77] | No |
| Momentum 1 s WITH − AGAINST | +0,31 [−1,20; +1,71] | No |
| Momentum 5 s WITH − AGAINST | −2,72 [−7,55; +1,42] | No |
| Flusso WITH − AGAINST | −5,05 [−11,6; +0,24] | No (il più vicino) |
| Book WITH − AGAINST | — | Gruppi insufficienti |
| Spread ≥ 10 − 3–6 | +1,22 [−3,13; +5,95] | No |
| Freshness ≤ 100 − > 500 ms | — | Gruppo > 500 insufficiente |

**Lettura, solo come associazione:**

- **Andamento ricorrente:** gli ordini decisi dopo un flusso o un movimento a 5 s **a favore** del proprio lato vengono eseguiti più spesso e peggio, mentre quelli dopo un flusso contrario hanno markout ≈ 0. È coerente con un'esecuzione al termine di una spinta, seguita da inversione.
- **Spread stretto (3–6 tick):** fill rate più alto e markout più negativo.
- **BID più avverso di ASK** nella sessione (−2,44 contro −1,19), ma la differenza non è significativa.
- **Nessuno di questi effetti supera l'IC,** e con 7 contrasti la soglia corretta sarebbe più severa.

## 8. Distribuzione delle perdite (461 eventi, Q0, L = 105)

**Forma della distribuzione:**

- **Centro:** mediana −0,66 [−1,97; +0,66], media −1,71.
- **Segno:** 52 % negativi, 3 % zero, 44 % positivi.
- **Code:** p5 −19,9, p1 −25,9 contro p95 +8,0, p99 +21,9. **La coda sinistra è più spessa.**
- **Peggiori 10 eventi:** −24,5…−29,9 bps, il 33 % della perdita totale. Diversi hanno valori identici: sono più prezzi o istanti di uno stesso salto.

**Robustezza, solo diagnostica** (accanto all'originale, non al posto):

- media senza i k eventi estremi per coda: −1,71 (k = 1), −1,72 (k = 5), −1,63 (k = 10);
- media winsorizzata al 5 %: −1,79.

**La perdita non dipende da pochi outlier:** è l'asimmetria di tutta la coda sinistra.

## 9. Eventi, fill, decisioni e capitale

**Perché −1,71 per evento ma −0,88 per fill.** Il markout dipende da quanti ordini ipotetici sovrapposti uno stesso evento riempie:

| Fill per evento | Eventi | Fill | Markout 5 s dedup [IC95] |
| --- | --- | --- | --- |
| 1 | 90 | 90 | −2,64 [−5,62; +0,52] |
| 2–5 | 153 | 460 | −2,46 [−4,95; −0,16] |
| 6–15 | 116 | 1.133 | −1,19 [−3,71; +0,76] |
| > 15 | 102 | **2.527** | −0,35 [−2,01; +1,36] |

**Le due unità contano eventi diversi:**

- **Eventi con molti fill:** un livello colpito mentre molti ordini consecutivi riposavano allo stesso prezzo, quindi un mercato calmo. Sono quasi neutri, ma valgono il 60 % dei fill: **la media per fill li sovrappesa.**
- **Eventi con pochi fill:** l'ordine era appena arrivato quando è passato un movimento veloce. Sono i più avversi.

**Unità per nozionale.** Pesa ulteriormente i fill parziali piccoli (quantità media 1,03 contro 2,64 dei fill pieni): fill pieni −1,98, parziali −1,56.

**Decisioni.** Con un fill rate del 15,6 % la perdita per decisione è −0,081 bps dell'ordine, piccola in assoluto ma stabilmente negativa.

**Capitale** (programma non sovrapposto, un ordine da 20 USDT per lato ogni 5 s):

- markout dedup −1,07 [−2,79; +0,54], 150 eventi;
- l'inventario non è controllato dal modello e raggiunge **~206 USDT** in valore assoluto, ben oltre un budget di 10 USDT.

**Nessun P&L implementabile.** Fee maker effettiva e costo d'uscita non verificati; un'uscita taker costerebbe 5 bps più metà spread.

## 10. Robustezza statistica

- **Blocchi:** 29 di 60 s in una sola sessione; IC larghi (±2 bps sulla media dedup).
- **Timing:** i risultati Q0 e L_p1 concordano nel segno. L_p1 è più ottimista (−1,25 contro −1,71 a 105 ms).
- **Fill pieni o parziali, lato e molteplicità:** il segno resta negativo in tutte le partizioni con evidenza sufficiente.
- **Contrasti:** 7 pre-registrati, nessuno significativo; il rischio di falsi positivi era dichiarato.
- **Dipendenza:** decisioni sovrapposte gestite con la deduplicazione e il bootstrap per blocchi; i markout a 1 e 5 s dello stesso evento non sono indipendenti.

## 11. Classificazione H1 / H2 / H3

| Condizione | Esito |
| --- | --- |
| H1: Δ per decisione L0 − L105 ≥ 50 % della perdita, IC > 0, con Q0 e L_p1 | **No** (3,6 % e 8,7 %; IC includono 0) |
| A L0 la media dedup 5 s resta < 0 con Q0 e L_p1 | **Sì** (−1,42 e −1,14) |
| Almeno un contrasto pre-decisione differenzia | **No** (il migliore: flusso −5,05 [−11,6; +0,24]) |
| **Classificazione** | **H3 — Inconclusive** |

**Lettura diagnostica:**

- **Contro H1, per la latenza d'arrivo:** anche il limite teorico di 0 ms, irraggiungibile, lascia la perdita quasi intatta.
- **Latenza informativa:** non identificabile.
- **H2:** il sintomo c'è (sfavorevole anche con tempi ottimistici), ma nessuna condizione osservabile prima della decisione distingue in modo affidabile i fill migliori.

Il quadro è più vicino a una **selezione avversa strutturale degli eventi che eseguono una quota passiva dentro lo spread** che a un problema di velocità. Non è una prova causale.

## 12. Un solo prossimo esperimento consigliato

**Replica fuori campione, offline, sulle catture ENA e BNB già acquisite in ER02E,** con le diagnostiche congelate di `lat02f.py`, nessuna nuova richiesta e un costo stimato di circa un'ora.

- **Ipotesi pre-registrate con la direzione osservata su INJ:**
  1. flusso a 5 s WITH − AGAINST < 0;
  2. momentum a 5 s WITH − AGAINST < 0;
  3. markout più negativo negli eventi con pochi fill (1–5) che in quelli con molti (> 15);
  4. la latenza d'arrivo 0 contro 105 ms recupera < 50 % della perdita per decisione;
  5. la variante `LIMIT_MAKER`-valid riduce la perdita.
- **Unità e varianti:** stesse unità, IC e soglie. La variante maker-valid diventa primaria, perché il motore congelato non rifiuta gli ordini incrociati.
- **Perché questo esperimento:** costa zero acquisizioni e triplica i dati sullo stesso orario. Distingue un meccanismo generale (verso H2) da un caso specifico di INJ (resta H3).

**Esiti e passi successivi:**

- **Se ENA e BNB replicano 1–3:** ha senso un esperimento di politica, cioè non quotare dopo spinte a favore. Va eseguito con un nuovo protocollo e una nuova sessione.
- **Se non replicano:** il passo successivo diventa una seconda sessione INJ in un orario diverso, per aumentare i blocchi.

**Limite:** è la stessa sessione e lo stesso regime orario, quindi è una replica fra mercati, non fra periodi.

---

Artefatti fuori dal repository: `stark_evidence/econ_research_02f/`:

- `PROTOCOL.md`;
- `lat02f.py`, `post02f.py`;
- `repro/`, `collaudo/`, `scenarios/` (8 scenari);
- `features.json`, `analysis.json`, `arrival_states.json`;
- hash in `pre_run.sha256` e `outputs.sha256` (29 file).

Non è stato avviato nient'altro.
