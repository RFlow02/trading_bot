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
