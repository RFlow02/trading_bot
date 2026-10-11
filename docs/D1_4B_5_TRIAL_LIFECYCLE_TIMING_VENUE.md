# STARK — D1.4B-5 / Trial Lifecycle, Durable Timing, LastTrade & Venue

**Esito: software ACCEPT WITH CONDITIONS; experimental readiness NOT READY; operational readiness UNQUALIFIED. Nessuna sessione Paper live avviata, nessun ordine reale, nessuna credenziale.** I tre blocker di D1.4B-4 sono stati affrontati. La chiusura del trial è risolta e verificata; il riferimento lastPrice e i filtri venue sui PLACE effettivi sono implementati. Il budget durevole resta non qualificabile con la durabilità frozen (DELETE + EXTRA), e una Shadow pubblica ha rivelato un nuovo blocker di Clock (slew wall/monotonic di 62 ppm contro una tolleranza fissa di 5 ms).

Baseline `c740b52de9d58f78eafd52f10d66204b6ec6b5ef` (D1.4B-4) = master = origin/master. Implementazione e audit sono dello stesso autore: **l'audit qui sotto non è indipendente** e va trattato come auto-revisione strutturata con evidenze riproducibili. Evidenze integrali fuori dalla repository in `stark_evidence/d1_4b5`.

## 1. Soluzioni scelte e alternative confrontate

| Blocker | Soluzione implementata | Alternativa valutata | Criterio decisivo |
| --- | --- | --- | --- |
| Riaperture a fine trial | Finestra di apertura dichiarata nel GENESIS, sticky; dopo la chiusura `QuoteConfig` a target zero (QuoteEngine/OMS originali pianificano solo CANCEL) più guard "nessun PLACE" prima del PREPARED; drain tramite i cicli ristretti nativi; `halt()` invariato | Regola Risk nativa via nuovo `ControlInputs` (cambia catalogo, `RiskConfig`, whitelist `cancel_resting` e ogni `RiskDecision` journalata); kill manuale con drain (cambia lifecycle e latch) | Correttezza equivalente; contratti frozen toccati: solo l'owner Recovery e un'estensione compatibile del GENESIS, contro Risk v1 (catalogo, config, codec di ogni RiskDecision) o il lifecycle HARD_STOP |
| lastPrice assente | `LastTradeTracker` alimentato dall'adapter con i soli trade già accettati dal driver; riferimento = massimo event time tra i trade disponibili entro D; tie conservati come insieme | REST `ticker`/`trades` al momento della decisione (lookahead o latenza, nessun ordinamento rispetto a D); `bookTicker` (non contiene lastPrice) | Solo il flusso trade fornisce causalità e provenance originali |
| Budget completion | Benchmark I/O del `DurableJournal` nativo con payload reali; budget derivati con bound Clopper-Pearson sulla probabilità di stop per trial | WAL+FULL / PERSIST+EXTRA misurati sugli stessi payload | WAL riduce la coda di 25× (p99,9) ma cambia il contratto di durabilità frozen: **non adottato senza autorizzazione** |

## 2. Implementazione

| File | Modifica |
| --- | --- |
| `recovery/recovery_files/trial_contract.py` (nuovo) | `OpeningWindow` (`max_opening_cycles`, `close_at_local_ms` opzionale), `VenueContract` (market CCXT canonico, età massima dell'ultimo trade, coerenza con `ExecutionConstraints`, precondizione di banda), `trial_payload`. |
| `integration/integration_files/last_trade.py` (nuovo) | `LastTradeTracker` / `LastTradeReference`: finestra bounded (256), nessuna dedup propria, filtro di availability entro D, massimo per exchange time, tie conservati. |
| `recovery/recovery_files/state_bridge.py:175-218` | GENESIS: chiave opzionale `configuration.trial` nel fingerprint; i GENESIS v1 senza `trial` restano accettati e byte-identici. |
| `recovery/recovery_files/fresh_session.py:512-534` | `_opening_status`: chiusura sticky per conteggio cicli o cutoff locale, precondizione venue a D, solo dopo i controlli di skip. |
| `recovery/recovery_files/fresh_session.py:682-704` | Guard prima del PREPARED: nessun PLACE se le aperture sono chiuse; ogni PLACE effettivo verificato con `check_candidate` per ogni prezzo del tie; i CANCEL non sono mai verificati. Override a target zero passato al loop frozen. |
| `recovery/recovery_files/recovery_coordinator.py:181` | `drain_status()` in sola lettura; parametri `opening_window` e `venue` pass-through. |
| `integration/integration_files/market_event_adapter.py:186` | Alimenta il tracker con prezzo decimale originale e availability originale, pre-sessione inclusa. |
| `integration/integration_files/timing_envelope.py:79-160` | `exceedance_upper_bound`, `derive_budget`, `commit_tail_budget`, `opening_plan`. |
| `recovery/recovery_benchmarks/benchmark_trial_timing.py` (nuovo, opt-in) | Benchmark I/O durevole e traiettorie complete con finestra e drain. |
| `research/run_mexc_supervised_shadow.py` | Diagnostica Shadow: tracker e precondizione venue a ogni osservazione; execution sempre disabilitata. |

## 3. Evidenze

### 3.1 Lifecycle

80 traiettorie native nel passaggio di verifica (piano frozen, cadenza 250 ms, finestra di 6 cicli, P = 1.000 ms, RTT sintetico 300 ms, 0 ETH / 1.000 USDT, SQLite reale):

- **80/80** drenate (nessun ordine attivo, coda Paper vuota) in 22 cicli.
- **60** CLEAN (certificato nativo, successore ammesso).
- **20** con fill da 0,3 ETH durante il cancel pendente: drenate ma `HALT_NOT_CLEAN`, perché non flat (nessun flatten).
- Cicli a finestra chiusa: 1.280, di cui 1.200 senza comandi, 80 solo CANCEL, **0 PLACE**.

Primo passaggio con i budget D1.4B-4: 80/80 drenate in 18–19 cicli, coerenti con il forecast nativo di 18/19.

### 3.2 Durable timing

Benchmark I/O: payload reali di una traiettoria nativa `timed_churn`, stesso volume, 31.000 COMMIT per modalità.

| Modalità | p50 | p99 | p99,9 | max | >100 ms | >200 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| DELETE + EXTRA (contratto frozen) | 3,57 | 11,30 | 165,03 | 215,43 | 85 | 3 |
| WAL + FULL (non autorizzata) | 1,99 | 4,88 | 6,41 | 28,54 | 0 | 0 |
| PERSIST + EXTRA (non autorizzata) | 3,84 | 8,72 | 18,25 | 39,87 | 0 | 0 |

Esecuzioni separate della stessa modalità frozen hanno massimi di **2.879 ms** (6.200 COMMIT) e **1.574 ms** (12.400 COMMIT): la coda non è stazionaria. La causa probabile è la creazione e cancellazione del file `-journal` a ogni COMMIT (filesystem o antivirus Windows); non è verificata.

Regola dei budget (`commit_tail_budget`): soglia per COMMIT tale che il bound Clopper-Pearson al 95% sulla probabilità di superamento mantenga P(stop per trial) ≤ 2,5% per ciascun budget (≤ 5% insieme, union bound), più il p99 CPU misurato.

| Piano derivato | Broute | Bfeedback | Cadenza | Finestra | Cicli | Deadline Risk |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| DELETE + EXTRA (frozen) | 213 ms | 239 ms | 250 ms | 6 | 30 | 3.739 ms |
| WAL + FULL (non autorizzata) | 42 ms | 63 ms | 200 ms | 13 | 30 | 1.863 ms |
| PERSIST + EXTRA (non autorizzata) | 44 ms | 73 ms | 200 ms | 13 | 30 | 1.873 ms |

Verifica out-of-sample del piano frozen (1.760 cicli): D→route oltre 213 ms in **5** cicli, D→completion oltre 239 ms in **5** (massimi 287,9 / 297,9 ms). Il budget derivato **non regge fuori campione**. La durabilità frozen non è stata modificata (fsync, `synchronous=EXTRA`, DELETE, ordine dei COMMIT invariati).

Il Clock delle traiettorie è sintetico: il guard CycleClock usa osservazioni prescritte, quindi i superamenti CPU/I/O sono misurati a parte. **Nessuna misura di questo documento è una deadline operativa.**

### 3.3 LastTrade, venue e Shadow pubblica

Shadow pubblica bounded (piano D1.4B-4, 90 s, solo endpoint pubblici, execution disabilitata) con il tracker attivo:

- Su 589 osservazioni complete, la precondizione venue è aperta 555 volte e bloccata 34 volte per trade "stale" (> 2.000 ms).
- Età dell'ultimo trade ricalcolata dai frame originali (wall-based, include l'offset non qualificato): p50 786, p95 1.930, p99 2.309, max 2.372 ms. Gap massimo tra trade 2.498 ms.
- La coda nella metrica del runner (p99 44 s) è un artefatto: il prefix iniziale viene convertito a lotti di 64 frame e il tracker parte in ritardo.

La Shadow si è **fermata in modo fail-closed** dopo circa 80 s di ACTIVE: `Shadow decision Clock is incoherent`. Il wall clock di questo host scorre più lento del monotonic con uno slew lineare di **62 ppm** (−4,99 ms in 80,5 s). È coerente con il drift dichiarato di 100 ppm, ma supera la tolleranza fissa wall/monotonic di 5 ms. D1.4B-4 aveva osservato al massimo 1,92 ms.

### 3.4 Equivalenza, mutazioni, regressione

- **Equivalenza legacy** su 17 traiettorie (4 profili × 0/10/25/100 checkpoint più il riproduttore CANCEL), stesso UUID deterministico su `c740b52` e su D1.4B-5 senza trial: journal SQLite byte per byte, report di riconciliazione, stato, Accounting, conteggi e ragioni Risk identici; marker 13/13 identici a meno del percorso di output.
- **Mutation check 13/13 rilevati**: override a target zero, guard PLACE, chiusura per conteggio, cutoff temporale, precondizione venue, check del PLACE effettivo, `trial` nel GENESIS, lookahead, ordine per arrivo, collasso del tie, staleness, mismatch dei vincoli, regola di budget. Due mutanti inizialmente non rilevati hanno portato a rafforzare i test (nessun indebolimento).
- **Test nuovi**: `test_trial_lifecycle` (11) e `test_trial_timing` (4).

- **Suite completa finale** `python -B run_tests.py`: 3.316 test (3.301 di D1.4B-4 + 15 nuovi) in 248,2 s; 3.308 passati, 2 FAIL + 6 ERROR. Sono gli otto problemi Research storici, con identità, tipo, causa (`environment differs from frozen pin`, 14 occorrenze in entrambi i log) e traceback identici alla suite D1.4B-4, a meno di una riga vuota finale del log. Il runner mantiene exit 1.
- Test mirati (lifecycle, timing, adapter, trial qualification): 45/45 OK; mutation check 13/13 dopo lo spostamento di `LastTradeTracker` in `integration`.
- **Git**: unico hook attivo `post-commit` (push verso origin), nessun bypass. Modifiche locali dell'utente (`market_universe_updated.py`, `run_tests.py`, `Claude outputs/`) preservate ed escluse dal commit. Source pin CCXT invariati.

## 4. Audit (auto-revisione, non indipendente)

### CRITICAL

Nessuno trovato nel perimetro software verificato.

### HIGH

**H1 — Budget durevole non qualificabile con la durabilità frozen.** `durable_journal.py` (DELETE + EXTRA, invariato).
- *Riproduttore*: `benchmark_trial_timing io` (code fino a 2.879 ms) e `trial` con `plan_pass2.json` (5+5 superamenti su 1.760).
- *Assunzione non dimostrata*: stazionarietà della latenza di storage.
- *Raccomandazione minima*: task autorizzato per WAL + FULL (o PERSIST + EXTRA), che includa la compatibilità dei lettori `mode=ro` con WAL (file `-shm`) e la prova di durabilità a crash; in alternativa, accettare esplicitamente una probabilità di stop misurata.

**H2 — Tolleranza wall/monotonic incompatibile con l'orizzonte.** `ClockQualification.wall_monotonic_tolerance_ns` = 5 ms nel piano; `clock_anomalies` confronta con l'anchor fisso.
- *Riproduttore*: Shadow pubblica, `observations.ndjson` (deriva lineare −62 ppm).
- *Raccomandazione minima*: derivare la tolleranza come jitter + drift dichiarato × orizzonte dall'anchor (per esempio 5 ms + 100 ppm × 180 s ≈ 23 ms) e ripetere la Shadow per tutta la durata. Non serve modificare codice frozen.

### MEDIUM

- **M1** — La banda venue è valutata a D con l'ultimo trade disponibile, mentre la venue la applica all'arrivo dell'ordine (~1,6 s di exchange time dopo) con il proprio lastPrice. Nessun margine di sicurezza: in mercati veloci Paper può accettare ordini che MEXC rifiuterebbe. Incertezza dichiarata; raccomandazione: margine di banda esplicito, dichiarato nel GENESIS. `trial_contract.py:96-114`.
- **M2** — Stato di apertura e riferimento lastTrade per ciclo non sono journalati: sono restituiti solo in `TimedCycleResult.opening`. La chiusura è ricostruibile (GENESIS più START); la precondizione venue solo dalle evidenze raw del feed. Raccomandazione: persisterli nelle evidenze del runner (estendere il journal richiederebbe un cambio di schema).
- **M3** — Una violazione venue di un PLACE porta a quarantena `CYCLE_FAILED` (fail-closed) invece di saltare il PLACE. La precondizione sul top la previene per quote non incrocianti. `fresh_session.py:686-690`.
- **M4** — Il tracker parte in ritardo durante la conversione a lotti del prefix (runner Shadow). Un futuro runner live deve aprire solo con backlog di conversione nullo; oggi nessun runner lo impone.
- **M5** — La regola dei budget presuppone COMMIT indipendenti e una sola anomalia per ciclo; la stazionarietà è smentita dai massimi tra run diversi.

### LOW

- **L1** — Firme pubbliche estese in modo additivo (`initialize_fresh_session`, `TimedCycleResult.opening` con default `None`).
- **L2** — `_genesis` accetta qualunque oggetto JSON in `trial` (inerte per restoration e inspection); la sessione verifica solo la propria dichiarazione. `state_bridge.py:217-218`.
- **L3** — La chiusura sticky è ridondante finché cicli e tempi locali sono monotoni: mutante equivalente, protezione solo difensiva. `fresh_session.py:521-525`.
- **L4** — Nel benchmark di traiettoria il tracker è alimentato direttamente; il percorso adapter → tracker è coperto dai test con driver reale.
- **L5** — `drain_status()["complete"]` non implica una riconciliazione MATCH: lo decide `halt()`.

### Checklist

| Area | Esito |
| --- | --- |
| Opening window immutabile e durevole | Sì: GENESIS, fingerprint, sticky; manomissione rilevata (test). |
| Cutoff temporale monotono | Sì: conteggio cicli o tempo locale della decisione, sticky (test). |
| Nessun PLACE dopo la chiusura | Sì: 0/1.280 cicli chiusi; guard prima del PREPARED con START conservato (test). |
| DRAIN con QuoteEngine/OMS originali | Sì: target zero passato al loop frozen; CANCEL dal diff OMS. |
| Nessuna falsa decisione Risk / bypass Health | Sì: Risk valuta input reali (nessuna proposta); Health invariato; kill manuale preserva HARD_STOP (test). |
| Nessun falso clean halt; quarantena e restart refusal | Sì: `halt()` invariato; non flat → HALT_NOT_CLEAN e successore rifiutato (test). |
| Equivalenza legacy | Sì: byte per byte su 17 traiettorie. |
| Benchmark I/O rappresentativo | Payload reali, stesso volume, 31.000 COMMIT; non stazionario (H1). |
| Budget non arbitrari | Regola statistica esplicita; fallisce fuori campione (H1). |
| Durabilità SQLite preservata | Sì: nessuna modifica. |
| Timing envelope | `opening_plan` riproduce il forecast nativo 7/4 (test). |
| Sintetico contro operativo | Dichiarato in ogni misura. |
| Fault storage terminali | Sì: test esistenti più nuovo test nel drain. |
| Provenance, lookahead, dedup, cutoff D, fuori ordine, staleness | Sì (test e mutazioni). |
| Filtri venue sul PLACE effettivo, CANCEL non bloccati | Sì (test); M1 e M3. |
| Incertezza lastPrice dichiarata | Sì (M1, M4). |
| Journal e GENESIS coerenti; Accounting e OMS | Sì (test, equivalenza). |
| Source pin, test non indeboliti | Pin invariati; test solo aggiunti o rafforzati. |
| Research failure storici | Vedi verifica. |
| Git hooks e modifiche utente | Vedi verifica. |

## 5. Giudizi

- **Software correctness: ACCEPT WITH CONDITIONS.** Lifecycle, venue e lastTrade sono corretti nel perimetro testato, con equivalenza legacy e mutazioni rilevate. Condizioni: M2 e M3 accettati o corretti.
- **Experimental readiness: NOT READY.** H1 e H2 impediscono un trial che non si fermi per budget o Clock con probabilità dichiarata.
- **Operational readiness: UNQUALIFIED.** Clock e P restano condizionali; la completezza dei trade è best-effort pubblica; non esiste un runner live Paper.

## 6. Decisione

**ACCEPT WITH CONDITIONS** per l'incremento software; **nessun trial Paper autorizzato**. Condizioni mancanti per il primo trial:

1. Decisione sulla durabilità: task autorizzato WAL + FULL (o PERSIST + EXTRA) con prova di crash, oppure accettazione esplicita di una probabilità di stop misurata con DELETE + EXTRA.
2. Tolleranza wall/monotonic derivata dal drift e dall'orizzonte, e Shadow pubblica completata per l'intera durata senza fault Clock.
3. Runner live Paper supervisionato che usi driver, adapter, tracker e owner esistenti; persista `opening` per ciclo; apra solo con backlog di conversione nullo; ricontrolli i metadata venue.
4. Decisione sul margine di banda venue (M1).
5. Ripetere la verifica del piano derivato fuori campione, con zero superamenti incompatibili con il target.
6. Autorizzazione esplicita di D1.4B.
