# ER03_INJ_TEMPORAL_IDENTIFIABILITY — protocollo diagnostico

Studio offline esplorativo sui due raw qualificati ER02E (12 ottobre 2026) ed ER03 (13 ottobre 2026), esclusivamente INJ/USDT. Registrato prima dei nuovi calcoli diagnostici; il contrasto ER03 è già noto e post-freeze. La richiesta allegata è l'autorità corrente; i comandi di acquisizione e pubblicazione nei documenti storici sono riferimenti, non autorizzazioni attuali.

## Integrità e ordine di esecuzione

Leggere AGENTS, Audit03/04 e documenti ER03. Verificare manifest, freeze, sorgenti native e pin installati, raw/summary e clock Q0 propri. Registrare HEAD e modifiche locali; preservare tutti i file storici. Se una dipendenza indispensabile manca o diverge: stop. Gli output vivono solo in questa nuova directory; nessuna rete, acquisizione, modifica produttiva, commit o push.

Prima di nuove statistiche: rigenerare tutte le decisioni INJ da entrambi i raw, usando funzioni congelate con input espliciti; replay completo dei quattro modelli INJ per la parità contrattuale. Confrontare esattamente ogni riga, diagnostica, opportunità e fonte causativa, senza tolleranza. Ricalcolare le statistiche originali, inclusi IC, con gli algoritmi storici. Conteggi secondari Decimal distinti dalle parziali float del JSON storico. Comparazione nuova soltanto dei due modelli snapshot.

## Ricostruzione e limiti

Enumerare tutti i millisecondi INJ condivisi da trade e snapshot, senza selezione tramite markout. Identità = session_id + SHA256 raw + linea originaria. Conservare payload, ricezione monotonic, snapshot/nonce/lineage, ordine recorder, foto precedenti/successive e trade causativi. Assenza di venue ID, byte wire, range delta o sequenza globale deve rimanere assenza. Ricezione/nonce non provano ordine causale cross-stream, FIFO o fill reali.

Confrontare per (D,lato) e, separatamente, per chiave fill (D,lato,exchange_ms,prezzo), identità dedup storica (lato,exchange_ms,prezzo) e fonte nativa. Per ogni traiettoria comportamentale cambiata usare una sottoclasse passiva del matcher: stato di ordine/coda/book prima e dopo ogni evento pertinente e prima divergenza. Uguaglianza degli esiti strumentati e congelati obbligatoria. Il modello prudente e quello native-priority conservano la stessa priorità trade-before-book; differisce la gestione della conoscenza UNKNOWN, non una sequenza exchange osservata.

Cause primarie mutuamente esclusive per prima divergenza: conoscenza iniziale diversa; ahead iniziale diversa; invalidazione same-ms durante ordine attivo; altra divergenza documentata. Se non localizzabile, AMBIGUOUS senza causa inventata. Annotare come secondarie quantità/esistenza/tempo/fonti/fill parziali/evoluzione successiva. Collisioni H3 sono analisi distinta, possono esistere senza un tie trade/book.

## Riconciliazione aritmetica

Mantenere formule e unità storiche. Per eventi comuni con stesso lato, prezzo, timestamp e futuro mid, richiedere markout 1/5s esattamente identico. Media dedup non pesa quantità: scomporre il contrasto con normalizzatore comune nelle componenti aggiunta, rimozione e rinormalizzazione degli eventi comuni. La quantità contribuisce zero **alla formula dedup condizionata a identità invariata**; il suo effetto sulla selezione è attribuito alla composizione, non alla realtà non osservata.

Risultato per decisione: scomporre Σ(notional×markout)/20/N in fill aggiunti, rimossi e quantità cambiate nelle identità comuni; riportare residuo numerico. Fonte causativa diversa con chiave/quantità invariata non cambia markout/P&D, ma cambia diagnostica H3. Separare decomposizione esatta (Decimal sulle rappresentazioni degli output) e inferenza statistica float storica.

## Statistica e falsificatori

Confronti appaiati NATIVE_PRIORITY−CONSISTENT con blocchi D//60000, 2000 draws, random.Random(9), percentili originali. Dedup usa unione dei blocchi delle identità, attribuzione al D più precoce di ogni modello; per decisione allineamento originale di tutte le decisioni. Dichiarare eventuale diverso blocco attribuito a eventi comuni. Riportare n decisioni/eventi/blocchi e draws validi. Nessun pooling, equivalenza da IC contenente zero, benchmark nuovo o doppio spread.

Non esplorare nuovi ordinamenti economici: set dei confronti = i due modelli congelati. Le fixture sintetiche a risoluzione più fine servono esclusivamente a dimostrare cosa renderebbe osservabile un ordine; non modificano catture o priorità storiche. Non sono bounds della realtà.

Test richiesti: trade→snapshot nello stesso ms; snapshot→trade osservabile in fixture indipendente; più trade per ms; print identici/fonti distinte; print post-fill non causativo; snapshot invariata; fill parziali/ahead; gap/invalidità; mutazione futura; parità replay; tie non identificabile; collisioni dedup/fonti. Eseguire regressioni Audit04 e suite pertinente, separando gli otto problemi storici dagli eventuali nuovi. Nessuna modifica ai test produttivi.

## Decisione

Classificare separatamente SOURCE_IDENTIFIED, MODEL_CONDITIONAL, AMBIGUOUS, NOT_IDENTIFIABLE e METHODOLOGICAL_GAP. Rispondere A–F e raccomandare una sola azione. Un metodo riproducibile per predizione del mid può essere qualificato separatamente dall'esecuzione reale; non iniziare lo studio microprice in questo task. Dopo aver stabilito il limite delle fonti, fermare l'inferenza del wire ordering.
