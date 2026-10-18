# Temporal Observability & Sampling Experiment V1

Branch `feat/temporal-observability-sampling-v1`, base esatta `ce13cd5fac57f03e99d85dbdde33863203dab874`. Codice e fixture offline qualificano la strumentazione; nessuna acquisizione MEXC o esecuzione Paper viene effettuata da questo incarico.

- [Formato e semantica](FORMAT.md).
- [Protocollo A/B/C e limiti causali](PROTOCOL.md).
- [Risultati e overhead locale](REPORT.md).
- [Test, confronti e autocorrezione](QUALIFICATION.md).

Il parametro `--sample-interval-seconds` esisteva già. Sono nuovi soltanto `--attempt-telemetry` (default OFF) e `--experimental-warmup-seconds`, che richiede la telemetria Targeted. Senza opzione sperimentale il warm-up resta a 60 tentativi, anche a 200 ms. Il valore 30 dà 60 tentativi a 500 ms e 150 a 200 ms: budget di sleep nominalmente equivalente, non una deadline wall.

## Comandi pubblici futuri — non eseguiti in questo incarico

Questi blocchi aprono una sessione pubblica MEXC soltanto quando un operatore li esegue successivamente. Nessun ordine o Paper; la stessa ammissione metadata/strumenti/gate dei percorsi nativi. Usare una finestra alla volta, stessi strumenti e configurazione. I fail di ammissione non vanno sostituiti con altre coppie.

Preparazione dalla radice del checkout, una volta:

```powershell
$pythonExe = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$sessionRoot = Join-Path $env:USERPROFILE 'Downloads\STARK_Temporal_Experiment'
New-Item -ItemType Directory -Path $sessionRoot -Force | Out-Null
$selectorConfig = 'research\pair_selector_EXPLORATORY_UNVALIDATED_v1.json'
```

Scenario A, 500 ms / 250 ms, 600 s nominali:

```powershell
$aJson = Join-Path $sessionRoot ('A_' + [guid]::NewGuid().ToString('N') + '.json')
& $pythonExe -B -s -m research.run_pair_selection --target-symbols IOTX/USDT ZK/USDT --duration-seconds 600 --sample-interval-seconds 0.5 --attempt-telemetry --experimental-warmup-seconds 30 --selector-config $selectorConfig --output $aJson
if ($LASTEXITCODE -ne 0) { throw 'Acquisizione o telemetria non qualificabile: conservare JSON e sidecar, leggere i motivi.' }
$aSha = (Get-FileHash -LiteralPath $aJson -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath ($aJson + '.sha256') -Value $aSha -Encoding ascii -NoNewline
$aReadout = Join-Path $sessionRoot ('A_readout_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m research.temporal_sampling_diagnostic --input $aJson --expected-input-sha256 $aSha --output $aReadout
if ($LASTEXITCODE -ne 0) { throw 'Readout A UNAVAILABLE: non usare metriche parziali come evidenza qualificata.' }
```

Scenario B, replay offline degli stessi campioni A a 400 ms:

```powershell
$bReadout = Join-Path $sessionRoot ('B_markout_replay_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m research.markout_tolerance_diagnostic --input $aJson --output $bReadout
if ($LASTEXITCODE -ne 0) { throw 'Replay markout non qualificabile.' }
```

Il diagnostico markout esistente include 250, 350, **400**, 500 e 750 ms. Per B confrontare la colonna/riga 400 con 250 sullo stesso A. Non avvia un secondo observer e non modifica il JSON, la tolleranza predefinita o il Selector. Anche il nuovo readout temporale include 250/400 per facilitare il confronto dei lag.

Scenario C, 200 ms / 250 ms, nuova acquisizione successivamente autorizzata:

```powershell
$cJson = Join-Path $sessionRoot ('C_' + [guid]::NewGuid().ToString('N') + '.json')
& $pythonExe -B -s -m research.run_pair_selection --target-symbols IOTX/USDT ZK/USDT --duration-seconds 600 --sample-interval-seconds 0.2 --attempt-telemetry --experimental-warmup-seconds 30 --selector-config $selectorConfig --output $cJson
if ($LASTEXITCODE -ne 0) { throw 'Acquisizione o telemetria non qualificabile: conservare tutti i FAIL.' }
$cSha = (Get-FileHash -LiteralPath $cJson -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath ($cJson + '.sha256') -Value $cSha -Encoding ascii -NoNewline
$cReadout = Join-Path $sessionRoot ('C_readout_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m research.temporal_sampling_diagnostic --input $cJson --expected-input-sha256 $cSha --output $cReadout
if ($LASTEXITCODE -ne 0) { throw 'Readout C UNAVAILABLE.' }
```

Per spostare un'acquisizione, conservare i byte di JSON/manifest/NDJSON e usare `--telemetry-dir NUOVO_PERCORSO` nel readout: il percorso cambia, i digest no. Il digest dell'acquisizione va preservato con l'evidenza; ricalcolarlo da un file sospetto e fidarsene non dimostra la sua integrità storica.

## Qualifica offline riproducibile

```powershell
& $pythonExe -B -s -m unittest research.research_tests.test_temporal_observability -v
if ($LASTEXITCODE -ne 0) { throw 'Test mirati falliti.' }
$benchmarkOutput = Join-Path $env:TEMP ('stark_temporal_bench_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m research.qualify_temporal_observability --output $benchmarkOutput --repetitions 3
if ($LASTEXITCODE -ne 0) { throw 'Benchmark offline non qualificato.' }
$suiteOutput = Join-Path $env:TEMP ('stark_temporal_full_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m tools.run_suite FULL --output $suiteOutput
if ($LASTEXITCODE -ne 0) { throw 'FULL fallita.' }
```

Il benchmark ha bisogno del commit base presente nella storia Git; non esegue fetch. Le fixture creano eventi sintetici autonomi, non ricampionano il vecchio file IOTX/ZK. Durante la FULL il checkout deve restare fermo. Non usare comandi pubblici per qualificare questo codice.
