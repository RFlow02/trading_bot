# Cause e prove

## Dati autentici

M0 autentica plan file/canonical hash, manifest di acquisizione, hash database/header, journal seriale, payload wire e digest, sequenza event-N, seal, conteggi, anchor di clock e checkpoint live/offline. Le ricostruzioni complete coincidono con gli acquire_output originali. Esplorazione 01: 1235 frame/1284 eventi normalizzati; Esplorazione 02: 1528/1549. I dati originali non sono stati modificati.

Il tempo exchange identifica la precedenza stretta e l'età dell'entry. Il monotonic locale di pubblicazione sul bus identifica disponibilità e orizzonte. Il timestamp del trasporto e quello del worker restano distinti nelle prove; non anticipano la disponibilità sul bus. L'ordine del journal decide i pareggi del clock locale; timestamp exchange uguali non vengono resi strettamente precedenti.

Per @107 le 52 entry stale conservano il record del trade, il predecessore strettamente precedente, la quotazione same-source già ricevuta, la prima quotazione dopo l'orizzonte e l'ultimo quote prima del target. Gli estremi 257–545 ms superano la soglia; il futuro disponibile non crea una entry nel passato. Le 15 future tardive hanno lag 252, 252, 258, 264, 270, 271, 288, 292, 298, 298, 307, 307, 313, 351, 774 ms. La tolleranza rimane esattamente 250000000 ns. La cadenza delle quote osservate di @107 ha mediana 134 ms, p95 518 ms, massimo 839 ms: una mediana breve non garantisce una quotazione in ogni singola fascia richiesta.

## Difetti corretti, senza attribuirli ai 52 casi reali

La deque di 1000 quote poteva perdere il predecessore source-valido di un trade ritardato, dopo oltre 1000 quote con source successivo già ricevute. La regressione attraversa la proiezione autentica, rispetta i limiti di freshness e conserva il predecessore originale. Un indice source ordinato dell'intera finestra, limitato dal budget di 200000 eventi, elimina la perdita e consente lookup logaritmico.

Il replay HL diretto accettava una replica della stessa source quote come futuro ricevuto al target. La regressione RED ottieneva un valore falso; ora il duplicato conserva soltanto la prima disponibilità. La proiezione BBO/L2 già impediva questo caso nel percorso ordinario. Conflitti di touch allo stesso timestamp e rollback non vengono ordinati o sanati: vengono rifiutati.

Non si cambia common.find_pre_trade_mid: il suo confronto source strettamente precedente è conforme al contratto. Il vecchio percorso float/MEXC resta immutato. La correzione non estende la tolleranza, non trasforma i prezzi costanti in heartbeat e non interpreta trade pubblici come esecuzioni proprie.
