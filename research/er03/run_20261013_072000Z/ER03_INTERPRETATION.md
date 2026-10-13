# ER03 — Interpretazione e priorità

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
