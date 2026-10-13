# ER05-B3 — Limiti della lavorazione

Due tentativi di test sotto sandbox ristretto si sono fermati senza riepilogo: focused dopo13 marker e regressioni con marker F non attribuibili senza traceback finale. I soli processi avviati dal task sono stati terminati dopo verifica dei comandi; log/metadata conservati con exit4294967295. Non sono run verdi né 8 FAIL storici identificati. La ripetizione locale qualificata, senza cambiare sorgenti/assert, termina verde per entrambi i gruppi. Non attribuiamo una causa produttiva ai marker incompleti.

Il primo parser di audit cercava trade_id/id anziché public_trade_id. Corretto prima della consegna: la verifica esplicita sul campo giusto conferma null nelle due sessioni. Il campo enqueue dopo payload copy è stato verificato nel source e aggiunto all'audit: non si usa la mancanza di un campo chiamato availability per affermare assenza totale di disponibilità temporale. Queste sono correzioni della diagnostica nuova, nessuna modifica al prodotto o ai dati storici.

La prima determinism check precedeva l'aggiunta dei contatori enqueue: rimane nell'area di lavoro e non viene pubblicata come verifica del JSON finale. La versione finale confronta integralmente COVERAGE_AUDIT.json tra due processi seed0/12345. Questo prova solo geometria/coverage; non esiste una trace stateful reale da confrontare.

Protocollo congelato prima di outcome economici ER05-B3 (nessuno calcolato). La qualifica del dato non deriva dalla Policy A o dal segno di P&L. Il dossier contiene risultati di audit e regressioni esistenti; non contiene un harness di trading né nuove fixture economiche su eventi reali.
