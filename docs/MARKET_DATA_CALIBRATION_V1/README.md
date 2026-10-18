# Market Data Calibration V1

- [PROTOCOL.md](PROTOCOL.md) e [PLAN.json](PLAN.json): piano, metriche e regola di decisione, congelati in `e7182fe`
  prima della prima finestra.
- [REPORT.md](REPORT.md): valutazione tecnica, con tutte le finestre e il confronto A/C.
- `evidence/`:
  - `ledger.ndjson`, il ledger della campagna, solo in append;
  - `analysis.json`;
  - il manifest e il readout Markdown di ogni finestra;
  - `EVIDENCE_MANIFEST.json`, con lo SHA-256 dei 490 file esterni in
    `stark_evidence/market_data_calibration_20261018/`: JSON nativi, telemetria NDJSON, readout, log, corse FULL.

## Riproduzione

**Offline (nessuna rete), dal checkout del branch:**

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
& $py -B -s -m unittest research.research_tests.test_market_data_calibration_campaign research.research_tests.test_market_data_calibration_analysis research.research_tests.test_temporal_readout_origin
& $py -B -s -m research.market_data_calibration_analysis --plan docs\MARKET_DATA_CALIBRATION_V1\PLAN.json --evidence-root C:\Users\flavi\Documents\Python\Progetti\stark_evidence\market_data_calibration_20261018\campaign --output (Join-Path $env:TEMP ('mdcal_' + [guid]::NewGuid().ToString('N')))
& $py -B -s -m tools.run_suite FULL
```

L'analisi verifica lo SHA-256 di ogni acquisizione rispetto al ledger e al readout, e riproduce `analysis.json`.

**Nuova campagna (dati pubblici MEXC; solo con autorizzazione e una nuova directory di evidenza):**

```powershell
& $py -B -s -m research.market_data_calibration_campaign --plan docs\MARKET_DATA_CALIBRATION_V1\PLAN.json --evidence-root NUOVA_DIRECTORY --block block1
```

L'orchestratore rifiuta di partire se il checkout non è pulito o se HEAD, piano o configurazione del Selector cambiano.
Rispetta il budget di 12 finestre, non ripete le finestre e si ferma da solo sulle condizioni di arresto.
