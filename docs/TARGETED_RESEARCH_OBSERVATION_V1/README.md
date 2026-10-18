# Targeted Research Observation V1

> Aggiornamento operativo (Engineering Optimization V1): verifica offline del percorso IOTX/ZK a 600 s su metadata reali, aspettative e lettura dell'esito in [IOTX_ZK_GUIDE.md](../ENGINEERING_OPTIMIZATION_V1/IOTX_ZK_GUIDE.md).

`--target-symbols IOTX/USDT ZK/USDT` abilita **TARGETED_RESEARCH**: una selezione sperimentale esplicita dell'operatore. Il ranking economico non determina quali strumenti osservare. Il Pair Selector continua a valutare e ordinare i soli profili ottenuti, con le sue soglie attuali e i suoi punteggi relativi alla coorte.

Ogni richiesta passa dall'audit esistente: metadata MEXC, identità `Instrument`, unicità del market ID nell'intero universo, gate Market Universe, budget minimo, filtri dichiarati su spread/volume, listing e storia opzionale. Il codice non ricostruisce identità mancanti. Un duplicato nella richiesta viene rifiutato in entrambe le posizioni; le altre richieste valide restano osservabili. Ogni esclusione è registrata, senza sostituzioni o fallback.

ST, metadata offline/paused o restrizioni note impediscono l'osservazione. Informazioni di listing assenti e copertura degli annunci di delisting restano `UNKNOWN`, secondo il controllo già presente: l'acquisizione pubblica Research può proseguire, ma questo non attribuisce idoneità a una sessione. Non è implementata una nuova fonte di annunci.

Il runner apre **una sola finestra simultanea** con tutti gli strumenti ammessi. Riusa `ValidatedMexc`, `market_observer`, `build_pair_profile` e `select_pairs`. Nessuna modifica a formule post-fill, parametri di campionamento, soglie Pair Selector, E3B-4, Risk, Health o consensi. Senza il nuovo flag i percorsi Legacy e Balanced restano quelli esistenti. `--target-symbols` non è combinabile con Balanced Discovery, `--discovery-config` o `--prescreen-only`; i conteggi di shortlist non tagliano l'elenco esplicito.

## Esempio PowerShell: IOTX e ZK, 600 secondi

**Questo comando acquisisce dati pubblici MEXC se eseguito dall'operatore. Non è stato eseguito durante l'implementazione.** Il runner Research non invia ordini e rifiuta credenziali. Dal checkout del branch:

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$ev = Join-Path $env:USERPROFILE 'Downloads\stark_targeted_research_v1'
New-Item -ItemType Directory -Path $ev -Force | Out-Null
$report = Join-Path $ev ('IOTX_ZK_600s_' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.json')
& $py -E -s -B -m research.run_pair_selection `
  --selector-config research\pair_selector_EXPLORATORY_UNVALIDATED_v1.json `
  --target-symbols IOTX/USDT ZK/USDT `
  --duration-seconds 600 `
  --output $report
Get-Content -LiteralPath $report
```

La durata mantiene la semantica nativa: `ceil(600 / 0.5) = 1200` tentativi per simbolo, in una finestra comune. Warm-up, REST, elaborazione e chiusura aggiungono tempo. Un feed non pronto/fresco o interrotto può ridurre la coverage; non si allungano i limiti né si sostituisce la coppia. La durata richiesta non prova 600 secondi di dati utilizzabili. La configurazione del Selector indicata resta **esplorativa e non validata**. Un'esclusione ai filtri di ammissione è un risultato da conservare, non una ragione per abbassare le soglie.

## Orchestratore

Usare una configurazione già valida del dominio persistente appropriato con `mode: "RESEARCH"`, `session: {}` e `limits.max_iterations: 1`. Conservare registro, riferimenti, policy, limiti e gate esistenti; non rigenerare pin di qualifica per ammettere il codice. Targeted viene rifiutato in PAPER, SHADOW e nelle campagne con più iterazioni, prima di iniziare l'osservazione.

Il JSON passato a `--research-argv` è lo stesso elenco di argomenti del runner. Questo esempio evita problemi di quoting di array JSON tra PowerShell 5.1 e 7:

```powershell
$cfg = Read-Host 'Percorso della configurazione RESEARCH valida, con max_iterations=1'
$launch = @'
import sys
from research.run_session_orchestrator import main
import json
research_args = ["--selector-config", "research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json",
    "--target-symbols", "IOTX/USDT", "ZK/USDT", "--duration-seconds", "600"]
raise SystemExit(main(["run", "--config", sys.argv[1], "--research-argv", json.dumps(research_args)]))
'@
$launch | & $py -E -s -B - $cfg
```

Il report completo viene conservato negli artefatti `*-research_report-*.json` del dominio e referenziato dalla selezione. Il parametro `--output` del runner non è usato come esportazione separata quando viene invocato attraverso `LiveResearchSource`; l'orchestratore persiste il report nel dominio. Nessun consenso, ordine o sessione viene creato da Targeted Research. I rifiuti nativi del dominio o del registro restano efficaci. Il TTL della selezione mantiene il riferimento temporale esistente: non viene esteso per mascherare un'acquisizione lunga.

## Leggere l'evidenza

Il JSON mantiene `profiles`, `selector_results`, `observation_diagnostics` e contatori nativi. In `targeted_research`:

- `requested_symbols` e `admission`: elenco originale, esito per posizione, motivo, identità verificata, listing e storia se richiesta.
- `raw_market_metadata`, `raw_tickers`, `api_symbols`, `snapshot_at_ms`: evidenza pubblica usata per l'ammissione; l'identità è controllata sull'intero universo.
- `observation_windows`: zero finestre se nessun ammesso; altrimenti una, con membri simultanei, durata e stato finale.
- `sample_evidence`: buffer nativi di mid/spread/depth, proxy di fill, campioni direzionali, markout e post-fill grezzi per lato e orizzonte. Su errore restano i buffer parziali disponibili. `EMPTY` distingue un calcolo senza campioni da `UNAVAILABLE`, cioè un calcolo non raggiunto.
- `outcomes`: `FAIL`/`UNAVAILABLE` espliciti, profilo disponibile, coverage e contatori per ogni richiesta. Un `PASS` della valutazione Research non è una qualifica di rilascio né una stima di profitto.

I campioni post-fill derivano da trade pubblici usati come **fill proxy**, non da ordini eseguiti. La normalizzazione JSON nativa esporta valori non finiti come `null`, elencandone i percorsi. Con ammissioni parziali il report è `PARTIAL`; lo stato `COMPLETE` indica che l'acquisizione ha restituito tutti i profili ammessi, non che i gate del Pair Selector siano tutti PASS.

## Verifica offline

```powershell
& $py -E -s -B -m unittest `
  research.research_tests.test_targeted_research `
  orchestration.orchestration_tests.test_targeted_research `
  research.research_tests.test_pair_selection_runner `
  research.research_tests.test_balanced_discovery_v1 `
  orchestration.orchestration_tests.test_balanced_discovery -v
& $py -E -s -B run_tests.py
```

I test sostituiscono l'acquisizione con fixture; la qualifica usa anche un blocco delle connessioni esterne. Gli esiti e il confronto con la base sono in [QUALIFICATION.md](QUALIFICATION.md). Nessuna osservazione live di IOTX o ZK è stata effettuata; la loro ammissione attuale non è dichiarata verificata.
