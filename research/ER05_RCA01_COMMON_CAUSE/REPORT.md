# ER05-RCA-01 — Analisi della causa comune: informazione di mercato, quote che invecchiano ed economia dell'esecuzione

**Stato: completato.**

- Classificazione preregistrata: **`INDEPENDENT_CAUSES_SUPPORTED`**.
- Prossimo esperimento: **`NEW-INDEPENDENT-CAPTURE`**.

Diagnosi retrospettiva su dati i cui risultati aggregati (E3B-4, EXE-01) erano già noti. Non è un esperimento indipendente né fuori
campione:

- una sola acquisizione E2A di due ore, quattro mercati;
- timing del venue dichiarato, non misurato;
- nessun replay, nessun ordine reale, nessuna modifica a Quote Engine, OMS, Risk, Accounting, PaperExchange, decoder, evidenze o
  strategia.

Documenti:

| Documento | Contenuto |
|---|---|
| [PROTOCOL.json](PROTOCOL.json) | SHA256 `de9cc194…53fb`, congelato prima dei risultati RCA |
| [RECONSTRUCTION_SPEC.md](RECONSTRUCTION_SPEC.md) | Specifica della ricostruzione temporale |
| [results/TABLES.md](results/TABLES.md) | Tabelle complete |
| [results/EVALUATION.json](results/EVALUATION.json) | Valori macchina, verdetti e mappa dei meccanismi |
| `results/runs/PRIMARY/*/ORDERS_RECON.csv` | Tabelle per ordine |
| `results/runs/PRIMARY/*/DECISIONS.csv` | Tabelle per decisione |

## Sintesi

1. **Nessuna causa comune dominante.** Le perdite osservate si spiegano con meccanismi diversi per mercato, che coesistono:
   - ETH: selezione avversa mentre la quota riposa;
   - APR e PAID: deriva dell'inventario in mercati in discesa;
   - SMART: impossibilità strutturale di vendere sotto il notional minimo, oltre a C e D.
2. **La "quota che invecchia" esiste, ma è soprattutto un prodotto dello scenario temporale fittizio.**
   - L'informazione locale ha in mediana 50–70 ms. All'arrivo al venue la quota è vecchia di circa 1250 ms, di cui circa 1150 sono
     ancoraggio e uscita dichiarati.
   - Lo spostamento tra decisione e arrivo, i reject maker e i buchi di ciclo di vita crescono con l'ancoraggio. ETH: reject
     9,0% → 14,3% → 20,7%, buchi 25% → 31% → 37% (T500 → T1000 → T2000).
   - La perdita per selezione di ETH (B) non cresce: −1,03 → −1,03 → −1,15 bps.
3. **La selezione avversa di ETH resiste a tutti i controlli che il dato permette.** Persiste con:
   - informazione fresca: deterioramento in book +1,16 bps [1,01; 1,28];
   - volatilità bassa: markout −1,31 bps [−1,67; −1,01];
   - nelle condizioni migliori insieme (fresca, quotazione continua, volatilità bassa o media): −1,46 bps [−1,91; −1,18].

   Avviene mentre la quota riposa: in media 1,02 bps dopo l'arrivo, contro 0,007 bps tra decisione e arrivo per gli ordini
   riempiti.
4. **Il ciclo di vita non amplifica la selezione.**
   - I trade nei buchi non differiscono in modo significativo dai trade coperti dello stesso lato e blocco (ETH +1,25 [−0,02;
     2,58]).
   - I fill degli ordini piazzati subito dopo un buco non sono peggiori degli altri (+0,02 [−0,16; 0,18]).
   - Questo indebolisce la motivazione di LIFECYCLE-01 data da EXE-01. Il segnale di EXE-01 era un markout assoluto dei buchi,
     non un confronto con periodi simili.
5. **Esito sulla prossima mossa.** Nessun intervento sulla politica ha una giustificazione più forte di un altro. La prossima
   informazione utile è un nuovo campione indipendente.

## 1. Metodo e input

- **Dati.** Le run E3B-4 PRIMARY (T1000), TIMING_FAST (T500) e TIMING_SLOW (T2000) dei quattro mercati, con hash verificati contro
  il protocollo EXE-01, e il catalogo del venue. FEE_STRESS non è usato.
- **Riuso.** Classificazioni e decomposizione A/B/C/D di EXE-01 (`analyse_run`) e helper E3B-4.
- **Copertura.** Ricostruiti 118 380 ordini (tutti i PLACE delle 12 run, nessuno escluso) e circa 7200 decisioni per run.
- **Costo.** 4 minuti per le 12 run; nessun replay.
- **Determinismo.** 32 file su 32 identici tra `PYTHONHASHSEED` 0 e 12345.

Tutte le invarianti passano in tutte le 12 run:

- ogni PLACE della traccia è in ORDERS e viceversa;
- decisione→arrivo è sempre 150 ms;
- l'età dell'informazione non è mai negativa (disponibilità causale);
- età venue all'arrivo = ancoraggio + 150 + età locale + termine R−S, con errore ≤ 1 ms su ogni ordine;
- ogni rifiuto ha margine di incrocio ≥ 0 sul top registrato da Paper, oppure motivo "livello opposto più recente";
- il deterioramento in book di ogni ordine riempito è esattamente −B per unità di EXE-01.

**Deviazioni dichiarate:**

1. **H4, regola mal formulata.** Il criterio (b) era bilaterale (|differenza| < 5 bps). La direzione osservata però è opposta a
   una correzione protettiva: quando l'inventario è alto i BID sono *più vicini* al mid (−24 bps APR, −55 PAID), probabilmente
   perché lo spread si comprime nelle fasi di discesa. Il verdetto preregistrato NOT_SUPPORTED resta, ma va letto così: la regola
   non coglie questa forma di mancato adattamento.
2. **Misura "cieca" di H4.** La quota di notional BID eseguita con un feedback precedente ancora pendente (61% APR, 68% PAID) è
   dominata da sweep nello stesso millisecondo. È una misura grezza del canale di ritardo, non una prova che il ritardo causi
   l'accumulo.
3. **Top all'arrivo.** Distanza dal touch e margine di incrocio all'arrivo usano il top registrato da Paper (quello che ha deciso
   il rifiuto). Il mid all'arrivo usa l'owned top, come da protocollo.
4. **Correlazioni di rango degeneri.** Dopo la prima lettura ho reso non valutabili le correlazioni con meno di tre valori
   distinti. Lo Stage D è solo descrittivo. Il ρ = −1,00 di APR tra ASK assente ed esposizione si basa su 2 blocchi su 24 non
   pari: non va letto.
5. **Terzili di deterioramento degeneri su ETH.** Il 49% degli ordini accettati ha deterioramento esattamente zero (mid
   invariato). Il terzile "HIGH" coincide quindi con "≥ 0" e quello medio è vuoto.
6. **Aggiunte dopo i primi risultati.** L'invariante dell'identità temporale e la frase sul regime nella mappa sono state aggiunte
   dopo i primi risultati. Nessuna soglia o regola di decisione è cambiata.

## 2. Stage A — Ricostruzione temporale

La sequenza in 14 passi è specificata in [RECONSTRUCTION_SPEC.md](RECONSTRUCTION_SPEC.md). Valori in ms, PRIMARY:

| Mercato | Età informazione locale (mediana / p90) | Variazione R−S (p10 / p90) | Età venue all'arrivo | Decisione→arrivo | Età in book (mediana) | Feedback | Feedback→decisione successiva |
|---|---|---|---:|---:|---:|---:|---:|
| APR | 71 / 207 | −55 / +44 | 1250 | 150 | 1050 | 500 | 513 |
| PAID | 56 / 97 | −48 / +42 | 1233 | 150 | 1050 | 500 | 707 |
| SMART | 57 / 248 | −48 / +35 | 1242 | 150 | 1050 | 500 | 601 |
| ETH | 52 / 100 | −54 / +39 | 1256 | 150 | 1050 | 500 | 471 |

Statuto di ciascuna grandezza:

- **Identificate dai dati.** L'età dell'informazione nel clock locale e la variazione R−S, ma la seconda solo come variazione: non
  separa rete, offset e deriva.
- **Dipendenti dallo scenario.** Età venue all'arrivo, intervallo decisione→arrivo, età in book, ritardo del feedback. In
  particolare l'età venue all'arrivo è per il 92% ancoraggio e uscita dichiarati.

Il feedback è disponibile per la decisione successiva entro circa 0,5–0,7 s.

## 3. Stage B — Deterioramento della quota, su tutti gli esiti

Medie in bps, PRIMARY. Deterioramento > 0 vuol dire che la quota è diventata meno conveniente per Stark tra decisione e arrivo. Il
deterioramento in book è il movimento avverso dall'arrivo alla fine o al fill. Tabella completa in TABLES §3.

| Mercato | Esito | Ordini | Deterioramento decisione→arrivo | Variazione di competitività | Deterioramento in book | Età in book (ms) |
|---|---|---:|---:|---:|---:|---:|
| ETH | rifiutati | 1140 | 1,250 | +1,30 | — | — |
| ETH | non riempiti | 5686 | −0,230 | −0,25 | −0,318 | 2834 |
| ETH | parziali | 172 | 0,017 | +0,02 | 0,706 | 4783 |
| ETH | riempiti | 960 | 0,007 | +0,01 | 1,018 | 4127 |
| SMART | rifiutati | 222 | 27,4 | +40,1 | — | — |
| SMART | riempiti | 15 | 1,7 | +1,5 | 0,6 | 3169 |
| APR | rifiutati | 5 | 158,8 | +195,1 | — | — |
| APR | riempiti | 12 | 24,4 | +27,0 | 29,7 | 496 |
| PAID | riempiti | 8 | 0,6 | +0,3 | 5,3 | 2579 |

Cosa si vede:

- **Rifiutati.** Sono gli ordini contro cui il mercato si è mosso prima dell'arrivo: deterioramento alto e competitività
  aumentata fino all'incrocio. Su ETH la differenza rispetto agli accettati vale +1,44 bps [1,18; 1,76].
- **Riempiti.** Su ETH arrivano quasi intatti (0,007 bps). Il danno avviene dopo l'arrivo, mentre riposano più a lungo dei non
  riempiti (4,1 s contro 2,8). È la firma dell'esposizione in book, non dell'informazione vecchia all'invio.
- **Non riempiti.** Il mercato si è allontanato (deterioramento negativo): quote meno competitive, quindi non eseguite.
- **APR.** È l'unico mercato in cui i fill arrivano già deteriorati (24 bps), ma con soli 23 ordini riempiti.
- **Selezione da condizionamento.** Analizzare solo i fill nasconderebbe che il gruppo più numeroso (non riempiti) ha
  deterioramento di segno opposto.

## 4. Stage C — Ipotesi H1–H7

Ogni verdetto è l'applicazione meccanica del protocollo ([evaluate.py](evaluate.py)). IC 95% da bootstrap a blocchi di 300 s.

**H1 — Freschezza dell'informazione: NOT_EVALUABLE.**

| Voce | Contenuto |
|---|---|
| A favore | SMART: reject +1,0 punti percentuali nel terzile più vecchio [0,3; 1,7]; PAID +0,11 punti [0,04; 0,19] |
| Contro | ETH: deterioramento *minore* nel terzile più vecchio (−0,09 bps [−0,17; −0,01]); nessuna correlazione età–deterioramento (ρ tra −0,03 e −0,01 in tutti i mercati) |
| Dimostrato | La variazione di freschezza osservabile (decine di ms) non ha un effetto economico rilevabile |
| Non osservabile | L'effetto di una latenza reale diversa: l'unica variazione grande è l'ancoraggio fittizio |
| Falsificazione | Riuscita in parte: nessuna differenza utile tra terzili, mentre lo scenario spiega lo spostamento |

**H2 — Esposizione all'esecuzione: SUPPORTED** (solo ETH valutabile).

| Voce | Contenuto |
|---|---|
| A favore | ETH, 387 fill con informazione fresca: deterioramento in book +1,16 [1,01; 1,28], markout −1,38 [−1,84; −0,92] |
| Contro | Altri mercati: 4–11 fill freschi, non valutabili |
| Dimostrato | Su ETH la selezione avversa non richiede informazione vecchia |
| Non osservabile | Se un fill reale sarebbe avvenuto nello stesso momento |
| Falsificazione | Fallita: con informazione fresca la selezione resta |

**H3 — Amplificazione del ciclo di vita: NOT_SUPPORTED.**

| Voce | Contenuto |
|---|---|
| A favore | I rifiutati erano più deteriorati degli accettati: ETH +1,44, SMART +27,7, entrambi con IC sopra zero. La sequenza deterioramento → reject → cooldown è un meccanismo software |
| Contro | Trade nei buchi meno trade coperti: APR +3,4 [−10,3; 5,7], PAID +31 [−19; 76], SMART −15,1 [−32,1; 1,7], ETH +1,25 [−0,02; 2,58]; nessun IC sopra zero. Fill dopo un buco contro fill continui su ETH: +0,02 [−0,16; 0,18] |
| Dimostrato | Il ciclo di vita produce assenza, ma questa assenza non seleziona flussi diversi da quelli dei periodi coperti |
| Non osservabile | Cosa avremmo eseguito se presenti, perché richiede un replay controfattuale |
| Falsificazione | Riuscita |

**H4 — Feedback d'inventario: NOT_SUPPORTED** secondo la regola, con la riserva della deviazione 1.

| Voce | Contenuto |
|---|---|
| A favore | La detenzione (D) pesa il 56% dei termini negativi in APR e il 43% in PAID. Con l'inventario alto i BID non si allargano, anzi si stringono |
| Contro | Il rapporto d'inventario precede una quota *minore* di BID nei fill dei 60 s successivi (ρ −0,36 APR, −0,73 PAID): i vincoli di capitale agiscono. Il feedback arriva entro la decisione successiva |
| Dimostrato | Con skew zero (configurazione congelata) le quote non reagiscono all'inventario: è un meccanismo software, non un'ipotesi |
| Non osservabile | Se un adattamento diverso avrebbe ridotto la perdita: replay richiesto, e INV-01 suggerisce di no per lo skew simmetrico |
| Falsificazione | Ambigua per la regola bilaterale |

**H5 — Regime di mercato come causa dominante: NOT_SUPPORTED.**

| Voce | Contenuto |
|---|---|
| A favore | APR: blocchi in discesa associati ad aumento dell'esposizione (ρ −0,48 su 24 blocchi). ETH e SMART: la variazione realizzata va con reject (ρ 0,80 su ETH) e cancellazioni (0,60–0,83) |
| Contro | ETH: markout negativo anche nel terzile di volatilità bassa (−1,31 [−1,67; −1,01]), media −1,30, alta −1,42. SMART: volatilità bassa positiva (+5,2 [2,2; 16,2]) ma alta non significativa |
| Dimostrato | Il regime modula reject e attività dell'OMS, ma non spiega la selezione di ETH |
| Non osservabile | Il comportamento in regimi non presenti nella sessione |
| Falsificazione | Riuscita su ETH |

**H6 — Edge strutturale negativo: SUPPORTED** (solo ETH valutabile).

| Voce | Contenuto |
|---|---|
| A favore | 123 fill ETH nelle condizioni migliori: −1,46 bps [−1,91; −1,18]. EXE-01: il gap di ETH vale 90 volte il mezzo spread |
| Contro | Negli altri mercati le condizioni migliori contano 3–9 fill, non valutabili |
| Dimostrato | Nella sessione la politica su ETH perde anche quando informazione, ciclo di vita e regime sono favorevoli |
| Non osservabile | Se vale in altre sessioni e con esecuzione reale |
| Falsificazione | Fallita |

**H7 — Nessuna causa comune: SUPPORTED.**

| Voce | Contenuto |
|---|---|
| A favore | Componente dominante diversa: ETH B, APR D, PAID C, SMART D. Nessuna di H1, H2, H3, H5 è supportata in tutti i mercati |
| Contro | In tutti i mercati i fill avvengono dopo movimenti avversi (B < 0, EXE-01), ma con peso molto diverso |
| Dimostrato | Non c'è un singolo meccanismo valutabile ovunque |
| Non osservabile | Se con più dati APR, PAID e SMART mostrerebbero la stessa selezione di ETH (oggi 23–93 ordini riempiti) |

## 5. Stage D — Relazioni tra meccanismi

ρ di Spearman, descrittivo, su 24 blocchi da 300 s; tabella completa in TABLES §6.

| Relazione | Risultato | Tipo |
|---|---|---|
| Età informazione → reject o deterioramento | assente: ρ circa 0 su tutti gli ordini | — |
| Deterioramento all'arrivo → fill | su ETH gli ordini con deterioramento ≥ 0 si riempiono nel 22,9% dei casi, gli altri nel 3,9%; quota THROUGH invariata (97%) | **associazione ordinata nel tempo**: l'arrivo precede il fill |
| Età della quota → markout | ETH: −1,22 / −1,28 / −1,42 per terzile di età al fill; la selezione non dipende da quanto a lungo la quota è rimasta in book | — |
| Movimento di mercato → cancellazioni | ρ 0,34–0,83 | i mercati veloci richiedono più replace |
| Reject → copertura | ρ con la quota dei buchi 0,81 (ETH) e 0,70 (SMART) | **meccanismo software**: reject → cooldown 5 s → buco |
| ASK assente → accumulo | non valutabile per blocco (APR degenere); a livello di sessione è un meccanismo software: zero base iniziale e notional minimo tolgono l'ASK (EXE-01: 47% / 26% / 61% dei trade lato ASK) | — |
| Inventario → asimmetria di esecuzione | ρ da −0,15 a −0,73: più inventario precede meno fill BID | **associazione ordinata nel tempo**: i vincoli frenano l'accumulo ma non lo invertono |
| Regime → gravità | variazione realizzata ↔ reject: 0,80 ETH, 0,48 APR; ↔ B: −0,18 ETH, 0,51 PAID (10 blocchi) | — |

Le relazioni dei blocchi sono associazioni su 24 blocchi, non effetti causali. Nessuna viene sommata alle altre come perdita: la
decomposizione esatta resta quella di EXE-01. Il deterioramento è una grandezza per unità prima dell'arrivo, fuori da
quell'identità. Il deterioramento in book coincide con −B e non vi si aggiunge.

## 6. Stage E — Controlli e falsificazione

| Controllo | Esito |
|---|---|
| Esiti con deterioramento piccolo e grande | i fill ETH arrivano con deterioramento circa zero: la selezione avviene dopo |
| Selezione con informazione fresca | persiste (H2) |
| Reject concentrati su grandi spostamenti | sì, per costruzione: margine di incrocio ≥ 0. La frequenza cresce con l'ancoraggio (scenario) |
| Buchi di ciclo di vita contro periodi attivi simili | nessuna differenza significativa (H3) |
| Markout negativi in regimi calmi | sì su ETH (H5 falsificata come causa dominante) |
| Accumulo con feedback disponibile prima della decisione successiva | sì: il feedback arriva in circa 0,5–0,7 s, ma APR e PAID restano esposti fino a fine sessione (residui E3B-4: 777 e 263 USDT) |
| Sensibilità T500, T1000, T2000 | reject e buchi monotoni nell'ancoraggio; B di ETH stabile; APR e PAID cambiano molto (P&L APR −38 / −25 / −65) perché le storie del ciclo chiuso divergono |

## 7. Stage F — Mappa dei meccanismi

Il grafico è in [results/MECHANISM_MAP.svg](results/MECHANISM_MAP.svg).

| Collegamento | Classificazione |
|---|---|
| Ancoraggio dichiarato → spostamento decisione→arrivo | SOFTWARE_CAUSAL_MECHANISM, SCENARIO_DEPENDENT |
| Spostamento verso la quota → reject maker | TEMPORALLY_ORDERED_ASSOCIATION, SOFTWARE_CAUSAL_MECHANISM, SCENARIO_DEPENDENT |
| Reject → cooldown → buco di ciclo di vita | SOFTWARE_CAUSAL_MECHANISM, SCENARIO_DEPENDENT |
| Buco → perdita di flusso favorevole (amplificazione) | **CONTRADICTED** |
| Età locale dell'informazione → deterioramento o reject | NOT_EVALUABLE (segni misti, effetti trascurabili) |
| Esposizione in book → B → markout dopo il fill (ETH) | TEMPORALLY_ORDERED_ASSOCIATION, REAL_WORLD_EVIDENCE_REQUIRED |
| Zero base iniziale + notional minimo → ASK assente → nessun riciclo | SOFTWARE_CAUSAL_MECHANISM |
| Fill BID in discesa → esposizione persistente → D (APR, PAID) | TEMPORALLY_ORDERED_ASSOCIATION, COUNTERFACTUAL_REPLAY_REQUIRED |
| Regime → tutti gli effetti | **CONTRADICTED** come causa unica (ETH) |

## LA DOMANDA DELLA CAUSA COMUNE

1. **C'è evidenza di un meccanismo comune dominante?** No.
2. **Se sì, quale e per quali mercati?** Non c'è. Il candidato più naturale, la quota che invecchia tra informazione e arrivo,
   spiega bene i reject e i buchi di ciclo di vita, ma non le perdite: su ETH i fill arrivano intatti e si deteriorano mentre
   riposano; su APR e PAID le perdite vengono dalla detenzione e dal movimento dopo il fill.
3. **Quali osservazioni la contraddicono?**
   - Il B di ETH è stabile tra T500 e T2000 (−1,03 / −1,03 / −1,15) mentre spostamento e reject raddoppiano.
   - La selezione persiste con informazione fresca e in regimi calmi.
   - I buchi di ciclo di vita non differiscono dai periodi coperti.
   - L'età locale dell'informazione non ha effetto.
   - Le componenti dominanti differiscono per mercato.
4. **Quanto della spiegazione dipende dallo scenario temporale fittizio?**
   - Tutta la parte "quota che invecchia prima dell'arrivo": spostamento, reject, cooldown, buchi. Il 92% dell'età venue all'arrivo
     è ancoraggio e uscita dichiarati, e reject e buchi crescono con l'ancoraggio.
   - Non dipende dallo scenario la selezione di ETH in book (B): né per segno né per grandezza.
   - Non dipendono dallo scenario il segno delle perdite di APR e PAID e il meccanismo d'inventario. Le loro grandezze sì, perché
     le storie divergono.
5. **Quali problemi sono dimostrabilmente indipendenti?**
   - L'ASK assente per base zero e notional minimo (meccanismo software, indipendente dal timing).
   - La selezione in book di ETH, che resta quando informazione, ciclo di vita e regime sono favorevoli.
   - La sequenza reject → cooldown → buco, che è uno scenario-artefatto senza effetto selettivo dimostrato.
   - La deriva d'inventario di APR e PAID, legata al regime in discesa (associazione).
6. **Cosa non si può stabilire con E2A?**
   - Latenza unidirezionale e offset reali del clock.
   - Tempi di esecuzione della depth.
   - Posizione reale in coda e fill at-price reali.
   - Impatto dei nostri ordini.
   - Se il ciclo di vita, con presenza reale, avrebbe prodotto fill migliori.
   - Se l'edge negativo di ETH vale fuori da queste due ore e da questo regime.
   - Per APR, PAID e SMART, troppi pochi fill per la maggior parte dei test (23–93 ordini riempiti).
7. **Un intervento sulla causa comune è più giustificato di un cooldown o di un aggiustamento d'inventario isolati?** No.
   - Non esiste una causa comune su cui intervenire.
   - Il cooldown isolato perde la sua giustificazione: H3 è contraddetta e la frequenza dei buchi è uno scenario-artefatto.
   - L'aggiustamento d'inventario resta plausibile per APR e PAID, ma senza supporto della regola H4. Lo skew simmetrico ha già
     peggiorato (INV-01), e testarlo sulla stessa sessione in discesa rischia di adattarsi al regime.
   - Questo corregge la raccomandazione di EXE-01 (`PRIORITIZE_ORDER_LIFECYCLE_EXPERIMENT`). EXE-01 vedeva un markout assoluto
     favorevole nei buchi; il confronto appaiato di RCA-01 mostra che non è diverso dai periodi coperti.
8. **Qual è il prossimo singolo esperimento?** **`NEW-INDEPENDENT-CAPTURE`**, scelto dalla riga 5 della tabella preregistrata.

**Classificazione finale: `INDEPENDENT_CAUSES_SUPPORTED`.** Riguarda l'ipotesi esplicativa, non la redditività.

## 8. Stage G — Il prossimo esperimento: NEW-INDEPENDENT-CAPTURE

| Voce | Contenuto |
|---|---|
| Ipotesi esatta | La selezione avversa in book di ETH, cioè il markout a 5 s negativo nelle condizioni migliori, non è specifica della sessione E2A. Si ripresenta in almeno due nuove sessioni indipendenti, di cui almeno una in un regime non in discesa. Per APR e PAID, l'accumulo si ripresenta solo nei regimi in discesa |
| Intervento minimo | Nessuna modifica di strategia o codice. Nuove acquisizioni pubbliche passive con la stessa pipeline E2A (stesso coorte più eventuali mercati scelti prima di vedere i dati), poi le stesse pipeline E3B-4, EXE-01 e RCA-01 invariate |
| Baseline congelata | Configurazione della strategia E3B-4 e scenario T1000 (con T500 e T2000 come sensibilità), protocolli RCA-01 ed EXE-01 invariati e preregistrati per i nuovi dati |
| Endpoint primari | (1) markout a 5 s dei fill ETH nelle condizioni migliori (IC a blocchi), per sessione; (2) B per unità di turnover di ETH per sessione; (3) per i mercati di inventario, quota di D nei termini negativi in funzione della deriva della sessione |
| Effetti negativi | Tempo e disco (circa 3 GB di catalogo per due ore di cattura) e un ritardo nel lavoro sulla politica. Nessun rischio di capitale |
| Durata attesa | Almeno due catture da 2 h; catalogo e replay circa 1 h per ETH e circa 15 min per gli altri mercati per sessione; analisi pochi minuti |
| Cosa la falsificherebbe | Un markout nelle condizioni migliori con IC sopra zero in una nuova sessione, o B di ETH non negativo. In quel caso l'edge negativo di questa sessione era specifico del regime, e un esperimento di politica (quote quality o ciclo di vita) torna giustificato |
| Cosa resta inosservabile | Esecuzione reale (coda, fill at-price, impatto), latenza reale, offset del clock. Una nuova cattura non li risolve: servirebbe una validazione dell'esecuzione separata, mai trading reale su questa base |

## 9. Limiti

- **Una sola cattura di due ore.** Circa 24 blocchi per mercato. Migliaia di ordini non sono esperimenti indipendenti.
- **Timing fittizio.** Ogni grandezza che mescola tempo locale e tempo venue dipende dallo scenario. T500 e T2000 sono storie
  diverse del ciclo chiuso, non campioni.
- **Pochi fill fuori da ETH.** APR, PAID e SMART hanno pochi fill: H2 e H6 sono valutabili solo su ETH.
- **Nessuna correzione per confronti multipli.** I verdetti sono descrittivi.
- **Il modello di fill di EXE-01 resta quello.** Pessimista sui fill at-price, ottimista sugli incroci senza print.
