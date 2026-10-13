# Economic Research 03 — Out-of-Sample Replication & Economic Robustness

**H1 ENA/BNB: `REPLICATED_WITHIN_TESTED_MODELS`.** Le classificazioni per simbolo e le condizioni di disponibilità sono sotto. INJ è una verifica secondaria di direzione/precisione; nessuna prova di equivalenza dall’inconclusività.
**Questi valori sono markout e controfattuali; non P&L netto realizzabile o redditività live.**

## Disegno e riproducibilità

Una sessione pubblica indipendente di 30 minuti, mattina del 13 ottobre, confrontata con ER02E serale del 12 ottobre. PolicyA at-touch, nominale20USDT, grid200ms, route65ms, place40/ack70 dal submit, lifetime4600ms, cancel30/effective60 dal submit, Q0 upper proprio, mid ticker futuro, MAKER_VALID e native matching invariati. Nessun parameter tuning o nuova strategia.
Freeze: 2026-10-13T08:01:33.962065+00:00, prima di ogni outcome indipendente. Test:5 qualifier,12 Audit04,1 test runner su tutti i campi delle decisioni e36 righe campionate. Replay completo storico: 214,776 righe esatte; nuovo replay: 214,512 righe con invarianti su quantità/causalità, seed/ahead e controlli full/projection.
Suite produttiva corrente:3437 test,2 FAIL e6 ERROR storici,0 skip; stessi nomi/traceback Audit04, zero nuove regressioni. Codice produttivo e test precedenti invariati. Loader e replay legacy usano code object originali in namespace privati; osservatori passivi non alterano matching.
Statistica principale:blocchi60s del D serializzato,2000 draws,seed9,IC95. Differenze fra modelli appaiate; fra sessioni bootstrap indipendente seed9/10. Correzione Bonferroni H1 (4 co-primarie ENA/BNB) con IC98,75% aggiuntivi; H2/H3 nominali secondarie. Nessuna intersezione di IC marginali usata come test.

## H1 — Primarie SNAPSHOT_CONSISTENT

| Simbolo | Originale bps/decisione [IC95] | Nuova bps/decisione [IC95] | Originale dedup5s [IC95] | Nuovo dedup5s [IC95] | Stato |
|---|---:|---:|---:|---:|---|
| ENA | -0.184003 [-0.307908; -0.079482] | -0.363568 [-0.522536; -0.230835] | -1.763346 [-2.817449; -0.604189] | -1.972968 [-2.660205; -1.279557] | REPLICATED_WITHIN_TESTED_MODELS |
| BNB | -0.077954 [-0.104105; -0.051314] | -0.143835 [-0.197112; -0.093406] | -0.707340 [-0.952661; -0.454516] | -0.529443 [-0.779821; -0.255337] | REPLICATED_WITHIN_TESTED_MODELS |
| INJ | -0.035770 [-0.185252; +0.120938] | -0.179995 [-0.335513; -0.023909] | -0.995710 [-3.010848; +0.904496] | -1.249664 [-2.237518; -0.126318] | NOT_IDENTIFIABLE |

Conferma congiunta familywise nel modello primario: True. Questa è separata dalla robustezza fra tutti i modelli. INJ: direzione secondaria NEGATIVE; vedere entrambe le primarie e gli IC.

| Simbolo | Δ nuova−originale decisione [IC95 indipendente] | Δ dedup5s [IC95 indipendente] | Blocchi originali/nuovi dedup |
|---|---:|---:|---:|
| ENA | -0.179565 [-0.368826; +0.005416] | -0.209621 [-1.574885; +1.045451] | 29/30 |
| BNB | -0.065881 [-0.126528; -0.011348] | +0.177897 [-0.180878; +0.560426] | 29/30 |
| INJ | -0.144224 [-0.366502; +0.089867] | -0.253954 [-2.497980; +2.120681] | 29/31 |

## Tutti i modelli

| Simbolo | Modello | Decisioni | Eventi dedup / blocchi | Fill rate totali | Dedup5s [IC95] | Decisione [IC95] | Missing5s |
|---|---|---:|---:|---:|---:|---:|---:|
| ENA | BASELINE | 17878 | 1110/30 | 20.439% | -1.971144 [-2.659151; -1.276184] | -0.363152 [-0.521011; -0.230835] | 0 |
| ENA | CONTINUITY_V1 | 17878 | 1112/30 | 20.450% | -1.972968 [-2.660205; -1.279557] | -0.363568 [-0.522536; -0.230835] | 0 |
| ENA | SNAPSHOT_CONSISTENT | 17878 | 1112/30 | 20.450% | -1.972968 [-2.660205; -1.279557] | -0.363568 [-0.522536; -0.230835] | 0 |
| ENA | SNAPSHOT_NATIVE_PRIORITY | 17878 | 1112/30 | 20.450% | -1.972968 [-2.660205; -1.279557] | -0.363568 [-0.522536; -0.230835] | 0 |
| BNB | BASELINE | 17874 | 1642/30 | 22.838% | -0.541908 [-0.799579; -0.247606] | -0.143473 [-0.197011; -0.092168] | 0 |
| BNB | CONTINUITY_V1 | 17874 | 1725/30 | 26.849% | -0.527130 [-0.775712; -0.254361] | -0.140511 [-0.193603; -0.090429] | 0 |
| BNB | SNAPSHOT_CONSISTENT | 17874 | 1710/30 | 26.441% | -0.529443 [-0.779821; -0.255337] | -0.143835 [-0.197112; -0.093406] | 0 |
| BNB | SNAPSHOT_NATIVE_PRIORITY | 17874 | 1710/30 | 26.441% | -0.529443 [-0.779821; -0.255337] | -0.143835 [-0.197112; -0.093406] | 0 |
| INJ | BASELINE | 17876 | 755/31 | 16.497% | -1.000886 [-1.981231; +0.148227] | -0.166710 [-0.324813; -0.006923] | 0 |
| INJ | CONTINUITY_V1 | 17876 | 764/31 | 16.743% | -0.990701 [-1.962769; +0.143842] | -0.164356 [-0.322388; -0.005826] | 0 |
| INJ | SNAPSHOT_CONSISTENT | 17876 | 715/31 | 16.184% | -1.249664 [-2.237518; -0.126318] | -0.179995 [-0.335513; -0.023909] | 0 |
| INJ | SNAPSHOT_NATIVE_PRIORITY | 17876 | 741/31 | 16.413% | -1.112754 [-2.082155; +0.016387] | -0.174386 [-0.331357; -0.016477] | 0 |

## H2 — Impatto del modello

| Simbolo | SC−BASELINE decisione [IC95 appaiato] | SC−BASELINE dedup5s [IC95 appaiato] | Recupero nominale della perdita BASELINE |
|---|---:|---:|---:|
| ENA | -0.000415 [-0.001307; +0.000000] | -0.001824 [-0.007239; +0.000000] | -0.11% |
| BNB | -0.000362 [-0.019948; +0.018967] | +0.012465 [-0.021148; +0.057166] | -0.25% |
| INJ | -0.013284 [-0.033773; +0.004590] | -0.248778 [-0.378619; -0.106519] | -7.97% |

Materialità Audit04: almeno50% della perdita BASELINE negativa con ICΔ che esclude0, oppure cambia conclusione di segno/IC. Ratio instabile se BASELINE non ha perdita identificata; nessuna equivalenza inferita da Δ non significativo.
La matrice di tutti i6 contrasti fra modelli è in supplemental_sensitivity.json: diagnostica esplorativa creata dopo il freeze principale, con gli stessi metodi congelati, separata dai risultati confermativi. Include SC−CONTINUITY e NATIVE_PRIORITY−SC; nessun prezzo o parametro cambiato.

| Simbolo | NATIVE_PRIORITY−SC decisione [IC95] (diagnostica) | SC−CONTINUITY decisione [IC95] (diagnostica) |
|---|---:|---:|
| ENA | +0.000000 [+0.000000; +0.000000] | +0.000000 [+0.000000; +0.000000] |
| BNB | +0.000000 [+0.000000; +0.000000] | -0.003324 [-0.007628; -0.000034] |
| INJ | +0.005609 [-0.003742; +0.015700] | -0.015639 [-0.034369; -0.001067] |

## H3 — Cause native e toxicity

| Simbolo, SC | Record/eventi at-price | Record/eventi trade-through | Markout5s at-price [IC95] | Markout5s through [IC95] | Δ through−at-price [IC95] | Collisioni native / esito |
|---|---:|---:|---:|---:|---:|---|
| ENA | 994/227 | 4866/897 | -0.014053 [-0.947362; +0.832609] | -2.482977 [-3.132523; -1.775748] | -2.468924 [-3.178443; -1.778302] | 12 / NOT_IDENTIFIABLE |
| BNB | 2850/533 | 5823/1198 | -0.004885 [-0.180074; +0.166703] | -0.772282 [-1.041103; -0.452713] | -0.767397 [-0.992058; -0.513920] | 21 / NOT_IDENTIFIABLE |
| INJ | 1620/243 | 3064/489 | +1.249080 [+0.554729; +1.992992] | -2.383229 [-3.502901; -0.882412] | -3.632309 [-4.532346; -2.560002] | 17 / NOT_IDENTIFIABLE |

ENA, riferimento nativo originale: Δ=-2.272449, IC95=[-4.064365419842362, -0.011654885879275101], collisioni=7; le medie/IC per classe sono state riprodotte esattamente da Audit04.

BNB, riferimento nativo originale: Δ=-0.603316, IC95=[-0.9278207563355886, -0.2844651978790966], collisioni=9; le medie/IC per classe sono state riprodotte esattamente da Audit04.

INJ, riferimento nativo originale: Δ=-2.797253, IC95=[-4.428812586694273, -0.9316804124929314], collisioni=8; le medie/IC per classe sono state riprodotte esattamente da Audit04.

Le frequenze sono per record nativo; gli eventi filtrati per classe possono sovrapporsi quando l’unità storica (side,ms,price) raccoglie cause diverse. In quel caso H3 event-level è NOT_IDENTIFIABLE come preregistrato, anche se il contrasto descrittivo ha un IC nominale negativo. Non è una sequenza wire osservata né prova di prevedibilità prima della decisione. Nessun filtro ex-post.

## Secondarie e programma stride5s

| Simbolo, SC | Maker-valid / CROSSED | UNKNOWN / L2 positiva | Opportunità records/distinte | Dedup1s [IC95] | Notional5s [IC95] | Fill records / parziali Decimal |
|---|---:|---:|---:|---:|---:|---:|
| ENA | 17766/112 | 3/13200 | 41/4 | -1.929975 [-2.315864; -1.562948] | -1.998318 [-2.713323; -1.345595] | 5860/740 |
| BNB | 17576/298 | 2/12895 | 351/34 | -0.388514 [-0.544557; -0.230878] | -0.633447 [-0.843569; -0.425194] | 8673/1318 |
| INJ | 17824/52 | 14/14646 | 512/67 | -0.849888 [-1.685607; -0.071679] | -1.324014 [-2.490941; -0.177449] | 4684/921 |

ENA, fill quantity quantili (base units): `{"p10": 11.17, "p50": 46.32, "p90": 91.84, "p99": 92.23, "n": 5860}`; maker-valid fill rate 20.579% su 17766 decisioni; totale su 17878. UNKNOWN cause: `{"BROKEN_CONTINUITY": 3}`. Stato all’arrivo, quantitàL2 realmente positiva e knowledge del modello sono distinti.

BNB, fill quantity quantili (base units): `{"p10": 0.0029, "p50": 0.0108, "p90": 0.0268, "p99": 0.0268, "n": 8673}`; maker-valid fill rate 26.889% su 17576 decisioni; totale su 17874. UNKNOWN cause: `{"BROKEN_CONTINUITY": 2}`. Stato all’arrivo, quantitàL2 realmente positiva e knowledge del modello sono distinti.

INJ, fill quantity quantili (base units): `{"p10": 0.3, "p50": 1.02, "p90": 2.48, "p99": 2.49, "n": 4684}`; maker-valid fill rate 16.231% su 17824 decisioni; totale su 17876. UNKNOWN cause: `{"BROKEN_CONTINUITY": 2, "AMBIGUOUS_SAME_MS": 12}`. Stato all’arrivo, quantitàL2 realmente positiva e knowledge del modello sono distinti.

| Simbolo, programma SC | Decisioni stride | Fill rate | Dedup5s [IC95] | Decisione [IC95] |
|---|---:|---:|---:|---:|
| ENA | 716 | 20.531% | -2.240074 [-3.130899; -1.356849] | -0.391282 [-0.564396; -0.229119] |
| BNB | 716 | 25.559% | -0.475002 [-0.695601; -0.270122] | -0.114646 [-0.163539; -0.068870] |
| INJ | 716 | 15.782% | -0.920157 [-2.204731; +0.312705] | -0.146980 [-0.325987; +0.041970] |

Il programma conserva stride5s per lato; le simulazioni200ms sovrapposte non sono un programma eseguibile e non se ne somma il risultato come P&L. Anche stride non integra inventario, capitale, accounting, fee o liquidazione.

## Disponibilità, precisione e review

Fill con benchmark5s mancante per modello: `{"ENA": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}, "BNB": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}, "INJ": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}}`. La formula legacy imputa questi missing a0: i numeri machine-readable di compatibilità sono marcati per_decision_confirmatory_available=false dove applicabile, e qui non sono usati come conferma o confronto economico identificato. Dedup riporta n/missing; non sostituisce il mid con microprice.
Diagnostica secondaria su rounding di partial-fill: `{"ENA": {"BASELINE": 177, "CONTINUITY_V1": 177, "SNAPSHOT_CONSISTENT": 177, "SNAPSHOT_NATIVE_PRIORITY": 177}, "BNB": {"BASELINE": 318, "CONTINUITY_V1": 415, "SNAPSHOT_CONSISTENT": 373, "SNAPSHOT_NATIVE_PRIORITY": 373}, "INJ": {"BASELINE": 188, "CONTINUITY_V1": 196, "SNAPSHOT_CONSISTENT": 164, "SNAPSHOT_NATIVE_PRIORITY": 193}}`. I conteggi Decimal sopra sono una diagnostica di precisione aggiunta dopo freeze; non alterano primarie/script congelati. Valori float originali restano nei JSON e le discrepanze in adversarial_checks.json.
Campione: circa30 blocchi per sessione, dipendenza temporale, eventi deduplicati ancora controfattuali e due soli regimi. Le decisioni200ms non sono osservazioni indipendenti. IC nominaliH2/H3 e molti confronti; giudiziofamilywise limitato alla famigliaH1. Mancata significatività non prova equivalenza.
Integrity, source preservation e review completa in ER03_DATA_QUALIFICATION, ER03_LIMITATIONS, ER03_ADVERSARIAL_REVIEW ed ER03_DECISION; risultati completi machine-readable in results.json/csv, nativeH3 storica e supplemental_sensitivity. Nessun ordine live, nessuna nuova policy o modifica produttiva.

## Interpretazione dei risultati osservati

**H1:** ENA e BNB sono `REPLICATED_WITHIN_TESTED_MODELS`: entrambe le primarie hanno IC95 interamente negativi in ciascuno dei quattro modelli. Anche le quattro co-primarie del modello SNAPSHOT_CONSISTENT restano negative con IC98,75% Bonferroni. La replica riguarda il segno entro questi modelli e queste due finestre, non equivalenza di ampiezza o P&L live.

Con SNAPSHOT_CONSISTENT, ENA passa da −0,184003 a −0,363568 bps/decisione; BNB da −0,077954 a −0,143835. La differenza temporale ENA è −0,179565 [−0,368826;+0,005416], quindi l'aumento di perdita non è identificato al95%. BNB ha Δ−0,065881 [−0,126528;−0,011348], nominalmente più sfavorevole. I contrasti fra sessioni sono ricampionati indipendentemente, non ricavati dall'intersezione degli IC.

**INJ:** nel primario qualificato, dedup5s=−1,249664 [−2,237518;−0,126318] e decisione=−0,179995 [−0,335513;−0,023909]. La nuova direzione è nominalmente negativa, più chiara della sessione originale. Tuttavia BASELINE e CONTINUITY hanno IC dedup che includono0, così come SNAPSHOT_NATIVE_PRIORITY (estremo superiore+0,016387). La conclusione robusta al modello resta `NOT_IDENTIFIABLE`; non è redditività né replica di una direzione originaria statisticamente identificata.

**H2:** l'impatto SC−BASELINE perdecisione è molto piccolo su ENA e BNB (−0,000415 e−0,000362bps, circa0,11% e0,25% della perdita baseline, IC che includono0). Non è prova di equivalenza. Su INJ il contrasto perdecisione è−0,013284 [−0,033773;+0,004590], circa8% della perdita baseline; dedup5s cambia−0,248778 [−0,378619;−0,106519], nominalmente significativo, e cambia la conclusione di esclusione dello0. La sensibilità del modello quindi conta su INJ anche se l'effetto perdecisione è sotto la soglia50%. La differenza NATIVE_PRIORITY−SC dedup è+0,136910 [+0,036228;+0,225185] nella diagnostica all-pair successiva al freeze.

**H3:** il markout condizionato dei trade-through è peggiore di quello at-price su tutti e tre i mercati; nel primario, i contrasti descrittivi sono−2,468924 [−3,178443;−1,778302] ENA, −0,767397 [−0,992058;−0,513920] BNB e−3,632309 [−4,532346;−2,560002] INJ. Sono IC nominali di gruppi filtrati per causa nativa. L'unità dedup storica aggrega però cause diverse in12/21/17 chiavi rispettivamente: per regola preregistrata H3 event-level resta `NOT_IDENTIFIABLE`. Frequenze e medie per classe sono osservazioni del controfattuale; l'efficacia di un filtro pre-decisione non è stata testata.

**Review numerica:** nessun benchmark1s/5s mancante e nessuna violazione delle quantità native. Il nuovo conteggio secondario float delle parziali era sensibile all'arrotondamento; il conteggio Decimal corretto è in ER03_RESULTS.json e nella tabella del report. Il JSON originale results.json e gli script congelati sono preservati. Primarie, IC, prezzi, fill e classificazioni H1 sono identici fra output frozen e validato; la correzione è esplicitamente post-freeze e secondaria.

## Un solo prossimo esperimento prioritario

**Studio offline di identificabilità del modello INJ, sui due raw già disponibili.** Costruire un dossier source-backed degli episodi trade/snapshot nello stesso millisecondo e dei cambiamenti di fill fra SNAPSHOT_CONSISTENT e SNAPSHOT_NATIVE_PRIORITY, con quantità, source-line, nonce, receive-monotonic e causalità nativa. Obiettivo: stabilire quali differenze siano identificabili dai dati e quali restino dipendenti dalla convenzione temporale. Preservare policy, parametri e priorità native; non presentare il receive order come ordine exchange osservato e non inventare FIFO.

Questa priorità usa l'asset appena acquisito e affronta il collo di bottiglia che cambia INJ. Una terza cattura generica aggiungerebbe regime ma non risolverebbe da sola quel problema del modello. Nessuna nuova acquisizione o strategia viene avviata in ER03; nessun passaggio live è giustificato da questi markout.
