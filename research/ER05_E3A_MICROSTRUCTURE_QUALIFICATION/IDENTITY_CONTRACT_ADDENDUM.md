# Identità dei record e molteplicità dei trade

Correzione del contratto di audit prima delle esecuzioni finali, motivata dagli
owner e dalla semantica dei batch; nessuna soglia o parametro economico cambia.

Il primo passaggio diagnostico completo usava symbol/kind/generation, tempo di
ricezione, exchange time e payload come chiave duplicato. Questa chiave è
insufficiente per MARKET_TRADE: `mexc_client` registra separatamente gli elementi
di un batch con gli stessi tempi receive e fingerprint numerico. Senza ID pubblico,
due elementi possono essere trade diversi e non possono essere deduplicati così.
Il decoder D1 riesce a leggere gli ID nativi ETH, ma il recorder CCXT non li conserva.

La definizione finale di **duplicato esatto del recorder** confronta l'intero
envelope: schema, sessione, simbolo, tipo, stream generation, payload e tutti i
campi ReceiveTiming, compresi enqueue e writer dequeue. Un clone identico è FAIL.
I fingerprint uguali restano una misura osservata separata: la deduplicazione
economica/identità di venue rimane NOT_EVALUABLE.

Il binding wire/normalizzato conserva la molteplicità: ogni elemento normalizzato
consuma una sola osservazione raw corrispondente, già ricevuta al relativo cutoff.
Non si eliminano trade né si inventano ID. La fixture della molteplicità e quella
del cutoff verificano questo contratto. Il gate finale rimane subordinato a clock,
completezza e compatibilità causale; questa correzione non può promuoverli.

Il passaggio diagnostico precedente (`audit_02`) e il tentativo interrotto
(`audit_01`) sono conservati come non conclusivi. Le evidenze finali sono prodotte
in directory nuove, con sorgenti e configurazione sotto hash.
