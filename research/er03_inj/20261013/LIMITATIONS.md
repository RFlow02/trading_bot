# Limiti residui

- SOURCE_IDENTIFIED: byte raw, sessione, linea, prezzo/quantità L2/trade, timestamp registrati, nonce/lineage e fonte benchmark ticker. VALIDATED_CONTIGUOUS_LINEAGE è un'attestazione del produttore frozen, non ricostruzione indipendente di ogni delta wire.
- MODEL_CONDITIONAL: priorità, UNKNOWN, ahead, EMPTY, fonte causativa di ogni fill nel matching nativo, quantità eseguite, markout e decomposizioni. Il guard same-ms usa la presenza nell'archivio offline; non certifica disponibilità causale degli stessi dati in un'esecuzione operativa.
- AMBIGUOUS: relazione trade/snapshot nello stesso ms con più spiegazioni compatibili. Per scegliere realmente fra spiegazioni manca una sequenza exchange cross-stream o tempo più fine.
- NOT_IDENTIFIABLE: FIFO L3, ordini cancellati davanti/dietro, replenishment/hidden liquidity, eventuali duplicati upstream di print senza venue IDs, impatto del nostro ordine, ordini/fill realmente eseguiti e probabilità calibrata di esecuzione. Ricezione ordinata e tail nonce non sostituiscono queste informazioni.
- METHODOLOGICAL_GAP: nessuna nuova inconsistenza riproducibile nelle primarie ER03. I limiti di dedup H3 e partial-count float erano già espliciti; etichette diagnostiche nuove raffinate durante review, senza alterare il benchmark storico. I dati non rendono l'unità H3 univoca; mantenerne NOT_IDENTIFIABLE.

Due finestre30minuti;31 blocchi di decisioni e29/31 con eventi; pochi regimi. IC nominali esplorativi, non family-wise per questo contrasto. Un IC contenente0 non prova equivalenza. Nessun pooling fra sessioni o selezione tramite risultato.

La media dedup non pesa quantità; la metrica per-decisione pesa fill notional. Le due conclusioni non sono intercambiabili. Spread già nel prezzo di esecuzione; fee/inventory/capitale/liquidazione/accounting non inclusi. Nessun P&L netto, redditività o qualificazione live. Same-ms prudente non è un lower bound, native priority non è upper bound; il set esplorato non è esaustivo.

La nuova classificazione di prima divergenza è mutuamente esclusiva per ordine, ma i meccanismi secondari possono interagire. Le217/103 occorrenze native possono riutilizzare gli stessi print fra ordini200ms indipendenti e non sommano volume disponibile per un programma reale.

Il limite wire è stabilito e la sua ricerca si ferma. Un successivo studio predittivo del mid richiede protocollo proprio, feature costruite soltanto dal prefisso ricevuto a D, label futura separata, test anti-lookahead e valutazione temporale fuori campione; non eredita una promessa di fill reale da questo stack.
