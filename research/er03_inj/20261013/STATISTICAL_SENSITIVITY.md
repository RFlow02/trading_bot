# Sensibilità statistica e riconciliazione aritmetica

Confronto esplorativo **NATIVE_PRIORITY − CONSISTENT**, già aggiunto dopo il freeze ER03 e tuttora esplorativo. Nessun tuning, pooling, nuovo benchmark, spread aggiunto o nuovo ordinamento. Markout = sign×(mid futuro ticker−prezzo fill)/prezzo fill×10000; per decisione = somma notional eseguito×markout5s /20, media su tutte le decisioni incluso CROSSED=0.

## Metriche originali esatte

| Sessione/modello | Decisioni | Fill records | Full / partial Decimal | Eventi dedup | Dedup1s [IC95] | Dedup5s [IC95] | Bps/decisione [IC95] |
|---|---:|---:|---:|---:|---|---|---|
| ER02E/SNAPSHOT_CONSISTENT | 17898 | 2509 | 1318 / 403 | 303 | -1.132788674 [-2.829153635; +0.534985747] | -0.995709824 [-3.010848322; +0.904496116] | -0.035770477 [-0.185251546; +0.120938038] |
| ER02E/SNAPSHOT_NATIVE_PRIORITY | 17898 | 2509 | 1318 / 403 | 303 | -1.132788674 [-2.829153635; +0.534985747] | -0.995709824 [-3.010848322; +0.904496116] | -0.035770477 [-0.185251546; +0.120938038] |
| ER03/SNAPSHOT_CONSISTENT | 17876 | 4684 | 1972 / 921 | 715 | -0.849887667 [-1.685607169; -0.071678709] | -1.249663811 [-2.237517588; -0.126318497] | -0.179994825 [-0.335512792; -0.023908836] |
| ER03/SNAPSHOT_NATIVE_PRIORITY | 17876 | 4888 | 2072 / 862 | 741 | -0.737981506 [-1.560167278; +0.029776563] | -1.112753701 [-2.082154627; +0.016387171] | -0.174386188 [-0.331356989; -0.016476524] |

| Contrasto ER03 | Stima [IC95 nominale] | Blocchi appaiati | Draws validi |
|---|---|---:|---:|
| per_decision | +0.005608637 [-0.003741947; +0.015699866] | 31 | 2000/2000 |
| v1 | +0.111906161 [+0.055773895; +0.170334506] | 31 | 2000/2000 |
| v5 | +0.136910110 [+0.036227641; +0.225185215] | 31 | 2000/2000 |

Blocchi D//60000, ordinati; 2000 draws, random.Random(9), percentili storici int(.025*n) e min(n−1,int(.975*n)−1). Per decisione sono appaiate tutte le 17876 identità; dedup usa l'unione dei blocchi e le rispettive medie dentro ogni draw, con D più precoce in ciascun modello. Nessun evento comune cambia blocco attribuito. ER03:31 blocchi con eventi in ciascun modello e31 per il contrasto. ER02E:303 eventi in29 blocchi,31 blocchi di decisioni; i contrasti sono esattamente0 nel campione con2000 draws validi. Non prova equivalenza né assenza di incertezza reale. Nessun missing benchmark1s/5s in entrambi gli input.

## Identità e quantità

ER03:712 eventi dedup comuni,29 aggiunti,3 rimossi. Identità (D,lato,ms,prezzo):3997 comuni,215 aggiunte,48 rimosse;32 comuni cambiano quantità aggregata. Fill records4684→4888; classi native at-price1620→1873, through3064→3015. Decisioni con fill2893→2934, full1972→2072, partial921→862.

233 ordini cambiano stato/fill/opportunità;215 cambiano fill MAKER_VALID,198 quantità totale. Transizioni no-fill→partial36, no-fill→full5, partial→partial65, partial→full95, full→full20, no-fill→no-fill12. Una transizione full→full può cambiare tempo o causa pur conservando quantità totale. Tutti i712 common dedup hanno markout1s/5s esattamente identico e la stessa fonte di mid futuro, indipendentemente da quantità e classi native.

## Decomposizione esatta sui valori memorizzati

Usiamo razionali esatti delle rappresentazioni decimali dei valori congelati; non nuovi prezzi economici. Per dedup, C=eventi comuni, A=aggiunti, R=rimossi: Δ=ΣA/n_NP−ΣR/n_SC+ΣC×(1/n_NP−1/n_SC). Per decisione, stessa identità e markout: cambiano notional eseguito, presenza e quantità. I residui razionali sono0; le differenze con la statistica float storica sono soltanto arrotondamento numerico, dichiarato nei JSON.

| Componente | Δ dedup5s bps | Δ bps/decisione |
|---|---:|---:|
| Aggiunte | +0.103139860 | +0.002103659 |
| Rimozioni | -0.010444061 | +0.004246755 |
| Rinormalizzazione eventi comuni | +0.044214311 | n/a |
| Quantità cambiate su identità comuni | 0 diretto nella formula dedup | -0.000741777 |
| Totale | +0.136910110 | +0.005608637 |

Il termine quantità zero nella media dedup significa che la **formula condizionata alla stessa identità** non usa quantità; non attribuisce impatto zero alla vera coda assente. Le quantità influenzano la presenza di eventi tramite il matcher, già conteggiata nella composizione. Una diversa fonte causativa che conserva lato/prezzo/ms/futuro mid cambia H3, non il markout. Numeratori/denominatori razionali e decomposizione1s sono nei JSON.

La scomposizione è un'identità aritmetica, non una stima causale dell'exchange e non assegna IC separati alle componenti. Il contrasto dedup5s identifica una differenza nel confronto modellistico; il per-decisione include0. Nessuno dei due seleziona il vero modello. Le decisioni200ms non sono campioni indipendenti né ordini sommabili; la riutilizzazione dei print fra simulazioni è prevista. I due modelli non esauriscono tutte le esecuzioni compatibili: nessun bound rigoroso.
