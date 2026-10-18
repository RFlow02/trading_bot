# Research Pipeline V2 — Architecture Audit & Refactor Blueprint

Audit e progettazione su master `d76e24e`. **Nessuna modifica operativa, nessuna chiamata MEXC, nessuna acquisizione.**
Riferimento di test verificato su questo commit: `tools.run_suite FULL`, 4.304 test (4.301 ok, 3 skip storici), PASS.

1. [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md): componenti, flussi, clock, contratti, costi.
2. [FINDINGS.md](FINDINGS.md): F1–F12 classificati (difetti verificati, limiti di design, ipotesi, design
   accettabile).
3. [OPTIONS.md](OPTIONS.md): confronto delle alternative A, B e C.
4. [PROPOSED_ARCHITECTURE.md](PROPOSED_ARCHITECTURE.md): opzione B, Evidence Builder, Research Controller,
   classificazione dell'evidenza, replay appaiato sullo stesso stream.
5. [MIGRATION_PLAN.md](MIGRATION_PLAN.md): fasi 0–6 con test, evidenze, completamento e rollback.
6. [VALIDATION_PROTOCOL.md](VALIDATION_PROTOCOL.md): come dimostrare il miglioramento senza alterare la semantica
   economica.
7. [EXECUTIVE_DECISION.md](EXECUTIVE_DECISION.md): risposte e primo intervento.

## Evidenza

`evidence/warmup_freshness_attribution.py` rianalizza offline la telemetria già registrata della campagna Market Data
Calibration V1, verificando lo SHA-256 di ogni file di telemetria contro il proprio manifest. Il risultato è
`evidence/warmup_freshness_attribution.json`.

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
& $py -B -s docs\RESEARCH_PIPELINE_V2_ARCHITECTURE\evidence\warmup_freshness_attribution.py C:\Users\flavi\Documents\Python\Progetti\stark_evidence\market_data_calibration_20261018\campaign (Join-Path $env:TEMP 'attribution.json')
```

Le citazioni dal codice si riferiscono a master `d76e24e` e al sorgente CCXT 4.5.78 pinnato da `ValidatedMexc`:
`ccxt/pro/mexc.py`, `handle_order_book`, `snapshotDelay` = 25.
