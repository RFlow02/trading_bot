# Guida operativa — prima osservazione pubblica IOTX/ZK (Targeted Research, 600 s)

Aggiorna e completa la guida di [Targeted Research Observation V1](../TARGETED_RESEARCH_OBSERVATION_V1/README.md).
**Nessun comando di questa pagina è stato eseguito contro MEXC.** I comandi di acquisizione leggono solo dati
pubblici; il runner rifiuta credenziali e non può inviare ordini.

## Cosa è stato verificato offline

Dry run del percorso completo (`evidence/targeted_iotx_zk_dry_run.py`), con le connessioni esterne bloccate da un
audit hook. Esito registrato in `evidence/targeted_iotx_zk_dry_run.json`.

- **Ammissione:** sui metadata e ticker MEXC reali dello snapshot del 17/10/2026 (report Balanced
  `000009`), IOTX/USDT e ZK/USDT passano l'audit nativo: identità, universo, budget, filtri spread/volume e listing.
- **Chiamate REST:** solo `load_markets`, `defaultSymbols`, `fetch_tickers` e `close`. Nessuna chiamata
  privata.
- **Parametri trasmessi all'observer:** 1.200 tentativi a 0,5 s, freschezza congelata a 2.000 ms per
  ticker, depth e flow, warm-up di 60 tentativi, orizzonti markout 1 s e 5 s, un'unica finestra simultanea.
- **Buffer e risorse:** buffer nativi conservati con 1.200 campioni per simbolo; report JSON di circa 744 KB;
  picco di memoria Python inferiore a 5 MB. La serializzazione rigorosa (`allow_nan=False`) è riuscita.
- **Esito del dry run:** "rifiutato dal Selector", atteso perché i campioni sintetici non contengono proxy di
  fill. Non è una previsione del risultato live.

## Cosa aspettarsi, onestamente

Nella campagna Balanced del 17/10 (finestre da 180 s) IOTX e ZK hanno prodotto profili, ma sono stati respinti:

- **IOTX:** copertura 0,71, sotto il gate di 0,80, con 86 campioni non freschi su 360.
- **ZK:** copertura 0,66, con 102 campioni non freschi su 360.
- **Entrambi:** campioni post-fill insufficienti; ne servono 3 per lato all'orizzonte di 1 s.

Una finestra di 600 s triplica il tempo disponibile per i proxy di fill, ma **non cambia la soglia di copertura**:
se il feed resta poco fresco per circa il 30% del tempo, la copertura resterà sotto 0,80. Un esito `FAIL` o
`PARTIAL` è un risultato valido da conservare, non un motivo per abbassare soglie o allungare limiti.

## Prima del lancio (offline, 1 minuto)

Dalla radice del checkout del branch qualificato, verificare i test del percorso Targeted:

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
& $py -E -s -B -m unittest research.research_tests.test_targeted_research orchestration.orchestration_tests.test_targeted_research
```

## Lancio diretto (dati pubblici MEXC, circa 11–12 minuti)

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
```

Il tempo reale supera i 600 s: warm-up (fino a 30 s), REST, elaborazione e chiusura. Il lancio attraverso
l'orchestratore resta quello descritto nella guida originale (`mode: "RESEARCH"`, `max_iterations: 1`).

## Dopo il lancio: cosa leggere

```powershell
$r = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
$r.metadata.status
$r.targeted_research.admission | Format-Table symbol, status, reason
$r.targeted_research.outcomes | Format-Table symbol, status, reason, coverage_ratio, recorded_samples, sample_attempts, post_fill_evidence_status
$r.selector_results | ForEach-Object { $_.symbol; $_.gate_results.PSObject.Properties | Where-Object { $_.Value.status -ne 'PASS' } | ForEach-Object { '  ' + $_.Name + ' ' + $_.Value.status + ' observed=' + $_.Value.observed } }
```

Annotare il giorno della settimana e l'ora UTC del lancio: il confronto con altre osservazioni ha senso solo a
parità di regime di mercato (vedi la [pre-registrazione](PREREGISTRATION.md)).

## Cosa NON fare

- Non aggiungere IOTX/ZK a liste di discovery: la selezione Targeted è sperimentale ed esplicita.
- Non rilanciare finché un simbolo "passa": ogni lancio va registrato, compresi quelli falliti.
- Non usare un `PASS` della valutazione Research come qualifica di rilascio, consenso o stima di profitto.
