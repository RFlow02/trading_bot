# Coverage Integrity & Temporal Sampling Audit V1

Branch `feat/coverage-integrity-temporal-audit-v1`, derivato esattamente da `e1ec1f8991f1394af8870ff3cb825b2ef8052520`. Solo analisi del file acquisito; nessuna acquisizione MEXC, ordine o Paper. Nessun merge su master.

- [Analisi e quattro risposte](ANALYSIS.md).
- [Report generato e tabelle](evidence/coverage.md), [JSON completo](evidence/coverage.json).
- [Protocollo futuro 500/200 ms e diagnostica opt-in](FUTURE_ACQUISITION_PROTOCOL.md).
- [Qualificazione e autocorrezione](QUALIFICATION.md), [manifest dei byte](evidence/EVIDENCE_MANIFEST.json).

## PowerShell: replay offline

Eseguire dalla radice del checkout del branch. L'output deve essere una directory nuova; l'originale rimane intatto. Il runtime indicato è quello usato dalla qualifica locale; adattarne solo il percorso se il checkout è su un altro PC.

```powershell
$pythonExe = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$inputJson = Join-Path (Get-Location) 'docs\MARKOUT_TOLERANCE_COUNTERFACTUAL_V1\evidence\source_targeted.json'
$expectedSha = '7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489'
$auditOutput = Join-Path $env:TEMP ('stark_coverage_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m research.coverage_integrity_diagnostic --input $inputJson --expected-sha256 $expectedSha --output $auditOutput
if ($LASTEXITCODE -ne 0) { throw 'Audit non qualificabile: leggere errore o report FAIL.' }
Get-Content (Join-Path $auditOutput 'coverage.md')
```

Il digest atteso deve provenire da un'evidenza affidabile indipendente, non essere calcolato e accettato alla cieca dallo stesso file da verificare. Ometterlo usa il digest fissato di questa acquisizione. Su un altro JSON occorre fornire il suo digest noto e una baseline integrale riproducibile; il diagnostico non ripara buffer, non completa record e non genera dati mancanti.

```powershell
& $pythonExe -B -s -m unittest research.research_tests.test_coverage_integrity_diagnostic -v
if ($LASTEXITCODE -ne 0) { throw 'Test mirati falliti.' }
$suiteOutput = Join-Path $env:TEMP ('stark_coverage_full_' + [guid]::NewGuid().ToString('N'))
& $pythonExe -B -s -m tools.run_suite FULL --output $suiteOutput
if ($LASTEXITCODE -ne 0) { throw 'FULL fallita.' }
```

Durante la FULL non modificare il checkout. Il runner conserva la raccolta completa e controlla le identità; non usare live script per verificare questo diagnostico. Nessun parametro del comando avvia l'observer o effettua chiamate MEXC.
