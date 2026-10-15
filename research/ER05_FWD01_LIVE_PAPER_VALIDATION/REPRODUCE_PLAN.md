# ER05-FWD-01 — Piano di riproduzione

Ogni riproduzione è offline, senza rete, credenziali od ordini. Usa il runtime pinned
(`stark_runtime/py3.14.7-sqlite3.54.0/python.exe`) e scrive in una directory nuova fuori dal repository.

## Binario L — quattro livelli

### L1. Integrità dell'evidenza

- `verify_trial_evidence(evidence, journal, frames_path=frames.ndjson)` (`recovery/recovery_files/trial_evidence.py:98`) deve
  restituire la catena qualificata e il digest finale registrato nel `summary.json`.
- Lo SHA256 di ogni file deve coincidere con `MANIFEST.json`.
- Il consenso consumato deve corrispondere all'hash del piano e del runtime.

**Esito:** `VERIFIED` o `FAILED`. Con `FAILED` la sessione è invalida.

### L2. Ricostruzione esatta degli owner dal journal

- Con `recovery/recovery_files/history_inspection.py`, `state_bridge.py` e `paper_reconciliation.py` si rigiocano GENESIS e i
  cicli: si ricostruiscono stato OMS, PaperExchange, Accounting e Risk a ogni CHECKPOINT.
- I digest di stato devono essere identici a quelli scritti nel journal. Questa è la riproduzione **esatta**: stesso codice, stessi
  input registrati.
- Da questo si estraggono gli ordini, i fill e l'equity che alimentano il report G7.

**Esito:** `EXACT` o il primo checkpoint divergente.

### L3. Replay dei frame live con la pipeline E3B (dopo G6)

- Il convertitore G6 trasforma `frames.ndjson` in un bundle E2A; seguono `capture.py --verify` e `NativeSource.verify_inputs`.
- Si esegue il runner E3B-4 con un protocollo derivato (`--parent-protocol`) che dichiara lo scenario temporale osservato (latenza
  più compensazione media della sessione).
- **Non è una riproduzione esatta.** Il builder del market state (book causale del driver contro catalogo venue E3B) e il clock
  (CycleClock con Q0 contro ClockScenario) sono diversi.
- Le differenze si classificano così:

| Classe | Significato |
|---|---|
| `TIMING_SCENARIO` | Diversa latenza o compensazione |
| `BOOK_BUILDER` | Diversa vista del book a parità di frame |
| `FEATURE_AVAILABILITY` | Ciclo saltato in un percorso e non nell'altro |
| `MATCHING` | Stesso ordine e stessi print, fill diverso: richiede un'indagine |
| `UNEXPLAINED` | La sessione è invalida per l'economia finché non viene classificata |

### L4. Forchetta `X0`

- Sugli stessi frame, `ALL_PRINTS` contro `EXCLUDE_CONSECUTIVE_X0` (`research/ER05_SIM02_BOOK_ALIGNMENT/align.py`, opzione
  `--exclude-x0`; per il ciclo chiuso, `closed_loop.py` con le stesse due interpretazioni).
- Si riportano entrambe. `EXCLUDE_CONSECUTIVE_X0` non è mai una correzione né il default.

## Binario P — replay deterministici

Per ogni sessione catturata in `stark_evidence/er05_fwd01/P<n>/`:

1. `capture.py --verify --output <bundle>` e `NativeSource.verify_inputs`.
2. Un protocollo derivato per sessione: stessa policy e stessi scenari di `research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json`,
   cambia solo il dataset (manifest e finestra). Il suo SHA256 va registrato in `FREEZE.json` **prima** del replay.
3. `runner catalog`, poi `runner run` per PRIMARY, FEE_STRESS, TIMING_FAST e TIMING_SLOW su ETH (e sulla coorte secondaria), come in
   `research/ER05_E3B4_ECONOMIC_DIAGNOSTICS/REPRODUCE.md`.
4. Ripetere le run PRIMARY con `PYTHONHASHSEED=12345`: `TRACE.jsonl.gz`, `SUMMARY.json` e `ORDERS.json` devono essere
   byte-identici.
5. Analisi congelate, invariate:
   - `analyze` (E3B-4);
   - `diagnose` (EXE-01: A/B/C/D, markout, incroci passivi);
   - `rca` (RCA-01);
   - SIM-02 (`align` / `closed_loop` / `analyze_closed`) con la forchetta `X0`.
6. Con G9, `rest_x0_check.py` generalizzato sul campionatore: abbinamento per (ms, prezzo, quantità, lato) e classi `MATCH`,
   `AMBIGUOUS`, `NO_MATCH_IN_WINDOW`.

### Da verificare in FWD-01P-0 (prima della freeze, offline)

- Alcuni analizzatori hanno default o percorsi pensati per il dataset E2A (per esempio l'help di `diagnose.py --dataset`). Prima
  della freeze bisogna eseguirli su un bundle di prova già esistente (D1.4B-4, oppure una cattura E2A precedente) per confermare che
  accettano un dataset diverso senza modifiche.
- Se serve un adattamento, deve essere solo di percorso, research-only, con un test che dimostri output identico sul dataset E2A
  originale.

## Hash e tracciabilità

`FREEZE.json` (da creare in FWD-01P-0) registra:
- SHA256 di `PROTOCOL.json` e dei file Python di pipeline usati;
- commit di base;
- slot UTC;
- versione del runtime.

Ogni risultato dichiara gli hash degli input e dell'output.
