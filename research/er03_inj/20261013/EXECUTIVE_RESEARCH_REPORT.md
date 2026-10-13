# ER03-INJ — Temporal Identifiability & Native Fill Causality Audit

La differenza fra i due modelli INJ è riprodotta e spiegata dentro il simulatore. Le fonti disponibili non consentono di scegliere il vero ordine exchange o la FIFO reale. L'incertezza rimane esplicita; il prossimo passo utile è uno studio predittivo microprice separato.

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

# Causalità e identificabilità temporale INJ

**Differenza del simulatore riprodotta; vera esecuzione exchange NOT_IDENTIFIABLE.** Non si forza accordo fra modelli. Entrambi mantengono MARKET_TRADE=0, BOOK/TOP=1, PLACE=2. `ties_unknown` distingue invalidazione/prova prudente da convenzione nativa; non confrontiamo un replay trade-before-book con un replay book-before-trade.

ER02E: 0 episodi trade/book coincidenti, 0 ordini cambiati, 303 eventi comuni, nessuna aggiunta/rimozione o differenza di quantità/markout. Questo zero è una proprietà osservata del confronto congelato su quel campione, non un valore zero dell'impatto di informazioni exchange assenti.

ER03: **296 millisecondi condivisi e 524 print trade**. Tutti sono enumerati nel dossier, inclusi quelli senza effetti sui target order. La registrazione conserva payload L2/trade, timestamp exchange e ricezione, linea raw/hash, snapshot prima/dopo, nonce e lineage. La ricezione proviene da consumer separati: `mexc_client.trade_loop` misura il ritorno di watch_trades e attribuisce lo stesso confine alla relativa lista; ticker/depth hanno altri consumer. Non è una sequenza exchange globale.

I raw hanno tail nonce e attestazione di continuità, non tutti i range fromVersion/toVersion, seed/delta wire originali, sequenza globale o timestamp exchange sub-ms. Fra le fonti trade causative registrate non ci sono venue trade IDs non nulli. I campi `research-source` del motore sono etichette interne della linea raw, non venue IDs. Né recorder order né receive-monotonic giustificano la scelta dell'ordine exchange. Dopo questa constatazione l'inferenza wire si ferma.

## Meccanismi nel matcher, esclusivi per prima divergenza

| Meccanismo rivisto | Ordini | Δ bps/decisione attribuito, aritmetico |
|---|---:|---:|
| ACTIVE_SAME_MS_TRADE_INVALIDATION | 201 | +0.002826975 |
| SAME_MS_EMPTY_REINITIALIZATION_DIFFERENCE | 18 | +0.002758307 |
| ACTIVE_SAME_MS_SNAPSHOT_PROOF_INVALIDATION | 2 | +0.000000000 |
| DIFFERENT_INITIAL_QUEUE_KNOWLEDGE | 12 | +0.000023355 |

Ogni stato è identico fra i modelli immediatamente prima della prima divergenza. Nelle 201 invalidazioni al trade la coda era conosciuta; SC la rende UNKNOWN prima del matching at-price, la convenzione nativa conserva la conoscenza. Il trade-through può comunque eseguire con conoscenza mancante secondo le regole native. Nelle 2 invalidazioni alla snapshot cambia la prova di continuità su una fotografia ambigua, senza differenza economica in questi casi. Nei 18 casi di reinitialization la coda era già UNKNOWN in entrambi: il top rende EMPTY ricostruibile soltanto nella convenzione nativa, inizializzando ahead=0. Non sono 18 invalidazioni di una coda conosciuta.

Nei 12 arrivi ambigui, il livello/fonte all'arrivo non permette la prova sotto SC; il modello nativo può stimare la ahead. Quantità L2 e posizione stimata sono oggetti diversi. Nessuna categoria è FIFO realmente osservata.

Il primo classificatore diagnostico usava una categoria ampia di invalidazione per 221 casi. La review completa la raffina in 201+2+18 senza cambiare righe, fill, quantità, IC o risultati storici. Le copie `.initial` preservano tale passaggio; CSV e reviewed_primary nel dossier sono la classificazione finale.

## Effetti diretti e propagazione

320 identità native (D,lato,linea trade,timestamp,prezzo,classe) cambiano: 253 aggiunte, 49 rimosse, 18 quantità cambiate su identità comuni. 217 cambiamenti sono al timestamp della prima divergenza; 103 avvengono dopo, per evoluzione dello stato. Nessuno precede la divergenza. Queste sono occorrenze fra controfattuali indipendenti, non 320 trade exchange distinti. In 14 identità comuni (D,lato,timestamp,prezzo) cambia anche l'insieme delle linee causative.

Esempio source-backed: ordine ASK indice4157, D239768616, prezzo8.073, arrivo1791876437334; linea trade23572 a1791876438680, BUY0.74@8.073. Prima: ahead0 e coda conosciuta in entrambi. Dopo: SC UNKNOWN senza fill, NP fill0.74 at-price. Trace `traces/ER03/04157_239768616_ASK.json` e record originali nel dossier; l'ordine reale trade/snapshot nello stesso ms resta assente.

I successivi update riducono la ahead secondo il motore; una snapshot positiva non ricostruisce arbitrariamente la FIFO di un ordine già ignoto. Questo consente differenze successive di quantità, fill at-price/through, frammentazione e timestamp senza ulteriori cambi di parametri.

## Collisioni di classe, fenomeno distinto

SC ER03:17 chiavi H3 con cause at-price e trade-through distinte; **nessuna** è in un ms con snapshot/trade coincidenti. NP:20 collisioni, soltanto3 coincidono con tie book/trade. ER02E:8 collisioni per modello pur senza alcun tie book/trade. Ogni collisione ha più linee native; l'unità storica (lato,ms,prezzo fill) non contiene un'unica causa. Le classi filtrate si sovrappongono; non sommarne gli eventi come gruppi disgiunti.

Ogni fonte causativa è verificata dal record che genera la risposta nel matcher. Questa attribuzione è MODEL_CONDITIONAL; identità, quantità e timestamp del print registrato sono SOURCE_IDENTIFIED. La classe di un aggregato che mescola cause non è univoca, e H3 event-level rimane NOT_IDENTIFIABLE.

# Decisione finale — ER03-INJ

**A — La differenza è riprodotta esattamente?** Sì.143096 righe INJ dei4 modelli sui2 raw, statistiche/IC originali e contrasto post-freeze esatti. ER03 NP−SC: dedup5s +0.136910110 bps [+.036227641;+.225185215]; per decisione +.005608637 [−.003741947;+.015699866]. ER02E coincide nel campione.

**B — Cosa la spiega nel simulatore?**201 invalidazioni di coda conosciuta al trade same-ms,2 invalidazioni alla prova snapshot,18 diversi recuperi EMPTY,12 differenze di conoscenza all'arrivo.233 traiettorie cambiate,215 con fill economici differenti. Conseguenze su fonte causativa/quantità/tempo:712 dedup comuni,29 aggiunti,3 rimossi; markout comune identico. La scomposizione aritmetica chiude esattamente.

**C — Cosa identificano le fonti?**296 ms condivisi e524 print, snapshot/linee/nonce/lineage, quantità e timing registrati. Si identificano le fonti del matcher condizionatamente alle sue regole. Non si identifica l'ordine exchange trade/book. Le17 collisioni H3 SC hanno più cause native e sono tutte fuori da quei tie: non coincidono coi12 arrivi ambigui.

**D — Cosa richiede ulteriori prove?** Sequenza wire cross-stream/sub-ms per la relazione snapshot/trade; L3/identità ordini per FIFO e cancellazioni; feed IDs per possibili duplicati upstream; risposte execution exchange per fill reali. Anche il wire ordering risolto, da solo, non identifica la coda né tutte le esecuzioni controfattuali.

**E — I gap nuovi invalidano ER03?** No. Le primarie e le inferenze storiche entro i modelli sono esattamente riprodotte. La review raffina soltanto le etichette del nuovo dossier. Collisioni e incertezza di ordinamento limitano l'interpretazione e restano esplicite; non trasformano il risultato in edge. Le parziali Decimal e l'esploratività del contrasto restano distinte dai JSON frozen.

**F — Stack qualificato per studio microprice separato?** Sì per avviare una ricerca **predittiva del mid**, con protocollo e controlli causali propri. Hash/Q0/replay, regressioni e disponibilità dei benchmark sono verificati. Questa qualificazione non certifica esecuzione o redditività, non dimostra potere predittivo del microprice e non autorizza una strategia operativa. Le8 failure/error preesistenti restano documentate e fuori dal perimetro del replay INJ validato.

**Unica azione raccomandata: `PROCEED_TO_MICROPRICE_RESEARCH`.** Un esperimento offline distinto, preregistrato e temporale, che valuti previsione del futuro mid con feature osservabili entro D e mantenga l'esecuzione reale NOT_IDENTIFIABLE. Non inseguire oltre un ordinamento assente da queste catture. Nessuna nuova acquisizione o studio microprice implementato in questo task; nessuna modifica produttiva, commit o push.

## Evidenza, riproduzione e consegna

Studio isolato `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\ER03_INJ_TEMPORAL_IDENTIFIABILITY_20261013`. Integrità:754 voci, zero mismatch;22344 file originali sotto controllo di preservazione. Test:14 diagnostici+4 replay nuovi,12 regressioni Audit04; suite3437 con2 FAIL/6 ERROR storici identici,0 skip e0 nuove regressioni. Sorgenti/configurazioni storiche, protocolli, repository e raw invariati.

SOURCE_INTEGRITY.md e integrity_checks.json attestano gli input; EVENT_DOSSIER.json lega ogni episodio alle linee originali e tracce; MODEL_DIFFERENCES.csv riporta tutti i233 ordini; ER03.attribution.json espande inizializzazione, proof, stato finale e cause. diagnostic_results.json e *.analysis.json contengono statistiche e razionali. TEST_RESULTS.md, LIMITATIONS.md, FINAL_DECISION.md e REPRODUCE.md completano il pacchetto; GENERATED.sha256 ne sigilla i byte.

Report adatto a successiva inclusione sotto research/, senza cambiare i report precedenti. La richiesta attuale vieta commit/push e modifica produttiva: tutto rimane nel pacchetto isolato.
