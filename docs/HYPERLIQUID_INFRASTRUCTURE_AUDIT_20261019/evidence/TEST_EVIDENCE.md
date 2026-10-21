# Evidenza corrente dei test

Run completo: 4389 test, 255 moduli, 325.46 secondi; {'ok': 4383, 'skip': 3, 'ERROR': 3}.

Rerun di due moduli non modificati: 16 test; {'ok': 16}.

Evidenza combinata per ID: 4386 pass, 3 skip, errori irrisolti: [].

Il report raw mantiene FAIL. I tre errori erano RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME introdotti dal percorso PYTHONPATH del guard audit: rimozione del solo percorso esterno dopo installazione dell’audit hook, poi rerun degli stessi moduli. Nessun sorgente/test è stato modificato.

## Errori del run completo e rerun

| Test | Full | Rerun |
|---|---|---|
| orchestration.orchestration_tests.test_orchestrated_plan.OrchestratedPlanTests.test_no_consent_can_authorize_another_instrument_and_nothing_is_touched | ERROR: import-path audit | ok |
| orchestration.orchestration_tests.test_orchestrated_plan.ReleaseGateTests.test_public_activation_is_refused_before_any_effect | ERROR: import-path audit | ok |
| recovery.recovery_tests.test_runtime_attestation.RuntimeAttestationTests.test_observation_reports_the_library_actually_loaded | ERROR: import-path audit | ok |

## Skip presenti nel repository

- `recovery.recovery_tests.test_long_run_bounded_v4.V4IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay`: v2 acceleration API (inspect_verified_prefix); v4 is covered by TwinDifferentialTests
- `recovery.recovery_tests.test_long_run_bounded_v4.V4TrialDiagnosticsTests.test_v3_rows_equal_v2_rows_except_the_declared_state_commitment`: V2 diagnostics are refused on v4 sessions (test_v2_or_full_digest_is_refused_on_v4)
- `recovery.recovery_tests.test_g2_bounded_checkpoint.V3IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay`: v2 acceleration API (inspect_verified_prefix); covered by V3MutationTests

## Determinismo mirato

{
  "tests_per_seed": 78,
  "seeds": [
    0,
    12345
  ],
  "same_ids_and_statuses": true,
  "status_counts": {
    "ok": 78
  }
}

I test selezionati sono Quote Engine, OMS boundary acceptance (payload audit confrontato con riferimento fisso), event queue e clock-corrected replay. Stessi ID/esiti non costituiscono una prova generale di determinismo per ogni artefatto o scheduling live.

## Esiti per componente del run completo (prima del rerun)

| Componente | Pass | Skip | Error |
|---|---:|---:|---:|
| accounting | 55 | 0 | 0 |
| integration | 524 | 0 | 0 |
| market_data | 294 | 0 | 0 |
| oms | 239 | 0 | 0 |
| orchestration | 55 | 0 | 2 |
| pair_selection | 104 | 0 | 0 |
| paper_execution | 233 | 0 | 0 |
| quote_engine | 139 | 0 | 0 |
| recovery | 972 | 3 | 1 |
| replay | 121 | 0 | 0 |
| research | 1414 | 0 | 0 |
| risk | 217 | 0 | 0 |
| tools | 16 | 0 | 0 |