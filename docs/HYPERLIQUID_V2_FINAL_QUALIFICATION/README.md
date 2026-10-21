# STARK — Final Qualification V2

Iniziare da [REPORT.md](REPORT.md). FULL4547test:4544PASS,3SKIP, zero regressioni
di identità/esito sulle4536della review e sulle4512precedenti. Smoke reale riuscito,
2072frame; **nessuna coppia qualificata, nessun Paper pubblico avviato**.

| Deliverable del mandato | Documento / evidenza |
|---|---|
|1 Final audit V2|[REPORT](REPORT.md), [FINDINGS](FINDINGS.md)|
|2 Empirica L2|[DEPTH_AND_MARKET_DATA](DEPTH_AND_MARKET_DATA.md), [CSV18celle](evidence/analysis/DEPTH_TABLE.csv)|
|3 Profili calibrati|[Profili e limiti](DEPTH_AND_MARKET_DATA.md), Research8s/Risk5s invariati|
|4 Registry pilota|[INSTRUMENT_REGISTRY](INSTRUMENT_REGISTRY.md), [registro versionato](evidence/analysis/PILOT_CLASSIFICATION_REGISTRY_V1.json)|
|5 Protocollo preregistrato|[VALIDATION_PROTOCOL](VALIDATION_PROTOCOL.md), [piano proposta](evidence/analysis/VALIDATION_PROPOSAL_PLAN.json), [freeze/HOLD/hash](evidence/analysis/VALIDATION_PROPOSAL_FREEZE.json)|
|6 CLI/runbook|[RUNBOOK](RUNBOOK.md); prepare/acquire/evaluate/paper/replay e diagnostica offline|
|7 Smoke effettivo|[PUBLIC_SMOKE.zip](evidence/PUBLIC_SMOKE.zip), [clock riconciliati](evidence/analysis/CLOCK_RECONCILIATION.json)|
|8 Research e V1/V2|READOUT.json nello ZIP pubblico, shadow e confronto sul medesimo dataset|
|9 End-to-end|[32test pre-feed](evidence/pre_public_e2e.log), stream FULL e fixture sorgente a2coppie|
|10 FULL e identità|[TEST_EVIDENCE](TEST_EVIDENCE.md), [identità](evidence/REGRESSION_IDENTITIES.json), [FULL](evidence/SUITE_REPORT.json)|
|11 DONE/PARTIAL/OPEN|Matrice nel [REPORT](REPORT.md)|
|12 Merge e dipendenze|[MERGE_AND_ROLLBACK](MERGE_AND_ROLLBACK.md), [grafo/diff](evidence/STRUCTURE_EVIDENCE.json)|
|13 Prossimo passo|Risolvere osservabilità e ipotesi prima di approvare la campagna lunga|

[ARCHITECTURE_AND_DEPENDENCIES](ARCHITECTURE_AND_DEPENDENCIES.md) documenta riuso e
accoppiamenti residui. La receipt qualifica codice/profilo offline, non dataset,
indipendenza o rendimento. Master non modificato; campagna lunga non eseguita.

## Ricostruzione delle evidenze

ALL_SUITE_WORKER_STREAMS.zip contiene directory baseline/final/legacy_4512 con
report e tutti gli stream NDJSON. PUBLIC_SMOKE.zip conserva piano, raw SQLite,
checkpoint/seal/manifest, readout, diagnostica e rifiuto Paper. AGGREGATION_EXPERIMENT.zip
conserva36risposte raw, preregistro e24rifiuti originali; la proiezione POSTHOC è
nel JSON analysis separato. ARTIFACT_MANIFEST.json usa CRLF→LF per testo, byte
esatti per ZIP/binari; non include se stesso per evitare autoreferenza.

REPRODUCTION_SCRIPTS.zip contiene gli script effettivamente usati. Per riprodurli
senza assumere i percorsi del computer originale: estrarre in un task root esterno,
creare `baseline` al ref c017d1d e `checkout` al commit qualificato, copiare la
guardia come nel bundle. Gli script di raccolta **aprono feed pubblici**: non
eseguirli per un replay. La sonda deadline accetta direttamente il checkout come
argomento; evaluate/diagnostics del RUNBOOK sono interamente offline.

Gli script di preparazione storica hanno calendari già fissati; una nuova raccolta
richiede nuovo piano/hash e destinazioni. Il file di proposta non è un consenso
scientifico o operativo. Le note primarie dichiarano i403 dell'archivio diretto
e la consultazione via web connector; nessuna pagina originale viene inventata.

La verifica intermedia comprende il secondo fix Q08, [33test prima del feed](evidence/pre_release_public_e2e.log), FULL4545 e [RELEASE_SMOKE.zip](evidence/RELEASE_SMOKE.zip). I due studi brevi sono separati, nessuna finestra sostituita.

Baseline definitiva:3de75de, FULL4547 e [FINAL_GATE_PROBE.zip](evidence/FINAL_GATE_PROBE.zip). Q09 chiude il disallineamento di universo Research/Paper. I precedenti ZIP mantengono il loro commit di provenienza.
