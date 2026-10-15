# ER05-FWD-01 — Validazione forward in Paper live: prontezza e protocollo (Fase 1)

Fase 1: audit dell'infrastruttura e progetto del protocollo. **Nessuna sessione live è stata avviata.** Nessuna cattura, nessuna API
privata, nessun ordine, nessuna modifica a owner di produzione, strategia o matching. Il commit di base è `944138c`.

## Contenuto

| File | Contenuto |
|---|---|
| [READINESS_AUDIT.md](READINESS_AUDIT.md) | Matrice di prontezza con riferimenti al codice, storia dei trial live, capacità, timing |
| [GAP_ANALYSIS.md](GAP_ANALYSIS.md) | G1–G11: causa, patch proposta (non implementata), test, costo |
| [PROTOCOL.json](PROTOCOL.json) | Protocollo da congelare: due binari, validità delle sessioni, decisione economica, regola di stop |
| [CAMPAIGN_PLAN.md](CAMPAIGN_PLAN.md) | Sequenza raccomandata e risorse |
| [METRICS_SPEC.md](METRICS_SPEC.md) | Domini temporali, classi OBSERVED / SIMULATED / SCENARIO_DEPENDENT / NOT_EVALUABLE, metriche delle sezioni A–D |
| [DATA_EVIDENCE_SPEC.md](DATA_EVIDENCE_SPEC.md) | File grezzi, hash, conservazione, sorgente secondaria dei trade |
| [SAFETY_GATES.md](SAFETY_GATES.md) | Cancelli di avvio, operazione, interruzione e chiusura |
| [ACCEPTANCE_CRITERIA.md](ACCEPTANCE_CRITERIA.md) | Successo operativo, validità, decisione economica, stop |
| [REPRODUCE_PLAN.md](REPRODUCE_PLAN.md) | Riproduzione L1–L4 (live) e replay deterministici (cattura) |
| [offline_forecast.py](offline_forecast.py) → [results/TIMING_FORECAST.json](results/TIMING_FORECAST.json) | Geometria temporale di una sessione lunga, calcolata offline |
| [rest_x0_check.py](rest_x0_check.py) → [results/X0_REST_CHECK.json](results/X0_REST_CHECK.json) | REST `trades` contro stream sugli `X0`, offline su evidenza D1.4B-4 |

## Riproduzione dei due calcoli offline

```bash
cd /c/Users/flavi/Documents/Python/Progetti/trading_bot
PY=/c/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe
E=/c/Users/flavi/Documents/Python/Progetti/stark_evidence
$PY -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline_forecast --q0 $E/d1_4b6/public_shadow/summary.json --output research/ER05_FWD01_LIVE_PAPER_VALIDATION/results/TIMING_FORECAST.json
$PY -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.rest_x0_check --run $E/d1_4b4/public_shadow_final --output research/ER05_FWD01_LIVE_PAPER_VALIDATION/results/X0_REST_CHECK.json
```

## Le 10 domande

### 1. Stark può già fare una sessione Paper forward ETH sicura e limitata?

**Sicura sì; utile no.**
- Il runner supervisionato è solo pubblico e solo simulato per costruzione: nessun client privato, `require_public_only`, consenso
  monouso `PAPER_SIMULATED_ONLY` legato a piano e runtime.
- È già stato usato dal vivo: trial 3–5 `DRAINED`, chiusura CLEAN, `QUALIFIED_EVIDENCE`.
- Però i trial sono durati 32 cicli (circa 6 s) con una policy ridotta. Una sessione di 30 minuti con la policy E3B-4 oggi non
  passa:
  - il costo per ciclo cresce in modo lineare con la storia (G2);
  - l'arrivo maker-only non è configurabile (G1);
  - il preflight va in `IndexError` oltre 100 cicli (G5);
  - le deadline previste (3120–4120 ms) superano i timeout Risk E3B-4 di 3000 ms (G4).

### 2. Quali componenti sono riusabili invariati?

- Driver causale MEXC e decoder protobuf; persistenza dei frame (`shadow_consumer`).
- Clock Q0 e CycleClock; readiness e preflight per ≤ 100 cicli.
- Consenso; `RecoveryCoordinator` con journal WAL; `run_paper_closed_loop_step` con la guardia d'inventario.
- Quote, Risk, OMS, PaperExchange, Accounting.
- Catena d'evidenza e `verify_trial_evidence`; ricostruzione dello stato dal journal; `PublicRESTRecorder`.
- Per il binario P: lo strumento di cattura E2A e tutta la pipeline offline (E3B-4, EXE-01, RCA-01, SIM-02) senza modifiche.

### 3. Cosa impedisce una sessione auditabile ed economicamente interpretabile?

- **Bloccano la sessione:** G1, G2, G3 (piano E3B-4), G4 (decisione sui timeout), G5, G8 (riqualificazione offline).
- **Bloccano l'audit economico:** G6 (convertitore frame → bundle) e G7 (report economico dal journal).
- **Interpretazione.** Anche dopo le patch, la latenza effettiva verso la venue Paper sarebbe di circa 2,4–3,2 s contro i 150 ms
  di E3B-4. L'economia live sarebbe quindi uno scenario temporale diverso e non un confronto diretto.

### 4. Si può catturare abbastanza per riprodurre offline?

**Sì.**
- **Binario L.** Byte originali di ogni frame con ricevute e clock, journal durevole e catena d'evidenza. L1 e L2 sono riproduzioni
  esatte già possibili oggi; L3 richiede G6 e non è esatta (differenze classificate).
- **Binario P.** Il bundle E2A è già l'input nativo della pipeline offline: replay deterministici byte-identici con due hash seed,
  come in E3B-4.

### 5. Le sorgenti pubbliche secondarie riducono l'incertezza sugli `X0`?

**Poco.** Nella prova D1.4B-4:
- 138 `X0` su 138 trovano corrispondenza 1:1 nel REST `trades`, con lo stesso lato, `isBestMatch = true` e `isRpi = false`;
- gli `X0` sono quindi trade best-match ordinari, non RPI e non aggregazioni;
- però il REST ha `id = null` e il lato non è indipendente (stesso exchange, stesso dato);
- la finestra REST copre circa 133 s;
- l'eseguibilità degli `X0` contro i nostri ordini resta **NOT_EVALUABLE**.

Un campionatore continuo (G9) può misurare se la caratterizzazione è stabile tra sessioni, ma non può risolvere la domanda. La
forchetta `ALL_PRINTS` / `EXCLUDE_CONSECUTIVE_X0` resta obbligatoria e `EXCLUDE` non diventa mai il default.

### 6. Quali incertezze restano dopo il forward testing?

Il forward Paper non elimina nessuna delle incertezze di esecuzione: le replica su dati nuovi.

Restano:
- la posizione in coda e la quota di fill sui print al nostro prezzo;
- l'impatto delle nostre quote sul flusso, cioè la selezione avversa contro la nostra presenza reale;
- la latenza reale di ordini e cancel MEXC;
- l'aliquota di fee dell'account;
- l'eseguibilità degli `X0` e le regole di self-trade;
- la completezza del feed (best effort).

Il forward riduce invece l'incertezza **statistica**, cioè se le perdite osservate in E2A dipendono da quella sessione, e quella
**operativa** del binario L.

### 7. Qual è l'ingegneria minima per FWD-01A?

G1, G2, G3, G4 (decisione), G5 e G8, più G6 e G7 per l'audit: **circa 8–12 giornate**.
- G2 (replay incrementale dell'audit con prova di equivalenza) è il termine dominante e il più rischioso, perché tocca contratti
  frozen della recovery.
- G1 e G5 toccano owner di produzione e richiedono autorizzazione esplicita.
- Nessuna patch è implementata in questa fase.

### 8. Quale evidenza qualifica FWD-01A come successo?

I criteri O1–O11 di [ACCEPTANCE_CRITERIA.md](ACCEPTANCE_CRITERIA.md), **indipendenti dal P&L**:
- nessun percorso privato;
- 1800 s completati con `DRAINED` e chiusura CLEAN;
- `QUALIFIED_EVIDENCE`;
- costo per ciclo stabile (p99 del blocco del loop ≤ 250 ms, pendenza ≤ 20%);
- ≥ 95% degli slot eseguiti;
- nessun fail-stop del feed;
- invarianti Risk e OMS rispettate;
- riproduzioni L1 e L2 esatte, L3 classificata;
- report completo con le classi dichiarate.

### 9. Come verificherà FWD-01B se le perdite persistono fuori da E2A?

- **Formato.** 4 sessioni ETH nuove e valide (binario P: 2 h ciascuna, in 4 giorni diversi, slot UTC 00/06/12/18 preregistrati),
  con la strategia congelata e nessun parametro cambiato.
- **Unità.** La sessione.
- **ECONOMIC_FAILURE** se in ≥ 3 sessioni su 4 il P&L è negativo con entrambe le estremità della forchetta `X0`, e la mediana del
  markout a 5 s è negativa con entrambe.
- **CONDITIONAL_EVIDENCE** solo se il P&L resta positivo anche dopo aver tolto la banda di bias ottimistico, con markout ≥ 0 e
  nessuna sessione dominante.
- **Altrimenti** altre 4 sessioni, poi NO_DEMONSTRATED_EDGE.

Il binario L (FWD-01B-L) segue le stesse regole, ma in uno scenario temporale più lento.

### 10. Quando si smette di sviluppare la strategia attuale?

Con **ECONOMIC_FAILURE** o **NO_DEMONSTRATED_EDGE** secondo la regola qui sopra. Da quel momento:
- niente ottimizzazione dei parametri, niente INV-02, niente nuovi filtri sulla strategia invariata;
- qualunque lavoro successivo è una nuova ipotesi di strategia, preregistrata a parte.

Se invece l'esito è CONDITIONAL_EVIDENCE, il passo successivo non è il trading live: è la progettazione separata di una validazione
con esecuzione reale minima e controllata, con analisi dei rischi propria e una decisione esplicita.

## Verdetto

**BLOCKED_BY_EVIDENCE_GAPS**

- **Non BLOCKED_BY_SAFETY_GAPS.** La sicurezza è READY: nessun percorso privato, consenso, fail-stop e catena d'evidenza sono già
  qualificati e usati dal vivo.
- **Non READY_AFTER_MINIMAL_FIXES.** Le correzioni non sono minime: circa 8–12 giornate su contratti frozen della recovery. Inoltre
  la capacità di reggere sessioni lunghe non è qualificata ed è anzi **contraddetta** dai benchmark D1.4B (costo lineare). Il fix
  G2 richiede prima una prova di equivalenza.
- **L'interpretazione economica del binario L resta debole anche dopo le patch**, per la latenza effettiva di circa 2,5 s.

La domanda economica principale (le perdite si ripetono fuori da E2A?) **non** richiede il binario L: è rispondibile oggi con il
binario P, a rischio e costo quasi nulli.

## Prossima singola azione

**Approvare e congelare il binario P (FWD-01P-0):**
1. creare `FREEZE.json` con lo SHA256 di `PROTOCOL.json`, i file di pipeline, i 4 slot UTC e il runtime;
2. eseguire `capture.py --check` sulla configurazione;
3. verificare offline che gli analizzatori accettino un dataset diverso da E2A (`REPRODUCE_PLAN.md`).

Facoltativamente, includere il campionatore REST G9.

La prima cattura live resta un passo successivo, che richiede un'autorizzazione esplicita.
