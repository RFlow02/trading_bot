# Profondità e markout — analisi dopo le correzioni

## Profondità: metrica nativa e identificabilità

Per snapshot full precision con touch b₀,a₀:

`BID cutoff = b₀×(1−10/10000)`; `ASK cutoff = a₀×(1+10/10000)`.

La somma nella banda è Σpᵢqᵢ, in quote asset. Tutti i livelli sono non negativi;
la somma del solo prefisso osservato è quindi un lower bound. L'uguaglianza con
la profondità completa richiede il testimone esterno: ultimo bid<cutoff e ultimo
ask>cutoff. Un livello uguale al cutoff non prova che manchino altri livelli
ammissibili. Meno di20livelli non viene assunto come flag di esaurimento.

La funzione nativa Decimal e il profilo separato razionale concordano sul
significato. Il nuovo output distingue sempre `visible_lower_bound_quote` da
`exact_full_band_quote=None`/UNKNOWN; non sostituisce un unknown con zero.
Il profilo ha banda10bps fissa e rifiuta una richiesta aggregata o una provenance
che non stabilisce full precision. Le frazioni evitano sovrastime da precisione
Decimal corrente; i test verificano scale, asimmetrie, concentrazione e confini.

| Dataset principale | Snapshot/asset | Full-band osservabile |
|---|---:|---:|
|HYPE @107|28|0/28|
|UBTC @142|28|0/28|
|UETH @151|28|0/28|

È il limite del campione e del feed pubblicato, non prova di assenza di liquidità
reale oltre il taglio. Il testimone/geometria non misura da solo notional
sufficiente, qualità economica o fill probability. Nessun accumulo dei vecchi
snapshot può aggiungere livelli al book corrente in modo autorevole.

Gli snapshot aggregati sig4 arrivano geometricamente più lontano nel campione
storico, ma precisione del label e prezzi costituenti sono concetti diversi.
Neppure query REST successive rappresentano necessariamente lo stesso stato.
Non si uniscono size di book con tempi diversi né si usa bucket_price×size come
notional esatto. Spread wire, quando presente, rimane metadata non interpretato.

## Bound aggregato: prova condizionale e limite

Se un'autorità verifica, per ciascun bucket disgiunto, intervallo [l,u], size Q
e touch vero della medesima fotografia, allora:

`L = Σ(l×Q)` soltanto sui bucket il cui intero intervallo è nella banda.

Per ogni costituente p≥l e q≥0; quindi Σpq≥lΣq=lQ. Gli altri bucket possono
avere contributo garantito0senza rendere noto il notional esatto. Un bucket che
attraversa il margine può concentrare tutta la size fuori banda. La dimostrazione
non dipende da una distribuzione uniforme o da un rendimento atteso.

CONDITIONAL_BUCKET_ORACLE.json conserva1000casi deterministici su quantizzatore
**sintetico esplicito**, bucket interni/di confine/esterni, cinque scale e lati
asimmetrici:0sovrastime. Questo verifica algoritmo/proprietà sotto quelle ipotesi;
non prova che Hyperliquid utilizzi quel quantizzatore. Mancano contratto dei
costituenti, inclusività, rounding e allineamento dei touch. Nessun adapter HL
aggregato viene promosso da questo test.

Alternativa immediata implementata: bound del prefisso full precision, utile
per diagnosticare quantità già viste ma insufficiente a qualificare la metrica
completa. Alternativa strutturale proposta: oracle L4 completo e continuità per
blocco, con un piano infrastrutturale separato; non eseguita.

## Markout: clock e causalità

- Exchange time: ordinamento strettamente pre-trade per l'entry mid; età≤250ms.
- Receive/bus monotonic: disponibilità causale, fill proxy, target1/5s e primo
  futuro osservato entro250ms; mai un prezzo ricevuto dopo il trade come entry.
- Transport receive e processing: conservati separatamente nei wire; non
  sostituiscono il clock nativo dei proxy e non retrodatano dati in coda.

Due assi temporali sono deliberati nel protocollo: entry in exchange time,
horizon in disponibilità locale. L'output è un proxy locale, non il markout
di un fill eseguito sul mercato o un join puramente exchange-time. Source skew
non viene corretto con un offset stimato a posteriori. Il nuovo matcher elimina
la perdita di precisione nella sola decisione locale, mantenendo tale contratto.

La disponibilità nativa è al bus di ricezione, non al completamento del worker.
Il consumer seriale conserva l'ordine; i ritardi sono misurati separatamente.
Non si afferma che un algoritmo possa reagire prima del processing reale o che
quei ritardi siano economicamente irrilevanti. Spostare fill/target sul processing
o sul tempo exchange sarebbe un altro profilo, non una cura retroattiva dei missing.

La scadenza HL resta `receive_ns+(freshness_ms−source_age_at_receive_ms)×1e6`.
Research8s non significa entry8s o markout8s; Risk5s resta indipendente. BBO
silenzioso non prova trasporto disconnesso, ma non produce un mid futuro nuovo.
Gap e source rollback rendono la finestra non qualificabile prima del replay.

## Ogni outcome storico spiegato

| Studio | Outcome | Validi nativi | Censurati | Missing osservabili | Validi diagnostici BBO+L2 |
|---|---:|---:|---:|---:|---:|
|PUBLIC_SMOKE|288|91|12|185|93|
|RELEASE_SMOKE|140|35|28|77|37|
|FINAL_GATE_PROBE|6|0|5|1|1|
|Totale|434|126|45|263|131|

La causal trace conserva ID trade, event order, source/receive, ultimo quote
ricevuto e nearest strict source quote, target, primo futuro e lag. FRAME_CLOCKS
ricollega trasporto/bus/processing; i wire originali conservano i relativi hash.
Le cause di entry e futuro sono entrambe registrate: il motivo primario ha
precedenza censura→futuro→entry e non pretende che gli altri problemi siano assenti.

Nel campione principale, esclusa la censura:

| | Futuro disponibile | Futuro mancante |
|---|---:|---:|
|Entry valido|91|67|
|Entry mancante|59|59|

Quindi non basta correggere una sola dimensione.112outcome hanno entry stale e
8nessun entry BBO ricevuto, inclusi i censurati:60proxy su144senza entry valido.
Gli outcome futuri assenti non si ricavano dal numero complessivo di BBO.

Il profilo BBO+L2 usa aggiornamenti reali e conserva source/receive/expiry; un
nuovo snapshot può essere un'osservazione anche se il mid coincide. Non aggiunge
deadline o refresh per duplicati. Un conflitto stesso source-time noto prima
del trade impedisce entry, senza scegliere il canale favorevole. I cinque match
diagnostici aggiuntivi non cambiano V2 e non dimostrano missingness ignorabile.

## Nuova osservazione pubblica

20ottobre2026,18:27:28–18:27:40UTC,un piano esplorativo distinto.63frame,
62eventi normalizzati,60trade storici pre-window esclusi,8outcome correnti:
1valido,1censurato,6missing. Differenziale su identici raw baseline/corretto:
0cambi negli outcome,summary o coverage. Il bug di confine resta provato dalla
fixture esatta, non viene attribuito al nuovo campione.

Entrambi i mercati restano CAMPAIGN_INVALID e la shortlist è vuota. Ipotesi e
classificazioni del nuovo piano restano UNKNOWN. Non vengono aggiornati i piani
storici o promosse retroattivamente nuove rappresentazioni. Non si inferiscono
edge, vantaggio strategico o probabilità di esecuzione da questi risultati.
