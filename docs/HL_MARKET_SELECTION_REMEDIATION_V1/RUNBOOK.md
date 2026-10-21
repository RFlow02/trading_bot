# Utilizzo offline riproducibile

I comandi seguenti si eseguono dalla directory del repository con il runtime Python/SQLite qualificato indicato in TEST_EVIDENCE. Tutti gli output devono essere nuovi. Non acquisiscono dati né avviano Paper.

## Universo diagnostico su metadata già conservati

```text
python -B -s -m research.run_hyperliquid_funnel universe --metadata docs/HL_MARKET_SELECTION_REMEDIATION_V1/INPUTS/FAST_METADATA.json --known-at-ms 1792535369936 --policy docs/HL_MARKET_SELECTION_REMEDIATION_V1/INPUTS/DIAGNOSTIC_UNIVERSE_POLICY.json --output <NUOVO_UNIVERSE_JSON>
```

La regola futura viene congelata prima dell'osservazione. Applicarla ora ai metadata storici è un'analisi descrittiva, non una preregistrazione retroattiva. I report non qualificano nessuna coin.

## Shadow sul capture FAST originale

Estrarre `docs/HYPERLIQUID_OBSERVATION_CONTRACT_V1/EVIDENCE/PUBLIC_FAST_NATIVE.zip` in una nuova directory esterna, senza cambiare alcun file estratto. Il piano byte SHA è `13f261fc3cd968e1790c355cd6932815c33d93d439c931583bd33a6818587649`.

```text
python -B -s -m research.run_hyperliquid_temporal_shadow --plan <CAPTURE>/design/plan.json --plan-sha256 13f261fc3cd968e1790c355cd6932815c33d93d439c931583bd33a6818587649 --research <CAPTURE>/research --configuration docs/HL_MARKET_SELECTION_REMEDIATION_V1/INPUTS/TEMPORAL_ADAPTIVE_CONFIG.json --capture-source-manifest docs/HL_MARKET_SELECTION_REMEDIATION_V1/INPUTS/FAST_CAPTURE_SOURCE_MANIFEST.json --output <NUOVO_SHADOW_JSON>
```

L'analisi corrente verifica il capture/checkpoint originale e dichiara sorgenti di analisi separati. Non restituisce autorità operativa o validazione preregistrata. Lo shadow mantiene il ranking nativo fuori dal proprio percorso.

## Funnel nativo sui nuovi capture compatibili

```text
python -B -s -m research.run_hyperliquid_funnel evaluate --plan <PIANO> --plan-sha256 <SHA_BYTE_PIANO> --research <CAPTURE_COMPATIBILE> --output <NUOVO_FUNNEL_JSON>
```

Il comando ricostruisce soltanto capture legati al codice corrente. I capture storici non vengono resi compatibili cambiando hash. Per il loro replay nativo usare un checkout immutabile del source pin originale: FAST `f9b98ae5261609d71d086b66ef2a4d6ee0943184`, SLOW `8c9fb6b`; il source manifest va verificato prima di ogni risultato. Le due ricostruzioni eseguite e i relativi digest sono in `evidence/*_HISTORICAL_REBUILD.json`.

## Receipt e release

Usare esclusivamente la procedura di TEST_EVIDENCE.md. I template storici sono preservati in `evidence/PRE_REMEDIATION_RECEIPTS/`; rigenerare dopo una nuova FULL, con nuovi output. Una variazione di fee, costo, freshness, data contract o profilo temporale richiede un protocollo indipendente; il generatore rifiuta di cambiare i profili dei template.
