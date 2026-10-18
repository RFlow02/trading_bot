# STARK — Engineering Optimization & Market Discovery Review (V1)

Branch `feat/engineering-optimization-v1`, basato su `feat/targeted-research-observation-v1` @ `3d0059b`.
Codice qualificato dopo la review avversariale: **`edb7873`** (vedi [Correzioni dopo la review](#correzioni-dopo-la-review)).
Nessuna modifica a master. Nessuna chiamata MEXC live, nessun ordine, nessuna sessione Shadow/Paper.
Le evidenze grezze (profili, report delle corse, confronti) sono elencate nel
[manifest macchina](evidence/MACHINE_REPORT.json) con i relativi SHA-256.

## Risposte alle tre domande

1. **Quanto è più veloce la suite completa senza perdere controlli?**
   - Prima: `python -B -s run_tests.py` impiega **1.091 s** (base pulita `3d0059b`, 4.145 test).
   - Dopo: `python -B -s -m tools.run_suite FULL` impiega **191 s** di mediana su tre corse a macchina
     libera (187–193 s), cioè circa **5,7× più veloce**, sotto il target di 5 minuti.
   - La suite finale ha 4.191 test (4.145 originali + 46 nuovi) ed è **completamente verde**: 0 FAIL, 0 ERROR,
     3 skip documentati, sia in sequenziale sia in FULL.
   - Dopo la review (`edb7873`, fase seriale estesa a 6 moduli): FULL 190, 207 e 213 s, tutte e tre identiche al
     sequenziale. Durante questa verifica la macchina aveva un carico esterno: il sequenziale ha impiegato 1.258 s
     invece di 1.091.
   - Ogni test è confrontato **per identità ed esito** con il riferimento sequenziale, non solo per numero.
   - Nessun test è stato escluso, rinominato o indebolito. I 4 moduli che misurano tempo fisico girano da soli
     in una fase seriale finale.
2. **Balanced Discovery seleziona un campione davvero più informativo?** **Non dimostrato.**
   - Lo dimostrano i dati: è più *diversificato* (5 regioni spread×volume su 9 contro 1–3 di Legacy e Pareto) e la
     struttura delle regioni è perfettamente stabile.
   - Però dentro ogni regione il simbolo scelto è quasi casuale: Jaccard 0,086 con il 5% di rumore.
   - Nella sua unica campagna 5 osservazioni su 9 sono fallite al warm-up e 1 solo profilo era completo.
   - Le cause sono diagnosticate e affrontate con policy opt-in (sotto). La dimostrazione richiede le campagne
     della [pre-registrazione](PREREGISTRATION.md).
3. **Targeted Research è pronta per una prima osservazione pubblica IOTX/ZK senza bypass né cambi di contratto?**
   **Sì, come osservazione Research.**
   - L'audit non ha trovato bypass, fallback silenziosi o problemi di memoria.
   - Il dry run offline su metadata reali ammette entrambi i simboli con i parametri nativi.
   - Un esito favorevole del Selector non è atteso con certezza: le coperture del 17/10 erano 0,71 e 0,66
     (vedi la [guida](IOTX_ZK_GUIDE.md)). Nessuna affermazione di profittabilità.

## 1. Suite di test

### Profilazione (prima di ottimizzare)

Profilo sequenziale per test (`tools/test_profile.py`, osservazione pura del `load_tests` originale):

- **Tempo:** wall 1.083 s contro 466 s di CPU di processo. Il processo resta inattivo per più della metà del
  tempo (fsync/SQLite, processi figli, attese reali).
- **Concentrazione del carico:** 154 test sopra 1 s pesano 620 s. I moduli più pesanti sono Recovery ed
  Evidence: `test_long_run_bounded_v4` 89 s, `test_streaming_evidence` 68 s, `test_journal_codec` 68 s,
  `test_g2_bounded_checkpoint` 44 s.
- **Macchina:** Ryzen 7 7800X3D (8 core, 16 thread), 31 GB di RAM, NVMe QLC (Crucial P3 Plus, fsync lento e
  bimodale). Defender ha la protezione in tempo reale attiva.

### Soluzione

`tools/run_suite.py` esegue **moduli interi** in interpreti separati (`-B -s`, `PYTHONHASHSEED=0`), così le fixture
di classe e di modulo mantengono la loro semantica e due worker non condividono mai un modulo:

- **Pianificazione:** ordinamento LPT con i tempi misurati (`tools/suite_schedule.json`); i moduli piccoli sono
  raggruppati fino a circa 6 s.
- **Fase seriale:** dopo la fase parallela, da soli, girano i moduli che **eseguono codice con un budget di tempo
  fisico**: il ciclo shadow con budget di blocco dell'event loop, le corse temporizzate di `lr_timed`, le asserzioni
  dirette su delta di `monotonic`. I moduli sono `test_long_run_timed`, `test_fwd_safety_v2`, `test_shadow_consumer`,
  `test_trial_qualification`, `test_raw_market_recorder` e `test_mexc_scoped_recovery`. Tre di questi sono stati
  osservati fallire sotto carico; nessuna soglia è stata toccata.
- **Verifica d'identità:** ogni modulo della raccolta gira una sola volta e gli ID eseguiti coincidono con
  quelli raccolti, ciascuno una volta sola. Moduli mancanti o doppi, test doppi, crash dei worker ed errori di
  fixture vengono riportati e rendono la corsa non verde. Lo provano 16 test e 7 mutazioni dedicate.
- **Riferimento sequenziale:** resta `python -B run_tests.py` (stessa raccolta, stesso ordine). In alternativa
  `tools.run_suite FULL --sequential` (un solo interprete, ordine di raccolta).

### Benchmark (stesso hardware, nessuna corsa concorrente)

| Esecuzione | Test | Wall | Note |
|---|---:|---:|---|
| `python -B -s run_tests.py` (base `3d0059b`) | 4.145 | **1.091 s** | 2 FAIL, 6 ERROR (pin ambiente), 3 skip |
| profilo sequenziale, base | 4.145 | 1.083 s | CPU 466 s, picco 620 MB |
| `run_suite FULL`, solo commit runner (a) | 4.155 | 195 s | identità ed esiti della base identici, più 10 test del runner |
| profilo sequenziale, branch finale `62d9fe5` | 4.186 | 1.091 s | 0 FAIL, 0 ERROR, 3 skip; CPU 469 s |
| `run_suite FULL`, branch finale ×3 | 4.186 | **187 / 191 / 193 s** | 0 FAIL, 0 ERROR, 3 skip; identità ed esiti identici al sequenziale finale (1.091 s); CPU worker ~930 s; picco RAM per worker ~353 MB |

Curva per numero di worker (prima della fase seriale; stesse identità): 6 → 249 s, 8 → 235 s, 12 → 187 s,
16 → 160 s. La CPU totale cresce da 737 a 932 s: il limite non è la CPU ma il **disco**. Sotto contesa
`test_evidence_archive` passa da 31 s a circa 160 s; è una singola classe con fixture condivise, non è
divisibile e fa da percorso critico.

**Limite quantificato:** con questa macchina il wall non scende sotto il tempo del modulo più lungo sotto
contesa (circa 160 s), più la fase seriale (circa 15–23 s). Un ulteriore guadagno richiede meno contesa I/O.

**Correzione d'ambiente proposta, non applicata** perché tocca le impostazioni di sicurezza: un **Dev Drive** di
Windows 11 (ReFS, modalità performance di Defender) da usare come temp dei test con
`tools.run_suite FULL --temp-root D:\stark_tmp`. Il codice e le semantiche di fsync e del journal restano invariati.

`run_suite INTEGRATION --base 3d0059b`: 116 moduli, 1.949 test, 187 s (include sempre i moduli Recovery del
percorso critico). `run_suite FAST` per il solo commit dei test d'ambiente: 3 moduli, 57 test, 15 s.

Ripetibilità: 9 corse parallele (6/8/12/16 worker) più 4 corse di stress a 16 worker, confrontate per identità
con il sequenziale. Gli unici scostamenti venivano dai due moduli con budget fisici ora in seriale; tutte le
corse successive con la fase seriale sono identiche.

### Comandi PowerShell

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
# FULL: ogni test della raccolta run_tests.py, verificato per identità
& $py -B -s -m tools.run_suite FULL
# INTEGRATION: FAST + tutti i test integration/recovery/orchestration
& $py -B -s -m tools.run_suite INTEGRATION
# FAST: solo i moduli di test che importano (transitivamente) un modulo cambiato rispetto a -base
& $py -B -s -m tools.run_suite FAST --base HEAD
# Riferimento sequenziale (invariato)
& $py -B run_tests.py
# Confronto per identità tra due corse (sequenziale JSON o directory SUITE_REPORT)
& $py -B -s -m tools.compare_runs RIFERIMENTO.json CARTELLA_CORSA
```

Opzioni: `--jobs N` (predefinito 16 o il numero di CPU), `--output DIR` (predefinito
`%TEMP%\stark_suite\<timestamp>`), `--temp-root DIR`, `--sequential`. Il report `SUITE_REPORT.json` contiene:
- esiti per test, identità e problemi;
- secondi per modulo;
- CPU totale e picco di RAM per worker;
- i file cambiati che hanno determinato la selezione FAST/INTEGRATION.

**FAST** non può produrre un falso verde (correzione della review, commit `378d5a3`):

- **Selezione vuota:** `NO_TESTS_SELECTED`, exit code **2**, nessun worker avviato, verdetto scritto nel report.
  Una corsa che non esegue alcun test termina con `NO_TESTS_EXECUTED`, sempre con exit code 2. Ogni report riporta
  `verdict` = `PASS` / `FAIL` / `NO_TESTS_*`.
- **Selezione ristretta:** avviene solo se ogni modifica è un modulo Python con almeno un test dipendente
  tracciabile staticamente.
- **Ritorno all'intera raccolta (`ESCALATED_TO_FULL`), con il motivo registrato:**
  - file non Python (configurazione, dati, documentazione);
  - moduli rimossi o rinominati (`git diff --name-status --no-renames`);
  - modifiche al runner o a `run_tests.py`;
  - file fuori dal grafo degli import;
  - moduli modificati senza test dipendenti tracciabili.
- **Dipendenze implicite:** i nomi di modulo scritti in stringhe (`importlib`, `-m nome`, `runpy`) contano come
  dipendenze. Un modulo che importa con un nome non letterale (`run_tests` e altri due) dipende da tutto, quindi i
  suoi dipendenti sono sempre selezionati.

FAST resta un'analisi statica conservativa e non sostituisce FULL prima di un merge. **INTEGRATION** aggiunge sempre
tutti i test integration/recovery/orchestration.

### Problemi d'ambiente (8) e skip (3)

Gli 8 test non verdi storici erano tutti `environment differs from frozen pin`:
- tre configurazioni di ricerca congelate fissano l'host della campagna, `Windows-11-10.0.26200`;
- questa macchina ora è `10.0.26300`.

Soluzione scelta (commit `97d3631`):
- le configurazioni congelate e il controllo di produzione restano **invariati**;
- i test di comportamento usano una copia con l'ambiente corrente;
- nuovi test verificano che un `os` o una `python_version` diversi siano ancora rifiutati, anche da `run_smoke`
  prima di creare l'exchange. Le 2 mutazioni che rimuovono il controllo vengono rilevate.

I 3 skip documentati (`test_g2_bounded_checkpoint` e `test_long_run_bounded_v4`, replay incrementale e confronto
v3/v2) restano invariati e identici in ogni corsa.

## 2. Audit di Targeted Research (Codex, `3d0059b`)

- **Confini rispettati:**
  - solo Research: TARGETED è rifiutato fuori da `RESEARCH` e con `max_iterations ≠ 1`;
  - nessun ordine e nessuna credenziale, che il runner rifiuta;
  - nessuna sostituzione e un'unica finestra simultanea;
  - esito esplicito per ogni simbolo richiesto, anche nei fallimenti precoci;
  - fail-closed, con `COMPLETE` declassato a `PARTIAL` a ogni esito non PASS.
- **Verifiche rieseguite:**
  - i test del percorso Targeted, Balanced, runner e orchestratore passano: 170 test focalizzati, compresi i nuovi;
  - il differenziale di Codex (13 scenari Legacy/Balanced) dà report **identici byte per byte** tra la base e
    questo branch, con lo stesso SHA-256 registrato da Codex (`de70a43d…460d`).
- **Overhead:**
  - `sample_evidence` conserva *riferimenti* ai buffer nativi dell'observer: zero copie e zero lavoro per
    campione;
  - i buffer parziali sopravvivono ai fallimenti; la memoria cresce linearmente con la durata (1.200 campioni
    per simbolo a 600 s; report di circa 744 KB; picco Python sotto 5 MB nel dry run);
  - `admit` esegue un audit O(N) dell'intero universo per l'unicità del market ID: accettabile e necessario.
- **Duplicazione:** `raw_market_metadata` e `api_symbols` vengono scritti prima in `run_selection` e poi di nuovo in
  `admit`, con valori identici. La prima scrittura è intenzionale, perché conserva l'evidenza se un fallimento
  arriva prima dell'ammissione (correzione di Codex). Non è un difetto e non è stata modificata.
- **Esito:** nessun cambiamento alla semantica di campionamento.

## 3. Discovery

### Diagnosi dai dati reali (campagna Balanced, 17/10/2026, snapshot di sabato sera UTC)

- **Warm-up falliti (5 su 9):** il ticker era fresco (32–103 ms), ma il **book non è mai diventato
  consumabile**. `BookSupervisor` richiede almeno 2 delta dopo lo snapshot, e i book poco attivi non li ricevono
  in 30 s. È una misura di attività del book, non un difetto da aggirare.
- **Profili respinti (tutti e 4):** il motivo comune è `post_fill_move_sample_count`, troppo pochi trade come
  proxy di fill in 180 s. IOTX e ZK hanno fallito anche la copertura (0,71 e 0,66, per campioni non freschi).
- **Lo spessore del top-of-book nello snapshot non predice il warm-up:** POLS aveva 4 USDT ed è andato bene, KSM
  740 USDT ed è fallito.
- **Legacy e Pareto sono attratti dai token azionari** (`conceptPlates` "Tokenized Stocks"): uno spread massimo a
  mercati sottostanti chiusi è un artefatto dell'orario, non un'opportunità.

### Confronto riproducibile su dati identici (`research.discovery_comparison`)

Il prescreen viene ricostruito con le primitive congelate e deve coincidere con quello registrato (911
candidati); altrimenti il confronto si ferma. Budget 5:

| Policy | Regioni coperte | Stabilità simboli (Jaccard, 5% rumore) | Stabilità regioni | Esiti osservati |
|---|---:|---:|---:|---|
| LEGACY | 3/9 (un solo quantile di spread) | 0,18 | 0,79 | non osservati |
| BALANCED | 5/9 | 0,09 | 1,00 | 4 warm-up falliti su 5 |
| PARETO | 1/9 | 0,30 | 0,96 | non osservati |

Metrica pre-registrata sulla campagna Balanced: **2,0 profili completi per slot-ora** (1 su 9 osservati).

### Miglioramenti implementati (tutti opt-in; Legacy e Balanced senza flag restano byte-identici)

1. **`PROBED_DISCOVERY_V1`:** ordine Balanced più una **sonda di osservabilità** breve, eseguita con l'observer
   esistente e gli stessi limiti di freschezza.
   - Ammette solo candidati con book consumabile e frazione registrata ≥ 0,8.
   - La sonda non alimenta l'attività dell'orchestratore e non viene mai unita alla finestra finale.
   - Poi una sola finestra congelata.
   - Budget finiti e registrati: batch ≤ 10, candidati sondati ≤ 50 (predefinito 15).
2. **Veto di fattibilità post-fill** (`min_post_fill_feasibility`): una richiesta pubblica degli ultimi trade per
   candidato. Si esclude un candidato solo se la probabilità di Poisson di raggiungere il minimo del Selector su
   entrambi i lati, nella durata dichiarata, è quasi nulla.
   - È un limite superiore: ogni campione richiede un trade sul suo lato.
   - Un errore della richiesta è tecnico e ferma l'acquisizione.
3. **Rappresentante più osservabile per regione** (`members_per_cell`): si sondano fino a N membri per regione e
   si sceglie il più osservabile.
4. **Prescreen multi-snapshot** (`--prescreen-snapshots K --snapshot-interval-seconds S`): coordinate di
   allocazione mediane; un candidato che esce dai filtri dichiarati in un qualsiasi snapshot viene escluso come
   instabile.
5. **Feature descrittive:**
   - spread in tick;
   - tag di settore del venue (`info.conceptPlates`);
   - età del listing secondo il venue (`info.firstOpenTime`).

   Veti dichiarati facoltativi: `--exclude-concept-plates`, `--min-venue-listing-age-days`. Tag sconosciuti con
   una lista d'esclusione portano a esclusione, mai a un pass.
6. **Annunci di listing** (`--listing-announcements`): snapshot fornito dall'operatore, solo veto.
   **`UNKNOWN` non diventa mai `SAFE`**; nessun contratto di rilascio legge questo dato.
7. **Pre-registrazione** della metrica di informatività e del protocollo multi-campagna.

**Qualifica:**
- 46 nuovi test deterministici: 16 per la policy Probed, 12 per l'arricchimento, 16 per il runner, 2 per i pin
  d'ambiente;
- mutazioni avversarie: vedi la sezione **Mutazioni** qui sotto (20/20 rilevate con evidenza di esecuzione);
- differenziale Legacy/Balanced identico byte per byte.

## Correzioni dopo la review

Una review avversariale indipendente ha trovato due difetti, entrambi corretti.

- **A. FAST fail-open** (`378d5a3`): su un albero pulito FAST eseguiva zero test e restituiva exit code 0. Ora:
  - una selezione vuota produce `NO_TESTS_SELECTED` con exit code 2;
  - le modifiche non tracciabili staticamente fanno ripartire l'intera raccolta;
  - 5 test avversariali su repository git sintetici ne verificano il comportamento (dettagli sopra).
- **B. Conteggio delle mutazioni d'ambiente** (`docs`): vedi la sezione **Mutazioni**.
- **Durante la verifica:** una corsa FULL su `378d5a3` ha avuto 1 FAIL in `test_trial_qualification`
  (`SHADOW_LOOP_BLOCK_BUDGET_EXCEEDED`). Quel modulo esegue il ciclo shadow di `test_shadow_consumer`, che era già
  seriale, ma lui girava in parallelo. In `edb7873` la fase seriale segue una regola esplicita invece dei fallimenti
  osservati: entrano `test_trial_qualification` e, per prudenza, `test_fwd_safety_v2`, che esegue corse `lr_timed`.
- **Verifica finale su `edb7873`:**
  - sequenziale (stesso codice dei test di `378d5a3`): 4.191 test, 0 FAIL, 0 ERROR, 3 skip;
  - FULL ×3: 190, 207 e 213 s, tutte identiche al sequenziale per identità ed esito;
  - FAST su albero pulito: exit code 2, `NO_TESTS_SELECTED`.
- **Nota:** il commit `edb7873` contiene anche la rinomina del vecchio `mutations.json` in
  `mutations_v1_SUPERSEDED_invalid_count.json`, che era già in staging e non è citata nel suo messaggio.

## Mutazioni (harness V2, dopo la review)

**Correzione di un errore di questo lavoro.** Il primo conteggio "16/16" era sbagliato. Il mutation runner V1 usava
`python -m unittest`, che non raccoglie i test funzionali di Stark. Le mutazioni `environment_pin_not_enforced` e
`reconnect_environment_pin_not_enforced` terminavano con `NO TESTS RAN` (exit code 5) e venivano contate come
rilevate: le rilevazioni valide erano 14 su 16. Quel risultato è conservato come
`evidence/mutations_v1_SUPERSEDED_invalid_count.json` e non va usato.

L'harness V2 (`evidence/mutation_runner.py`) applica regole rigorose:

- usa la raccolta reale (`tools.suite_worker`, quindi `run_tests.module_suite`);
- dichiara per ogni mutazione i test bersaglio, che devono essere raccolti, eseguiti e verdi nella copia pulita;
- considera **KILLED** solo un test bersaglio realmente eseguito che fallisce un'asserzione (FAIL, oppure
  `AssertionError` / `Failed: DID NOT RAISE` di pytest);
- tiene a parte un'eccezione generica nel corpo del test (**KILLED_BY_EXCEPTION**);
- classifica come **INVALID**, mai come rilevamento, errori di import, raccolta o fixture, bersagli non eseguiti e
  ancore ambigue;
- usa un watchdog (`faulthandler`, 120 s) che registra lo stack: il blocco conta come **KILLED_WATCHDOG** solo se il
  test in corso è un bersaglio e lo stack passa dal file mutato. Altrimenti è un problema dell'harness (INVALID).

Esito (`evidence/mutations.json`):

- **20 mutazioni su 20 rilevate:** 19 KILLED da asserzione, 1 KILLED_WATCHDOG; 0 sopravvissute, 0 INVALID.
- **Baseline pulita:** 98 test eseguiti, tutti i bersagli verdi.
- **Mutazioni d'ambiente:** intercettate da `DID NOT RAISE ValueError`.
- **`probe_budget_unbounded`:** il test bersaglio resta bloccato in `settle()` nel `probed_discovery.py` mutato, mentre
  nella copia pulita termina in millisecondi.
- **Prima esecuzione V2:** aveva 1 INVALID (`fast_empty_selection_reported_green`), perché l'ancora compariva due
  volte nel file e la mutazione non era mai stata applicata. L'ancora è stata resa univoca e la mutazione rieseguita;
  quel risultato è conservato come `evidence/mutations_v2_run1_anchor_invalid.json`.

## Decisioni aperte (per l'operatore)

1. **Dev Drive per la temp dei test** (impostazioni di sicurezza Windows): sotto contesa I/O potrebbe ridurre il
   wall. Da decidere e da misurare.
2. **Ricongelare i tre pin `os`** delle configurazioni di ricerca solo se servirà rieseguire quelle campagne su
   questo host: richiede una riqualifica documentata. Non necessario per la suite.
3. **Prove live di `PROBED_DISCOVERY_V1`** secondo la pre-registrazione: nessun default cambia prima.
4. **Fonte di annunci di delisting:** oggi solo uno snapshot fornito dall'operatore. Una fonte automatica e
   qualsiasi uso fuori da Research richiedono un contratto approvato.
5. **Integrazione nell'orchestratore:** `PROBED` è già accettato dal percorso Research dell'orchestratore, che
   azzera l'attività alla finestra finale. Usarlo in campagne reali è una scelta operativa da approvare.

## Debito tecnico segnalato (non modificato)

- Diversi script di benchmark impostano `argtypes` su `ctypes.windll.psapi.GetProcessMemoryInfo`, che è
  condiviso dal processo: un accoppiamento nascosto tra moduli. I nuovi strumenti usano istanze `WinDLL` private.
- `test_evidence_archive` (una classe, fixture di classe pesante) è il percorso critico della suite parallela.
  Dividerlo in classi indipendenti ridurrebbe il wall, ma cambierebbe la struttura delle fixture: va proposto
  separatamente.
