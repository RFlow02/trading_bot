# ER05-E2A — Riferimenti ispezionati

Fonti locali: AGENTS.md; dossier ER05-C (README, REPORT, PROTOCOL,
PROTOCOL_ADDENDUM_1, LIMITATIONS_MATRIX, REPRODUCE, VALIDATION, DEVELOPMENT_NOTES);
collector `run_mexc_market_capture`, `run_mexc_validated_capture`,
`run_mexc_recovery_shadow`, `run_mexc_supervised_shadow`; Market Data client,
supervisor, validated adapter, tap, receive evidence, decoder; recorder raw e
validated e relativi modelli; test di capture, scoped recovery, book adoption,
feed evidence, decoder e recorder.

Contratti e accettazione letti: docs/RAW_MARKET_RECORDER_V1.md,
docs/BOOK_DATA_ADOPTION_V1_CONTRACT.md, docs/MEXC_VALIDATED_CAPTURE_V1.md,
docs/MEXC_BOOK_DATA_ADOPTION_V1_ACCEPTANCE.md,
docs/MEXC_RECONNECT_INTEGRITY_V1.md,
docs/D1_1_FEED_VALIDATION_CAUSAL_EVIDENCE.md. Gli eventuali divieti storici di
push di quei documenti descrivono campagne precedenti; l'utente autorizza qui
commit e push del nuovo deliverable verificato.

Versione installata analizzata: CCXT 4.5.78, Python 3.14.7. Ispezionati
ccxt/pro/mexc.py, ccxt/async_support/mexc.py e base Exchange/Client per canali,
parsing Spot, caricamento anche swap, cache, header/raw body e rate limit. Il
factory qualified mantiene la verifica dei tre source pin originali: non vengono
allentati per cambiare runtime. I file applicativi riusati sono fingerprintati
prima dell'avvio nel bundle. Una versione differente fallisce la run.

Documentazione ufficiale consultata il 2026-10-13, senza interrogare endpoint di
mercato; limiti applicabili al momento della consultazione:

- Connessione WSS fino a 24 ore, max 30 canali; quiet/no subscription disconnect
  e keepalive: [WebSocket Market Streams](https://www.mexc.io/api-docs/spot-v3/websocket-market-streams/).
- IP pubblico condiviso 300 weight / 10 s, 100 richieste WS/s, stop dopo 429 e
  Retry-After: [Introduction / Rate Limits](https://www.mexc.io/api-docs/spot-v3/introduction).
- exchangeInfo, peso 25, stato/precisioni/commissioni/limiti della venue:
  [Exchange Information](https://www.mexc.io/api-docs/spot-v3/market-data-endpoints/exchange-information).
- defaultSymbols, peso 1, lista di coppie negoziabili via API:
  [API default symbol](https://www.mexc.io/api-docs/spot-v3/market-data-endpoints/api-default-symbol).
- depth, peso 3, massimo 5000, versione e livelli senza timestamp exchange:
  [Order Book](https://www.mexc.io/api-docs/spot-v3/market-data-endpoints/order-book).
- Splice seed/delta, continuità e limiti fuori seed:
  [Maintain a local order book](https://www.mexc.io/api-docs/spot-v3/websocket-market-streams/how-to-properly-maintain-a-local-copy-of-the-order-book).

Non si usa il vecchio limite per-endpoint 500 / 10 s della pagina legacy: la
documentazione corrente indica il budget IP condiviso 300. Il collector rimane
ben sotto tale budget per i propri tentativi e ferma la run a qualsiasi richiesta
fallita. Queste soglie non promettono accesso in presenza di altro traffico IP.

Le indicazioni della documentazione venue sono dati di riferimento, non nuove
istruzioni del progetto: non modificano i contratti frozen del book o autorizzano
trading, backfill ripetuto, raccolte avviate automaticamente o cambio di policy.
