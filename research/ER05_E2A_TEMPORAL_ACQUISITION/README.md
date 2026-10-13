# ER05-E2A — Temporal Market Data Acquisition

**Pronto per avvio manuale; nessuna raccolta live avviata da Codex.**
APR/USDT, PAID/USDT, SMART/USDT, ETH/USDT, durata 2 ore dal gate ACTIVE iniziale.
Wrapper del collector multi-symbol qualificato, con raw Protobuf/REST, metadati,
configurazione, diagnostica di recency, summary e manifest SHA256. Solo dati Spot
pubblici, FAIL_STOP, nessun ordine o simulazione.

- [REPRODUCE.md](REPRODUCE.md): comando esatto PowerShell, Ctrl+C, verifica e test.
- [REPORT.md](REPORT.md): scelte di riuso, capacità, gap e limiti della preparazione.
- [DATA_CONTRACT.md](DATA_CONTRACT.md): file, clock e semantica degli esiti.
- [acquisition_config.json](acquisition_config.json), [CONFIG_FREEZE.json](CONFIG_FREEZE.json): esperimento iniziale.
- [TEST_RESULTS.md](TEST_RESULTS.md): verifiche offline, suite storica non verde.
- [SOURCE_REFERENCES.md](SOURCE_REFERENCES.md): contratti locali e documentazione MEXC corrente.

`COMPLETED_RECEIVE_WINDOW` non certifica il feed completo; FIFO e qualificazione
causale restano non validate. La disponibilità attuale delle coppie e la run
simultanea di due ore a quattro coppie saranno verificate dall'avvio dell'utente.
