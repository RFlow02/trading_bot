# ER05-E3A — Microstructure Data Qualification

Audit offline di E2A. Nessuna acquisizione, autenticazione, strategia, Paper replay,
ordine, P&L o tuning. Gli owner congelati sono riusati e restano invariati.

Il programma verifica bundle e provenienza, riapplica le versioni L2 con il reducer
originale, legge il recorder schema 2 in streaming e confronta book/trade con il
prefisso raw già ricevuto. Produce intervalli descrittivi locali e un gate separato
di compatibilità causale per il replay. Un PASS dei file o del book non qualifica
automaticamente feed, trade, clock o FIFO.

- `analyze.py`: CLI offline, guardia di rete, hash, streaming, binding e gate.
- `observations.py`: accumulatori limitati, censura e intersezioni degli intervalli.
- `audit_config.json`: criteri tecnici e parametri reference fissati prima delle metriche.
- `test_qualification.py`: fixture deterministiche di errori, causalità e non promozione.
- `OWNER_AUDIT.md`: audit preliminare, source owner e incompatibilità frozen.
- `IDENTITY_CONTRACT_ADDENDUM.md`: fingerprint trade, molteplicità e duplicati esatti.
- `REPORT.md`, `LIMITATIONS.md`, `TEST_RESULTS.md`: esiti e confini dell'evidenza.
- `REPRODUCE.md`: comandi esatti e interpretazione degli output.

Il dataset originale resta read-only. Tutti gli output analitici, inclusi indici
SQLite, intervalli JSONL e log, vanno in una nuova directory di `stark_evidence/er05_e3a`,
esterna al repository e separata da E2A. Nessun overwrite automatico.

L'ambiente è quello dell'acquisizione: Python 3.14.7, SQLite 3.54.0, CCXT 4.5.78,
protobuf 7.36.1, aiohttp 3.14.3. Non si installa o aggiorna alcuna dipendenza.

Le metriche si riferiscono a osservazioni locali fresche e causalmente disponibili
al limite conservativo del recorder. Il tempo di tenuta dello stato è un proxy
descrittivo. Le finestre di replay stateful richiedono separatamente clock e
formato causale compatibili; `qualified_stateful_replay_windows` può restare vuoto.
