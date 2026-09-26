# Fix batch v1 - 23 settembre 2026

## Repository e baseline

Cartella operativa: `C:/Users/flavi/Documents/Python/Progetti/trading_bot`.
Git inizializzato; baseline `a003737`, 36 file, senza modificare il codice.
Identita del solo commit: `Codex <codex@local.invalid>` (nessuna identita Git
utente configurata; configurazione globale invariata). Cache e ambienti esclusi
tramite `.git/info/exclude`. Le fix sono lasciate nel working tree per revisione.

## Source of truth e max_lag_seconds

Gli import Python eseguiti dalla cartella operativa risolvono:

- `market_data/market_files/market_observer.py`
- `pair_selection/selector_files/pair_metrics_updated.py`

Il secondo modulo espone `fixed_horizon_returns(samples, horizon_seconds,
max_lag_seconds=0.25)`. La chiamata dell'observer e compatibile; nessuna modifica
necessaria. I quattro test esistenti sui ritardi e il nuovo test di integrazione
verificano il percorso locale effettivo.

Confronto SHA256 prima delle fix:

| Modulo | Cartella operativa | Mirror Project sources |
| --- | --- | --- |
| pair_metrics_updated.py | 15F8F65122ECAC18AFD37287F8A343044F85CCF3E028329E2B03A420AB69576E | BF22DEDD077A728A696485359DD3C77A47E0A4D357538761501A716F429E8519 |
| market_observer.py | 4536A9405DD4087DB8108A6087F2B645ECE497366A36B013143CA52B04A7D01E | 4536A9405DD4087DB8108A6087F2B645ECE497366A36B013143CA52B04A7D01E |

Il mirror contiene metrics con firma a due parametri e matching temporale esatto:
il mismatch segnalato riguarda quindi l'abbinamento dei file sincronizzati, non
gli import del bot operativo. Anche la copia nella cartella di lavoro Codex del
19 settembre usa la firma precedente. Nessuna di queste copie e stata modificata.

## Correzioni e decisioni

- F1: `record_market_state()` scarta bid/ask None, non finiti, <= 0 o crossed
  prima di modificare qualsiasi serie o estremo della finestra. `ask == bid`
  positivo resta valido (spread zero). Mid e spread evitano overflow intermedi
  con prezzi finiti molto grandi. Il contratto di ritorno resta `None`.
- F3: `calculate_depth()` restituisce `None` se almeno un lato e vuoto.
  Il solo chiamante produttivo, `depth_loop()`, invalida entrambe le depth e i
  relativi timestamp, continua lo stream e ripristina i dati al book completo
  successivo. Non pubblica zero come misura reale e non mantiene depth vecchia
  artificialmente utilizzabile. Ticker e flow restano invariati.
- Nessun catch generico aggiunto: gli errori di programmazione restano visibili.
  Le coppie senza campioni utilizzabili vengono saltate dal percorso esistente.
  Se nessuna coppia produce un profilo valido, resta il `ValueError` esplicito
  gia previsto; non viene presentata un'osservazione vuota come riuscita.
- La validazione F1 riguarda i prezzi bid/ask; questa batch non estende la
  validazione a quantita, timestamp, livelli malformati o crossed order book.
- F2, Quote Engine, import ccxt e altri refactor restano invariati.

## Verifica

Comando completo: `python -B run_tests.py` dalla cartella del repository.
Ambiente: Python 3.14.7, ccxt gia disponibile. Nessuna connessione exchange,
nessun ordine; i cinque script live sono esclusi dal runner esistente.

- Baseline: **73 test passati, 0 falliti**.
- Nuovi test eseguiti prima delle fix: regressioni riprodotte (9 metodi;
  27 failure e 8 error nei relativi casi/subtest), inclusi IndexError e
  interruzione della costruzione dei profili per spread invalido.
- Dopo le fix: **82 test passati, 0 falliti/errori**, inclusi 9 nuovi metodi.
- `git diff --check`: superato.

Copertura aggiunta: quote crossed, zero/negative, NaN/infinite/None su entrambi
i lati, buffer vuoto e popolato immutato, recupero dopo scarto, quote locked,
prezzi molto grandi, errore per simbolo errato, book senza bid/ask/entrambi,
conservazione delle unita e della fascia depth, task depth vivo con invalidazione
e recupero. Integrazione con observer, metriche e costruzione profili reali:
coppie sane sopravvivono, coppie invalide sono saltate e una coppia recupera.

Il log completo e il diff sono consegnati con la batch. La suite offline non
certifica il comportamento su traffico reale; non sono stati eseguiti test live.
