# ER03 — Specifica di implementazione, prima degli outcome

13 ottobre 2026; acquisizione autorizzata in corso. Questo documento è una specifica, non un runner di replay né un report economico. Gli script ER03 di replay/analisi saranno creati solo dopo il superamento del data gate. I criteri economici restano quelli del protocollo preliminare già sigillato.

## Interfaccia e separazione degli input

Un dataset esplicito contiene raw, summary, clock_pre, clock_post, metadati di griglia congelati e output directory nuova. Per ogni simbolo il loader chiama `micro02e.load(raw, symbol)` e `qualification(pre, post, all_market_records)` senza cambiare RAW o OUT dei moduli storici. Ricostruisce le stesse strutture del `harness.context_load`, conservando line/nonce/lineage e timestamp ricevuto. CONTINUITY usa `harness.Context`, SNAPSHOT usa `snapshot_adapter.SnapshotContext` con trade source-line e sort exchange stabile come nello storico. Nessun monkeypatch globale dei moduli produttivi o storici.

Decisioni: primo book valido + 5 s sul receive-monotonic, fino all'ultimo − 7,6 s; griglia 200 ms, due lati at-touch, arrotondamento floor per quantità, route/place/cancel da Q0 upper. `ticker_mid` originale serve per MAKER_VALID all'arrivo e benchmark post-fill. Le strutture di decisione sono identiche nei quattro modelli. Le decisioni senza fill sono conservate e CROSSED azzera solo i fill ammissibili.

Conservare il D completo in nanosecondi per selezionare la fotografia ricevuta e calcolare Q0.upper(D+route). Il campo serializzato `d` è D//1.000.000, come nello storico; non usarlo per ricostruire retroattivamente il D completo o cambiare l'arrivo di un millisecondo. I consumer di seed/proof continuano a usare `row.d * NS` perché questa è la convenzione Audit04 congelata; distinguere le due operazioni. Stride deriva dal D completo e dal suo D0, come `unk02.simulate`.

## Matching e attribuzione

Il codice immutato `harness.simulate` può essere eseguito in un namespace nuovo con sottoclassi osservative, come `native_trace.py` Audit04. Le sottoclassi chiamano il matching del genitore e registrano solo il trade effettivamente causativo. Le identità dei print derivati sono associate alle linee originarie con code per (timestamp,side,price,quantity); print identici di linee distinte restano distinti. Il modulo originale non viene alterato e la parità deve coprire l'intera ER02E.

`snapshot_adapter.simulate` è riusato senza cambiare matching, priorità, prezzi o quantità. Per ogni ordine e scenario controllare quantità fill ≤ quantità ordine, non negatività, source line presente per ogni fill e quantità causativa ≥ fill del singolo ordine. Non interpretare i controfattuali a 200 ms come ordini simultanei: riuso dello stesso trade fra esperimenti indipendenti è previsto; il doppio consumo dentro un singolo matching è vietato.

Per SNAPSHOT controllare l'ahead iniziale con `expected_initial_ahead` Audit04 su tutti gli arrivi identificabili. Conservare UNKNOWN, reset_points, final order e opportunità non modellate. Confrontare full/projection sulle posizioni deterministiche fissate (inizio/frazioni/fine, estremi di prezzo, tie pertinenti) e sui falsificatori T1–T10. Nessuna selezione dei controlli basata su un buon markout.

## Ordine obbligatorio di validazione

1. Data gate completo e manifest della nuova cattura.
2. Creazione runner/statistiche/test isolati; test sintetici e su riferimenti, senza outcome indipendenti.
3. Freeze di protocollo/configurazione/script/input/versioni.
4. Replay completo dei quattro modelli su ER02E, confronto esatto di tutte le righe, diagnostiche, native trace e primarie/IC contro Audit04. Se diverge: stop.
5. Replay della nuova sessione e invarianti; qualunque problema sostanziale blocca le inferenze.
6. Statistiche preregistrate e confronti, review avversaria, documentazione e commit dei soli documenti autorizzati.

## Statistiche

Riutilizzare le definizioni originali per dedup, per decisione, pesi per notional, stride e bootstrap seed9/blocchi60s/draws2000. Le cause native sostituiscono solamente il proxy ms per i raggruppamenti H3; la parità primaria deve essere esatta. Le differenze fra modelli sono appaiate; fra sessioni i due resampling sono indipendenti, seed9/10, come già preregistrato.

Riportare denominator e disponibilità in ogni metrica, incluso missing markout che blocca la conferma; precisione/numero di blocchi e draws validi; collisioni dell'unità dedup fra cause. IC Bonferroni H1 è analisi aggiuntiva di famiglia, senza cambiare IC95 nominali. Nessun pooling, tuning o sostituzione degli outcome sfavorevoli.

## Provenienza e pubblicazione

Output raw, righe volumetriche, log e strumenti restano nel pacchetto isolato; i documenti finali indicano dove sono e il manifest SHA256. Nel repository saranno aggiunti solamente documenti ER03 nuovi, includendo le versioni preliminari come storico. Le due modifiche locali e l'untracked preesistenti restano fuori dal commit. L'hook post-commit esegue push: evitare la sua esecuzione per il singolo commit locale, senza modificare l'hook storico.
