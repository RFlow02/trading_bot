# Review avversariale — Market Research Pair Selector V2

Data: 2026-10-18. Oggetto: branch `feat/market-research-pair-selector-v2` a `96267cb` (M0–M4 di Codex).
Ambito: solo offline. Nessuna chiamata MEXC, nessuna acquisizione live, nessun ordine, nessun Paper.
Baseline E3B-4, Risk, Health, OMS, Accounting, Recovery, Quote Engine, consensi e gate di rilascio non sono stati
toccati. Soglie V1, freshness, tolleranza markout e default 500 ms sono invariati.

`EVIDENCE_MANIFEST.json` resta il congelamento della consegna M4 e non è stato riscritto: per i file elencati sotto
i suoi digest descrivono `96267cb`, non lo stato dopo la review.

## Esito in breve

La review esterna aveva ragione su `BUDGET_EXHAUSTED`. Cercando oltre, sono emersi altri sette percorsi in cui il
valutatore V2 o andava in crash o emetteva uno stato sbagliato, `RESEARCH_CANDIDATE` compreso. A questi si aggiungono
quattro limiti operativi del recorder e della CLI. Sono tutti corretti e ognuno ha un test che fallisce sul codice
originale.

## Difetti del valutatore (`research_selector_v2.evaluate_campaign`)

Riproduzione: `stark_evidence/v2_review_20261018/reproduce_v2_defects.py`, eseguita sulla stessa fixture originale
di Codex prima e dopo le correzioni (`reproduction_before.json`, `reproduction_after.json`).

| ID | Scenario | Prima (`96267cb`) | Dopo |
|----|----------|-------------------|------|
| R1 | finestre duplicate, budget terminale | `BUDGET_EXHAUSTED` | `CAMPAIGN_INVALID` |
| R2 | indipendenza non dichiarata, budget terminale | `BUDGET_EXHAUSTED` | `NOT_ASSESSABLE` |
| R3 | finestra fallita senza evidenza di canale | crash `KeyError` | `ACQUISITION_FAILURE` |
| R4 | finestra senza clock | crash `TypeError` | `CAMPAIGN_INVALID` |
| R5 | blocchi fortemente autocorrelati dichiarati indipendenti | `RESEARCH_CANDIDATE` | `NOT_ASSESSABLE` |
| R6 | finestre valutate con soglie V1 diverse | `RESEARCH_CANDIDATE` | `CAMPAIGN_INVALID` |
| R7 | candidato basato su gate di proprietà vacui (min ≤ 0 su metriche non negative) | `RESEARCH_CANDIDATE` | `NOT_ASSESSABLE` |
| R8 | proxy censurati dalla fine della finestra contati come mancanti | missing 27% | missing 0%, censura riportata a parte |

R7 riguarda la fixture stessa di Codex (`SelectorConfig(1.,.8,1.,0.,0.,…)`). Lì due gate di proprietà non potevano
mai fallire, quindi i test "candidate" dimostravano meno di quanto sembrava. La fixture dei test usa ora soglie non
vacue (`.5, .5`).

## Emendamento al protocollo (M3)

Prima le ragioni di natura diversa finivano mescolate in un'unica lista. Ora sono divise in quattro classi disgiunte
(`reason_classes`), ciascuna con un proprio stato. La precedenza è questa:

1. `DATA_INVALID`
2. `ACQUISITION_FAILURE`
3. **`CAMPAIGN_INVALID`** (nuovo): il design o il contratto dell'evidenza non è valido, e più osservazione non lo
   ripara. Casi: finestre mancanti, extra o duplicate; regimi; clock; canale mancante; sovrapposizioni; dominio di
   clock; registrazione riusata; strumenti misti; non 7 gate V1; configurazione V1 diversa tra finestre.
4. `OBSERVED_UNSUITABLE`, se lo strumento è escluso.
5. **`NOT_ASSESSABLE`** (nuovo): un'ipotesi manca o è contraddetta dai dati, oppure la categoria dello strumento è
   ignota, oppure il candidato poggerebbe su gate vacui.
6. `INSUFFICIENT_EVIDENCE` per una carenza puramente osservazionale. Diventa `BUDGET_EXHAUSTED` solo al budget
   terminale e solo se tutte le ragioni rimaste sono osservazionali.
7. `OBSERVED_UNSUITABLE`, se un gate di proprietà V1 fallisce.
8. `RESEARCH_CANDIDATE`.

Altre regole:

- **Falsificazione dell'indipendenza.** Si usa l'autocorrelazione lag-1 one-sided tra mediane di blocchi
  *adiacenti della stessa finestra*, centrate sulla media della propria finestra, con la correzione di primo ordine
  del bias di centraggio (+1/m per m blocchi). Il test scatta solo con `n ≥ 20` blocchi.
  - Il bound è Bonferroni sulla famiglia di 4 celle lato × orizzonte, `z = inv_cdf(1 − 0.05/4) = 2.2414`, diviso per
    `sqrt(coppie)`.
  - Non accoppia mai blocchi di finestre diverse o separati da un blocco vuoto.
  - Le differenze di livello tra regimi non sono dipendenza seriale.
  - Superare il test non prova l'indipendenza: il test può solo falsificarla.
  - Un'autocorrelazione negativa o assente non blocca.
  - Il campo descrittivo originale `lag_one_block_correlation` (serie concatenata) resta riportato e invariato.
- **Censura.** Un orizzonte che termina dopo la fine della finestra è censura per design, non un esito mancante. Il
  selector la esclude dal missing ratio. Il builder la riporta in `censored_by_window_end` e
  `unavailable_observable`; i campi esistenti restano invariati.
- **Provenienza V1.** Ogni finestra riporta `selector_config_sha256` e `v1_admission` (`NATIVE_WARMUP` oppure
  `RESEARCH_QUOTES_ONLY`).

## Rigore misurato (batteria Monte Carlo seeded, sintetica)

Script: `evidence/selector_rigor_battery.py`; risultato: `evidence/selector_rigor_battery.json`; 2000 campagne per
caso. Le campagne sono costruite dal selector V1 reale su un profilo fisso: 3 finestre da 10 blocchi, mediane di
blocco i.i.d. (oppure AR(1)), 30 blocchi per cella.

| Misura | Codex `96267cb` | Primo fix `684b271` | **Finale** |
|--------|-----------------|---------------------|-----------|
| Mercato che rispetta tutte le ipotesi → candidato | 100% | 99.55% | **99.0%** |
| Stesso mercato + proxy censurati → candidato | **0%** | 99.55% | **99.0%** |
| Stesso mercato, finestre a livelli diversi (regimi) → candidato | 100% | **0%** | **99.0%** |
| Dipendenza AR(1) φ=0.3 / 0.6 / 0.9 segnalata | 0% / 0% / 0% | 18% / 76% / 98% | 15% / 62% / 90% |
| 1–3 corruzioni di design/ipotesi/dati: candidato, crash o `BUDGET_EXHAUSTED` | **61.5%** | 0% | **0%** |
| Singola corruzione (16 tipi × budget sì/no): esiti errati | 20/32 (6 candidati, 4 crash, 10 budget) | 0/32 | 0/32 |

Come leggere la tabella:

- **Errore del primo fix (`684b271`).** Il test lag-1 girava sulla serie concatenata delle mediane di blocco. Così
  la differenza di livello tra regimi, che il design stesso richiede (almeno due), veniva scambiata per dipendenza:
  il 100% dei mercati con regimi diversi finiva in `NOT_ASSESSABLE`. Il fix finale usa solo coppie adiacenti
  interne alla finestra, centrate e con correzione del bias.
- **Falsi allarmi per lunghezza di finestra.** Sono rimasti tra 0.6% e 1.0% con 7, 10, 20 e 30 blocchi per
  finestra, con o senza regimi diversi.
- **Potenza su φ=0.6.** Cresce con la lunghezza della finestra: 30% (7 blocchi), 56% (10), 97% (20), 99.5% (30).
  Finestre corte non identificano una dipendenza debole.
- Il test lag-1 è un controllo di falsificazione e non sostituisce un modello di dipendenza validato.
- La batteria misura la regola decisionale, non la qualità dei mercati scelti.

## Recorder

| Modifica | Effetto misurato |
|----------|------------------|
| Writer a batch: un solo hop di thread per batch, fino a 512 record (`RawMarketRecorder`) | 40 000 eventi reali DOT/NMR/ASTER: 7 811 → **20 679 record/s**, CPU 5.6 → 1.9 s, byte di output identici |
| Gzip deterministico livello 1 (`events.jsonl.gz`, `mtime=0`, nessun nome file) | 33.7 MB → **3.17 MB** (10.6×), throughput 19 027 record/s (−8%) |
| `--record-max-mib` (4–512, default 64), budget sui byte non compressi | permette finestre su mercati liquidi (circa 8.6 MiB/min per simbolo attivo misurati) |
| Preflight della capacità dei checkpoint (4096 righe per simbolo) prima di qualsiasi connessione | prima l'errore emergeva solo dopo la finestra live (≈13 min a 200 ms) |
| Limiti di capacità presi dalla configurazione di osservazione invece che hardcoded | coerenza con freshness configurata |

Benchmark: `evidence/recorder_benchmark.py` e `evidence/recorder_benchmark.json`. Misura la capacità del writer, non un
rate di mercato.

### Causa radice del rischio di overflow della coda

I record vengono prodotti dall'event loop. Il writer scrive in un thread che deve riprendersi il GIL. Quando il loop è
occupato (parsing del feed, observer), un thread in attesa ottiene il GIL solo allo switch interval di CPython, 5 ms.
Il vecchio writer faceva un hop di thread **per ogni record**, quindi sotto carico la sua capacità scendeva verso
un record per handoff. È lo stesso ordine di grandezza dei rate reali di più simboli attivi.

Esperimento offline (`evidence/recorder_contention.py`, `evidence/recorder_contention.json`), con 3000 eventi reali
DOT/NMR/ASTER, arrivi cadenzati, loop occupato al 25/50/80% e coda da 256 come in Research:

| Rate, loop occupato | Per record: picco / drop | A batch: picco / drop |
|---------------------|--------------------------|-----------------------|
| 200/s, 80% | 37 / 0 | 15 / 0 |
| 1000/s, 80% | 98 / 0 | 59 / 0 |
| 3000/s, 50% | 135 / 0 (236 in una replica) | 119 / 0 |
| 3000/s, 80% | **256 / 59% persi** | **121 / 0** |

Cosa ne segue:

- Con il batch il backlog dipende dagli arrivi per handoff del GIL, non più dalla velocità di scrittura. I rate
  reali registrati nell'adoption soak sono circa 76 record/s per simbolo attivo, e il backlog massimo osservato nei
  run reali è 44.
- Resta un solo meccanismo di perdita: un loop saturo al 100%, oppure uno stallo lungo
  `capacità / rate` (circa 1.7 s a 150 record/s). Lì nessun writer nello stesso processo può tenere il passo, e una
  coda più lunga sposterebbe solo il limite.
- In quel caso la registrazione fallisce chiusa (`UNAVAILABLE`), e `max_queue_backlog` resta nel manifest per
  misurare il margine in ogni run.

Garanzie:

- Il batching non cambia i byte (`test_batched_output_equals_one_by_one_output`).
- Un errore a metà batch conta ogni record non scritto come perso, mai in silenzio.
- Il loader accetta solo `identity/events.jsonl` (legacy) e `gzip/events.jsonl.gz`. Verifica entrambi i digest
  (file e payload) e decomprime entro il budget. Un gzip troncato, anche se ricollegato a digest validi, viene
  rifiutato.
- Le registrazioni legacy non compresse producono evidenza byte-identica.

## Altri file controllati

- `research_bootstrap.py`: `FIRST_DELTA_SEED` è single-flight e fail-closed, senza retry. Nessun difetto.
- `research_readiness.py`: l'unico difetto erano i limiti hardcoded, ora corretto.
- `market_observer.py` (diff): l'ammissione solo-quote resta confinata a Research e il campionamento V1 resta nativo.
  La provenienza ora è etichettata.
- `research_evidence.py`: il replay è causale, con deduplica, `known_at` e lower bound della copertura. Corretto il
  riepilogo della censura.
- `build_research_evidence.py`: fail-closed su `UNAVAILABLE` con `open('xb')`. Nessun difetto.
- `research_v2_fixture.py`: sintetica e guidata dall'observer reale. Nessun difetto.
- `qualify_research_v2.py`: la riga 15 puntava a un test rinominato, ora corretta. Aggiunte le righe 19–26 per i
  difetti di questa review. Riesecuzione: PASS, evidenza nativa identica nelle tre modalità.
- `evidence/verify_audit.py`: è una copia rieseguita dello script di attribuzione warm-up dell'audit architetturale.
  Il docstring cita ancora il percorso originale. È evidenza congelata, quindi non l'ho modificata.

## Verifica

- Test mirati V2, recorder e runner: tutti verdi.
- FULL indipendente su `96267cb`: 4361 test (4358 ok, 3 skip).
- FULL dopo la review: 4380 test (4377 ok, 3 skip), PASS (`stark_evidence/v2_review_20261018/full_review_round2`).
  Confronto per identità con la FULL di `96267cb` (`compare_codex_vs_round2.json`): nessun test ha cambiato stato.
  Le uniche differenze sono:
  - due test del selector rinominati, perché l'aspettativa cambia di proposito: `…is_budget_exhausted` →
    `test_only_an_observational_shortfall_at_terminal_budget_is_budget_exhausted` e
    `…is_insufficient_and_no_imputation` → `…is_not_assessable_and_no_imputation`;
  - 21 identità nuove: selector 13 (di cui le 2 rinominate sopra), evidence/recording 6, batching del recorder 2.
- Qualifica M4 rieseguita con 27 righe avversariali: PASS, evidenza nativa identica nelle tre modalità.
- `REVIEW_EVIDENCE_MANIFEST.json` registra lo SHA-256 di ogni file cambiato dalla review rispetto a `96267cb`.

## Cosa resta ignoto

- Nessun miglioramento della selezione live è dimostrato. Non esistono registrazioni Research reali, e tutti i
  dataset di Codex sono sintetici (`EXTERNAL_DATASETS.json`). Il passo successivo che darebbe evidenza empirica è una
  campagna pubblica pre-registrata, che richiede un'autorizzazione separata.
- Su un loop saturo, o con uno stallo più lungo di `256 / rate`, la coda del recorder può ancora riempirsi. In quel
  caso la perdita viene contata e la registrazione diventa `UNAVAILABLE`, mai promossa. `max_queue_backlog` misura
  il margine in ogni run.
- Indipendenza e missingness MNAR restano ipotesi dichiarate: il valutatore può falsificarle, non certificarle.
- Le soglie V1 e quelle di sufficienza (20 blocchi, 20% missing, 80% copertura) restano scelte di design
  conservative, non soglie economiche validate.
