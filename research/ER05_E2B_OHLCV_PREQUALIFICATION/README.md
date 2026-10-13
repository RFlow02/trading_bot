# ER05-E2B — CCXT OHLCV Prequalification

**READY_FOR_MANUAL_OHLCV_ACQUISITION. Nessuna acquisizione live eseguita.**
Le 20 coppie del file reale ER05-E1 rimangono nello stesso ordine; ETH/USDT è il
benchmark aggiuntivo. Cutoff iniziale: `2026-10-13T19:45:14.877770Z`, lookback 24 h,
OHLCV 1m e 5m. Acquisizione finita con CCXT pubblico, analisi descrittiva offline,
nessuna modifica della strategia, del ranking o di ER05-E2A.

- [REPRODUCE.md](REPRODUCE.md): comandi PowerShell di check, acquisizione, stop e analisi.
- [REPORT.md](REPORT.md): ricognizione, riuso, universo, limiti e risultati.
- [METRICS_CONTRACT.md](METRICS_CONTRACT.md): definizioni quantitative e gestione dei dati mancanti.
- [ohlcv_config.json](ohlcv_config.json): cutoff, durata storica, timeframe, paginazione e budget.
- [INPUT_FREEZE.json](INPUT_FREEZE.json), [frozen_universe.json](frozen_universe.json): hash delle fonti e fallback esplicito con provenienza.
- [TEST_RESULTS.md](TEST_RESULTS.md): verifiche offline e confronto con la baseline non verde.

I dati di mercato voluminosi rimangono fuori Git. L'esempio in `results/demo/`
usa prezzi OHLCV inventati ed è marcato SYNTHETIC_FIXTURE.
