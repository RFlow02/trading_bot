# STARK — D1.4B-7: Supervised Paper Trial Readiness

## 1. Baseline e perimetro

Baseline verificata `bc7b22153ed778f2bf2ccd75fcb128fb6d7140bd` su `master`: HEAD, master, origin/master e remoto concordi prima del lavoro. Hook `post-commit` preservato. Modifiche utente preservate e fuori dal commit: `pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`, `Claude outputs/`.

Contratti frozen letti e **non modificati**: Clock (`causal_clock`, `clock_discipline`, `public_clock`), Recovery (`fresh_session`, `recovery_coordinator`, `state_bridge`, `history_inspection`), DurableJournal (schema v1, WAL+FULL / DELETE+EXTRA), Risk, OMS, PaperExchange, Accounting, opening window e venue gate D1.4B-5. Nessun modulo produttivo esistente è cambiato. Sono cambiati solo due benchmark, con opzioni additive i cui default sono invariati: `max_step_ms` di `trial_run` e le condizioni di carico di `benchmark_wal_clock`.

Nessuna Paper execution-enabled su dati live, nessun ordine reale, nessuna credenziale, nessun endpoint privato. Le esecuzioni simulate (PLACE/CANCEL/fill) esistono solo in replay offline deterministici con owner nativi e wire sintetico.

File dell'incremento:

| Area | File |
| --- | --- |
| Gate A runtime | `recovery/recovery_files/runtime_attestation.py`, `recovery/recovery_tools/stark_runtime.py`, `recovery/recovery_tests/test_runtime_attestation.py` |
| Gate B scheduling | `integration/integration_files/decision_schedule.py`, `integration/integration_tests/test_decision_schedule.py`, `recovery/recovery_benchmarks/benchmark_schedule.py`, `recovery/recovery_tests/test_schedule_frontier.py` |
| Gate C timing | `recovery/recovery_benchmarks/benchmark_wal_clock.py`, `recovery/recovery_benchmarks/benchmark_trial_timing.py` (additivi) |
| Gate D/E runner | `recovery/recovery_files/supervised_trial.py`, `recovery/recovery_files/trial_evidence.py`, `research/run_mexc_supervised_paper.py`, `recovery/recovery_tests/test_supervised_trial.py` |
| Gate F report | `research/paper_trial_report.py` |
| Consegna | questo report, `docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json` |

Evidenze esterne: `C:/Users/flavi/Documents/Python/Progetti/stark_evidence/d1_4b7/`. Runtime dedicato: `C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/`. Entrambi sono fuori dal repository. Gli esiti intermedi falliti sono conservati: `timing_attempt1_harness_bug/`, `gate_c_campaign_attempt1.log`, `schedule_probe/`, `shadow_disabled_1/`.

## 2. Gate A — Runtime SQLite dedicato e riproducibile

**Problema.** Il Python installato (CPython 3.14.7) carica SQLite 3.50.4, vulnerabile al difetto WAL-reset. Un `venv` su Windows non risolve: riusa la cartella `DLLs` dell'interprete base, quindi `_sqlite3.pyd` caricherebbe la stessa `sqlite3.dll`. Il bootstrap D1.4B-6, che faceva un preload via `sitecustomize`, dipendeva dal fatto che il loader riusasse un modulo con lo stesso nome già caricato; era valido per i test, ma fragile come runtime operativo.

**Soluzione adottata: runtime privato estratto dall'archivio ufficiale.**

| Componente | Provenienza | Verifica |
| --- | --- | --- |
| CPython 3.14.7 | `python-3.14.7-amd64.zip` (copia nella cache del Python install manager) | SHA-256 `ac1a727a…aafd0` = valore in `https://www.python.org/ftp/python/index-windows.json` (verificato online) |
| SQLite 3.54.0 | `sqlite-dll-win-x64-3540000.zip` ufficiale | SHA3-256 `f5fb500c…cd45b` = valore pubblicato su `sqlite.org/download.html` (verificato online), confermato su un secondo download indipendente |
| `sqlite3.dll` | estratta dall'archivio verificato | SHA-256 `5ca6a16b…a4656`, valore fissato nel codice |
| 30 distribuzioni terze (chiusura di ccxt, websockets, protobuf, pytest) | site-packages installato | ogni file confrontato col digest del proprio `RECORD` pip prima della copia; versioni fissate nel codice |

`stark_runtime.py build` lavora così:

- Verifica i digest.
- Estrae l'archivio rifiutando, prima di qualsiasi scrittura, i membri con path assoluti, `..` o lettere di drive.
- Sostituisce la DLL e copia le distribuzioni verificate.
- Scrive `stark_runtime.json` con l'hash di tutti i 4.670 file e l'hash dell'albero, poi rinomina la cartella staging.
- Esegue l'attestazione nel nuovo processo.

`verify` ricalcola l'intero albero (risultato VERIFIED). Il Python installato, PATH, registro e librerie condivise non sono modificati.

**Attestazione a runtime** (`attest_runtime`, fail-closed). Controlla:

- che il processo non sia un venv;
- che la versione SQLite sia esattamente 3.54.0;
- che tra i moduli del processo, enumerati via `EnumProcessModules`, ci sia esattamente un `sqlite3.dll`, situato in `<runtime>\DLLs`, con il digest fissato;
- che `_sqlite3.pyd` provenga dal runtime;
- che i file core coincidano con il manifest;
- che non ci sia user-site e che gli import provengano solo dal runtime o dal repository.

Il runner la richiede prima di creare directory, journal o connessioni. Sul Python installato l'attestazione rifiuta con cinque motivi, e `DurableJournal` rifiuta la creazione di un nuovo WAL senza creare file (`installed_runtime_refusal.json`). Il guard di versione nativo resta in vigore su ogni runtime; nessun fallback a DELETE+EXTRA. Gli archivi DELETE storici restano leggibili.

**Riproduzione:**

```powershell
python -B -m recovery.recovery_tools.stark_runtime build --python-archive <python-3.14.7-amd64.zip> `
  --sqlite-archive <sqlite-dll-win-x64-3540000.zip> `
  --site-packages C:/Users/flavi/AppData/Local/Python/pythoncore-3.14-64/Lib/site-packages `
  --output C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0
$R = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
& $R -E -s -B -m recovery.recovery_tools.stark_runtime attest
& $R -E -s -B -m recovery.recovery_tools.stark_runtime verify
& $R -E -s -B run_tests.py
```

Gli archivi di input sono conservati in `stark_evidence/d1_4b7/runtime_inputs/`.

**Prove nel runtime reale.** La suite completa gira nel runtime dedicato, inclusi i test WAL di D1.4B-6: kill reali di processo prima, durante e dopo COMMIT; recovery di WAL non checkpointato; lease liberata dopo kill; reader che trattiene il checkpoint; SQLITE_FULL; IOERR; compatibilità DELETE storica. Esito: tutti superati.

**Limiti.**

- Le prove sono crash di processo, non power-loss fisici.
- I pacchetti terzi sono verificati contro il RECORD installato, non riscaricati da PyPI.
- Il runtime è qualificato per questo host Windows.

**Gate A: QUALIFIED.**

## 3. Gate B — Scheduling monotono e recupero del frontier

Lo scheduler `DecisionSchedule` stabilisce solo *quando* tentare un ciclo. La sessione continua a campionare D, a derivare `target ≤ lower(D) − P` e a possedere tutte le deadline. Le due modalità:

- **RELATIVE** riproduce il loop storico (`start precedente + cadence`).
- **ABSOLUTE** usa slot `origine + k·cadence` sul monotonic originale. Gli slot passati, o quelli più vicini di `min_spacing` (cadence/2) all'avvio precedente, vengono saltati e contati: nessun replay e nessun burst.

Campagna `benchmark_schedule`: 9 scenari × 4 calendari = 36 replay. La timeline è sintetica e dichiarata; owner, Risk, OMS, PaperExchange, Accounting e journal WAL sono nativi e reali. Tutti i valori di frontier, compensation, ACK/CANCEL e Risk sono letti dalla sessione o dal journal. Calendari confrontati: A relativo con `max_step` 200, B assoluto/200, C assoluto/250, D relativo/250.

| Scenario | A ritardo finale | B ritardo finale | C ritardo max → finale | Esito A / B / C |
| --- | --- | --- | --- | --- |
| nominale | 27 | 6 | 0 → 0 | drenati |
| jitter piccolo persistente | 107 | 16 | 0 → 0 | drenati |
| ritardo cumulativo (25 ms pre-D) | 47 | 26 | 0 → 0 | drenati |
| stallo singolo 175 ms | 202 | 206 | 124 → 0 | drenati; ACK A/B 1.782/1.800, C 1.600 ms |
| stallo 450 ms (> cadence) | 477 | 406 | 399 → 0 | **A, B: CANCEL_PENDING_TIMEOUT → quarantena**; C drenato |
| stalli ripetuti 4×230 ms | 944 | 806 | 429 → 0 | **A, B: quarantena**; C drenato |
| COMMIT oltre Bfeedback | — | — | — | fail-closed (`cycle timing budget exceeded`) in tutti |
| route oltre Broute | — | — | — | fail-closed in tutti |
| vicino alla scadenza Clock | — | — | — | skip nativo QUALIFICATION_EXPIRING; halt → HALT_NOT_CLEAN con ordine attivo |

Il ritardo è `lower(D) − P − target` in ms. In tutti i 36 replay sono rispettati: `target ≤ cutoff`, frontier strettamente crescente, START del journal uguale allo stato della sessione, nessun burst (spaziatura minima 151 ms in assoluto). Gli eventi DEFER (uno arriva oltre il cutoff, uno non è ancora disponibile) sono ammessi al ciclo successivo. Gli ACK, i fill e i CANCEL effettivi provengono dal modello Paper. L'inventario residuo di 0,3 ETH dà **sempre** HALT_NOT_CLEAN, mai CLEAN.

**Scelta: C** (calendario assoluto, `cadence = 200`, `max_step = 250`). È l'unica variante con ritardo finale 0 in tutti gli scenari non fail-closed: compensation minima, ACK al valore nominale e sopravvivenza a stalli oltre la cadence. A e B accumulano un ritardo permanente quando `max_step = cadence`, e quel ritardo si traduce direttamente in compensation e quindi in timeout Risk. D recupera, ma eredita la deriva del calendario relativo (ACK +36 ms con jitter). `max_step 250 > cadence` è un parametro del profilo già esistente, non un cambio di contratto.

## 4. Gate C — Budget e Risk sotto latenza reale

Misure CPU e I/O reali (WAL+FULL, SQLite 3.54.0, runtime dedicato), Clock e feed sintetici, `cadence 200` / `max_step 250`. Training e fuori campione sono campagne separate e mai mischiate. Condizioni:

- **inattivo**: nessun carico generato dall'harness;
- **I/O controllato**: scritture da 4 KiB con fsync ogni 20 ms, più reader `mode=ro` ogni 25 ms;
- **interferenza esterna**: lo stesso carico più un secondo processo OS con fsync da 1 MiB e loop SHA-256.

Il primo tentativo è fallito per un bug dell'harness ed è conservato.

| Set (cicli) | route p99 / p99,9 / max | completion p99 / p99,9 / max | owner max |
| --- | --- | --- | --- |
| train inattivo (3.960) | 10,6 / 17,0 / 46,8 | 22,1 / 59,9 / 74,1 | 86,4 |
| train I/O (3.960) | 5,8 / 28,5 / 44,9 | 12,4 / 57,9 / 81,2 | 90,5 |
| train esterno (2.640) | 18,8 / 28,4 / 52,5 | 34,7 / 66,7 / **737,3** | **746,9** |
| fuori campione 1, inattivo (1.320) | 7,9 / 41,9 / 44,9 | 16,7 / 50,3 / 53,0 | 64,9 |
| fuori campione 1, I/O (1.320) | 6,5 / 42,4 / **51,4** | 14,3 / 49,0 / 58,0 | 69,7 |
| fuori campione 1, esterno (1.320) | 19,0 / 53,2 / 56,9 | 34,8 / 62,3 / 65,9 | 91,6 |
| validazione 2, inattivo (1.320) | 7,5 / 42,7 / 54,3 | 16,2 / 49,2 / 61,9 | 72,4 |
| validazione 2, I/O (1.320) | 6,1 / 16,4 / 40,8 | 13,1 / 51,0 / 52,0 | 64,0 |
| validazione 2, esterno (1.320) | 19,8 / 60,8 / **712,3** | 38,3 / 72,2 / **725,1** | 734,0 |

Tutti i valori sono in ms. Nessun outlier è stato eliminato.

**Derivazione** (Clopper–Pearson 95 %, target ≤ 2,5 % per deadline su 50 cicli; la condizione operativa dichiarata è inattivo + I/O, aggregati):

1. **Broute.** Il budget derivato dal solo training è 47 ms e **fallisce il primo fuori campione** (1 superamento su 2.640: 51,4 ms in I/O). Non viene adottato. Il candidato 55 ms, già dichiarato in D1.4B-6, è stato **dichiarato prima** (`validation2_predeclared.json`) e verificato su un set nuovo mai osservato: 0 superamenti su 2.640. Il margine è sottile: il massimo osservato è 54,3 ms.
2. **Bfeedback.** Il candidato 77 ms ha 2 superamenti in training I/O (81,2 ms) ed è respinto. I candidati 100, 120, 135 e 150 hanno 0 superamenti in training, nel fuori campione 1 e nella validazione 2. **Scelto 120 ms**: il valore più piccolo con margine ≥ 1,25× sul massimo di training (81,2 ms). 135–150 non aggiungono evidenza, perché nessun campione operativo cade tra 82 e 150, e riducono lo slack della cadence.
3. **Probabilità di stop.** Su training e validazione aggregati (10.560 cicli, 0 superamenti), il limite superiore per trial è 1,41 % per ciascuna deadline e 2,8 % per l'unione. **Interferenza esterna: 8,6–21 % di stop, fuori target.** È quindi un requisito operativo, non un difetto da coprire.

**Envelope nativo**, ricalcolato con `timing_envelope`. Usa la geometria della Q0 pubblica D1.4B-6 (RTT 273 ms) invecchiata di 120 s di bootstrap, P 1.000, latenze Paper 40/70/30/60.

| Parametro | Valore |
| --- | --- |
| Broute / Bfeedback | 55 / 120 ms |
| cadence / max_step / min_spacing | 200 / 250 / 100 ms |
| compensation | 1.655–1.657 ms |
| prima decisione CANCEL dopo PLACE / round trip minimo | ciclo 9 / 18 cicli |
| opening window | 23 cicli + cutoff monotonic di 20,2 s dall'avvio sessione |
| drain previsto / durata minima | fine al ciclo 39 / 3,4 s |
| cicli previsti / massimo dichiarato | 40 / 50 (+10 di margine per slot saltati e stalli) |
| Risk `pending_new` / `cancel_pending` | 1.920 / 1.920 ms (età massima + cadence + Bfeedback) |
| loop guard | 150 ms (owner max 90,5 + lag timer Shadow 36,8, arrotondato a 25) |
| margine Q0 richiesto all'apertura | 50·200 + 120 + 10 + shutdown 5.000 + closure 10.000 + sicurezza 30.000 = 55.130 ms |

Nel Gate B, con C, gli ACK restano ≤ 1.800 ms e i CANCEL ≤ 1.600 ms anche negli stalli, quindi entro i 1.920 ms.

Due limiti di questa derivazione:

- **La durata del trial è limitata dall'evidenza statistica, non dalla Q0.** Con circa 10⁴ campioni senza superamenti, il target 2,5 % regge fino a circa 66 cicli. Trial più lunghi richiedono circa un ordine di grandezza di campioni in più per ordine di durata.
- **La geometria dipende dalla Q0 effettiva.** Per questo il preflight ricalcola l'envelope con la Q0 reale e **rifiuta** se la finestra dichiarata non completa il round trip o se le deadline candidate superano quelle del piano.

## 5. Gate D — Q0 unica per il primo trial

Sequenza implementata in `run_mexc_supervised_paper`:

1. attestazione del runtime;
2. Q0 (20 campioni, keep-alive caldo), con scadenza dichiarata = avvio + bootstrap massimo + margine Q0 richiesto;
3. metadati spot ETH/USDT e controllo della griglia;
4. avvio del feed e bootstrap delle feature;
5. inizializzazione dell'owner (GENESIS con finestra e venue);
6. conversione completa del backlog dei frame;
7. preflight: Health nativa, venue precondition, margine Q0, forecast dalla Q0 reale e backlog = 0;
8. cicli sul calendario assoluto;
9. chiusura sticky della finestra e drain nativo;
10. `halt()` nativo;
11. **una** osservazione indipendente `/api/v3/time` di closure, dopo l'halt e prima della chiusura del feed;
12. chiusura del feed e verifica dell'evidenza.

Durante la finestra ACTIVE non ci sono richieste HTTP: solo il controllo locale `check_live_clock`. Il ricampionamento preventivo D1.4B-6 non è usato dal runner Paper e resta solo per Shadow e diagnostica. Se il margine non basta, il preflight fallisce: nessun PLACE e halt CLEAN. Se la Q0 scade comunque (ad esempio per stalli), la sessione nativa salta con QUALIFICATION_EXPIRING e il runner si ferma: con un'esposizione aperta l'esito è HALT_NOT_CLEAN, verificato offline. Il multi-epoch non è implementato.

## 6. Gate E — Runner integrato, disabilitato per default

`SupervisedTrial` compone solo owner nativi: RecoveryCoordinator, la Clock della sessione, Health, Risk, QuoteEngine, venue gate, OMS, PaperExchange, Accounting, journal, MarketEventAdapter e LastTradeTracker. Non introduce book, reducer, deduplicazione o motore di esecuzione propri.

- **Modalità di default.** È execution-disabled: solo `observe_timed_shadow`, nessuno START, route o avanzamento Paper. Un preflight superato non può armare un trial disabilitato.
- **Abilitazione.** Serve `--execution paper-simulated --consent <file>`. Il consenso ha esattamente sei chiavi:
  - la frase fissa `CONSENT_STATEMENT`;
  - `execution = PAPER_SIMULATED_ONLY`;
  - lo SHA-256 canonico del piano esatto;
  - lo SHA-256 del manifest del runtime;
  - una scadenza;
  - l'operatore.

  Qualsiasi difformità rifiuta. Il consenso non può abilitare ordini reali: l'unica venue della sessione è PaperExchange e un client con credenziali (`apiKey`, `secret`, ecc.) viene rifiutato prima del Q0.
- **Evidenza per ciclo** (`trial_evidence.ndjson`). JSON canonico in catena SHA-256, con flush e fsync per riga e capacità limitata. Ogni ciclo registra:
  - D originale, riferimento Q0, cutoff, target e frontier precedente;
  - compensation e stato della finestra;
  - lastTrade alla decisione e verdetti venue ricalcolati per ogni PLACE e prezzo;
  - azione e motivi Risk, quote originali ed effettive, intenti OMS;
  - risposte Paper con provenance `PAPER_EXCHANGE_SIMULATED`;
  - Accounting, id e hash del checkpoint, hash dei record del journal;
  - durate (chiamata owner, D→route_end, D→feedback, D→return), deadline, drain e top di mercato.

  Sono registrati anche PREFLIGHT, SKIP, CYCLE_FAILED e TRIAL_END (motivo di stop, esito halt). Una catena di hash non protegge l'ultima riga: lo SHA finale viene quindi registrato dal runner in `summary.json` (`evidence_final_sha256`) e verificato come ancora esterna. Senza ancora, l'esito è UNQUALIFIED.
- **Verifica.** `verify_trial_evidence` collega le righe al journal autoritativo: copertura di ogni START (anche dei cicli falliti), D e frontier uguali a START, intenti uguali a PREPARED, azione Risk uguale. Se un'evidenza manca, è alterata, troncata o non collegata, l'esito è UNQUALIFIED. Nulla viene ricostruito, e il journal resta l'unica autorità.

Test offline del motore (12): trial simulato drenato con halt CLEAN ed evidenza qualificata; inventario residuo che dà HALT_NOT_CLEAN, con marker di quarantena e senza `clean_halt`; evidenza alterata, troncata, ri-concatenata senza un ciclo o senza journal che dà UNQUALIFIED; modalità disabilitata senza START; preflight rifiutato per backlog, venue stale, Q0 insufficiente o forecast incompatibile; deadline violata che porta a CYCLE_FAILED coperto; scadenza Q0 che porta allo skip nativo e a HALT_NOT_CLEAN; consenso legato a piano, runtime e tempo; credenziali rifiutate.

## 7. Gate F — Dati MEXC e requisiti economici

- **Completezza dei trade.** Il feed WebSocket resta best-effort. La Shadow D1.4B-6 ha trovato 0 ID confrontabili con REST, quindi la completezza **non è provata** e questo incremento non introduce un feed autoritativo. Tutte le conclusioni su fill, markout e P&L simulati restano **condizionali**: i fill del modello Paper non equivalgono a fill realizzabili.
- **Margine della banda venue** (`venue_band_margin_d14b6.json`, 3.463 pubblicazioni e 1.345 trade originali). Un candidato al touch è stato confrontato con il prezzo dell'ultimo trade pubblico a D+H, per H da 0 a 10 s: **0 violazioni**. Margine minimo verso il bordo `PERCENT_PRICE_BY_SIDE` (±0,5 %): 47,9 bps a H = 0, 46,2 bps a H = 10 s. Movimento massimo dell'ultimo trade: 1,2 / 2,2 / 2,8 / 3,5 bps in 0,25 / 1 / 2 / 5 s.

  **Decisione:** mantengo il controllo `check_candidate` su ogni PLACE effettivo, senza margine aggiuntivo. Il margine osservato è circa 13 volte il movimento massimo in 5 s. Non viene fatta alcuna ipotesi sul lastPrice interno futuro di MEXC: la stima è condizionale a una sola finestra di 6 minuti.
- **Report economico** (`research/paper_trial_report.py`). Legge solo il journal (fee schedule in GENESIS) e l'evidenza. Calcola:
  - quote originali ed effettive, PLACE e CANCEL, ACK, reject, CANCEL_CONFIRMED, fill;
  - fee maker del modello;
  - spread capture rispetto al mid al PLACE e all'osservazione;
  - markout a 1/5/10/25 decisioni (`None` oltre il trial, mai interpolato);
  - inventario ed esposizione massima;
  - P&L realizzato, non realizzato al mid finale, netto e lordo (le fee sono già nei flussi);
  - veto, skip, stop, eventi non ammessi alla chiusura.

  Riporta sempre tre condizioni: fill simulati, feed non provato completo, markout limitato al trial.

## 8. Gate G — Verifica

| Prova | Esito |
| --- | --- |
| Suite completa sul runtime dedicato, codice baseline | 3.343 test; 6 ERROR + 2 FAIL storici Research, identità identiche a D1.4B-6 |
| Suite completa sul runtime dedicato, codice finale | **3.373 test** (+30 nuovi); 6 ERROR + 2 FAIL storici Research: identità e traceback identici a D1.4B-6 (`regression_final.json`, normalizzata solo la radice dell'interprete) |
| Test mirati nuovi | runtime 10, scheduler 5, frontier nativo 3, motore 12 (incluso il report economico) |
| Mutation test | **21/21** mutazioni rilevate da test reali (`mutations.json`). Il primo giro ne aveva rilevate 17/20 (conservato in `mutations_initial.*`): tre test erano deboli (caso Q0 mascherato dal forecast; catena di hash e legame intenti/PREPARED coperti da controlli sovrapposti). I test sono stati rafforzati, nessuno indebolito; è stata aggiunta la mutazione per l'ancoraggio della coda |
| Replay deterministici del lifecycle | 36 replay Gate B più 840 trial nativi Gate C; ogni fill dà HALT_NOT_CLEAN |
| Crash/restart WAL reali | inclusi nella suite sul runtime dedicato (kill di processo prima, durante e dopo COMMIT; recovery non checkpointata) |
| Fuori campione | primo set (Broute derivato fallito e dichiarato); validazione 2 pre-dichiarata superata nella condizione operativa |
| Shadow pubblica execution-disabled col nuovo runner | 2 run; la seconda ha closure CONSISTENT |
| Fault | feed (test adapter), Clock (scadenza, incoerenza), SQLite (FULL, IOERR, kill, runtime vulnerabile), Risk (timeout, deadline), Recovery (quarantena, HALT_NOT_CLEAN) |

**Shadow pubblica col codice finale** (`shadow_disabled_final`, ETH/USDT, solo endpoint pubblici):

- Q0: 20 campioni, intervallo di 398 ms, orizzonte dichiarato 175,1 s.
- Bootstrap: feature complete 62,4 s dopo la Q0, poi conversione completa del backlog.
- 50 decisioni sul calendario assoluto: tutte OBSERVED, venue OPEN 50/50, ritardo p50 3,9 / max 6,4 ms, loop max 49,7 ms (sotto il guard di 150 ms).
- Q0 residua alla closure 95,1 s contro 55,1 s richiesti; closure **CONSISTENT_OBSERVATION**.
- Halt **CLEAN**, journal con il solo GENESIS, evidenza QUALIFIED_EVIDENCE con coda ancorata.
- Margine di banda venue sul nuovo campione (665 pubblicazioni, 301 trade): ≥ 47,5 bps, 0 violazioni.

Run precedenti conservati:

- `shadow_disabled_1` ha rivelato un difetto: la closure veniva tentata dopo la chiusura del client. Corretto spostandola dopo l'halt e prima della chiusura del feed.
- `shadow_disabled_2`, run corretto prima dell'ancoraggio della coda: closure CONSISTENT, halt CLEAN.

Nessuna sessione Paper execution-enabled è stata avviata per completare i test.

## 9. Proposta del primo trial (da autorizzare)

Piano candidato `docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json`, SHA-256 canonico `71ae361d4da36a9973b69e1017de389e3e88a4d7a60d6313f11fe2e7c153dc07`.

- **Durata.** Q0 di circa 175 s complessivi; bootstrap ≤ 120 s. Finestra di apertura di 23 decisioni (4,6 s), con cutoff monotonic a 20,2 s dall'inizializzazione. Al massimo 50 decisioni (10 s ACTIVE), poi drain nativo.
- **Rischio simulato.** 0 ETH e 1.000 USDT simulati. **Proposta da autorizzare:** budget bid di 20 USDT, ask 0, un solo livello. Restano invariati i limiti Risk nativi: inventario 600 USDT notional, rapporto massimo 0,9, perdita e drawdown di sessione. Esposizione massima attesa: un fill parziale o totale di circa 20 USDT.
- **Incertezze dichiarate.**
  - Budget condizionati alla stazionarietà dello storage.
  - P = 1.000 ms condizionale.
  - Completezza dei trade non provata.
  - Assunzioni di skew e drift.
  - Geometria della Q0 effettiva verificata solo dal preflight.
- **Condizioni di arresto (tutte native o fail-closed):**
  - deadline Broute 55 o Bfeedback 120 superata (CYCLE_FAILED e quarantena);
  - Health o Risk VETO o HARD_STOP;
  - timeout pending/cancel a 1.920 ms;
  - QUALIFICATION_EXPIRING;
  - preflight non soddisfatto dopo 5 tentativi;
  - 50 cicli o 50 skip;
  - fault di feed, adapter, evidenza o libro;
  - interruzione dell'operatore (FAULT, poi halt nativo).

  L'esito CLEAN richiede inventario piatto, nessun ordine attivo e riconciliazione MATCH; altrimenti HALT_NOT_CLEAN.
- **Condizioni operative.** Runtime dedicato attestato. Host senza carichi concorrenti pesanti: niente suite, benchmark, compilazioni, backup o scansioni antivirus programmate. Operatore presente. Nessun'altra sessione nello stesso session root.

Template di consenso, da creare **solo** dall'utente, con hash del piano e del manifest che deve verificare lui stesso:

```json
{"statement": "I explicitly authorize exactly one supervised STARK trial with SIMULATED Paper execution on public MEXC ETH/USDT market data. No real order, no private endpoint, no credentials.",
 "execution": "PAPER_SIMULATED_ONLY", "plan_sha256": "<sha256 canonico del piano>",
 "runtime_manifest_sha256": "<manifest_sha256 da stark_runtime attest>", "not_after_wall_ms": <epoch ms>, "operator": "<nome>"}
```

## 10. Blocker residui e rischi classificati

| Severità | Problema | Effetto e requisito |
| --- | --- | --- |
| CRITICAL | Nessun difetto noto nel perimetro verificato | Non equivale a prova dell'assenza di difetti |
| HIGH (operativo) | Interferenza esterna: completion/route fino a 737 ms, stop per trial 8,6–21 % | Host dedicato e quieto durante il trial; altrimenti lo stop fail-closed è probabile |
| HIGH (economico) | Completezza dei trade WS non provata | Fill, markout e P&L simulati restano condizionali; serve evidenza indipendente prima di conclusioni economiche |
| MEDIUM | Margine di Broute sottile (max 54,3 su 55 ms); fuori campione del Broute derivato fallito | Monitorare; un superamento è uno stop fail-closed, non un danno |
| MEDIUM | Durata del trial limitata dalla statistica (~66 cicli al 2,5 %) | Trial più lunghi richiedono altre campagne, non soglie più alte |
| MEDIUM | Interruzione manuale = FAULT, non `manual_kill_switch` nativo in banda | Esito comunque fail-closed (halt nativo o quarantena) |
| MEDIUM | Power-loss e storage fisico non qualificati | I crash di processo non sostituiscono i test di power-cut |
| MEDIUM | Geometria Q0 dal run precedente | Il preflight ricalcola e rifiuta, ma la finestra è fissata nel piano firmato |
| LOW | Budget di quote 20 USDT è una proposta | Richiede autorizzazione esplicita |
| LOW | Otto esiti storici di Research | Identici e preservati, non attribuiti a questo incremento |

## 11. Giudizi

**Software correctness: ACCEPTED** nel perimetro verificato. Composizione solo di owner nativi, nessun contratto frozen modificato, fail-closed preservato, evidenza legata al journal, runtime attestato. Si fonda sulla suite, sul differenziale degli esiti storici, sulle mutazioni, sui replay e sulla Shadow. Non pretende una suite completamente verde.

**Experimental readiness: CONDITIONAL.** Sono positivi: runtime, scheduling, budget validati fuori campione nella condizione operativa, Q0 unica con margine, runner disabilitato con preflight completo e Shadow pubblica coerente. Restano condizionali: la completezza del feed (quindi ogni conclusione economica), la stazionarietà del timing e la geometria della Q0 effettiva (protetta dal preflight).

**Operational readiness: CONDITIONAL.** Ambiente dedicato riproducibile e attestato. Richiede un host quieto e un operatore presente, perché l'interferenza esterna misurata porta fuori target.

**Raccomandazione: CONDITIONAL GO**, non GO. Il sistema è sufficientemente qualificato per **chiedere l'autorizzazione** al primo trial Paper supervisionato, breve e a esecuzione simulata, con durata, rischio, incertezza dei dati e condizioni di arresto dichiarati sopra. L'avvio richiede un consenso separato dell'utente. Questa qualifica non è una dimostrazione di profittabilità.
