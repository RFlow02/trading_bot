# Evidenza dei test

FULL ufficiale congelata: **4745 test, 4742 PASS, 3 SKIP**, nessun errore di identità/fixture. Tutte le **4725** identità del FULL precedente conservano lo stato; **20** nuove identità. 310 sorgenti di test preesistenti invariati (confronto byte LF con Git 63d6199705d9671526311a8626b1be279c811f21). Nessun albero modificato durante la suite.

Comando ufficiale: `python -B -s -m tools.run_suite FULL --jobs 8 --output NEW_DIRECTORY`. Runtime qualificato Python 3.14.7 / SQLite 3.54.0. Ambiente ripulito con allowlist, credenziali escluse, audit guard che impedisce socket esterni; test live rimangono opt-in.

96 test mirati PASS prima del freeze. Copertura: retention oltre 1000 quote; strict source-before e disponibilità nel prefisso; ordine same-receipt; ritardo/rollback; duplicati BBO/L2 e conflitti same-source; clock domain e anchor; stale/assente/ambiguo/arrivo successivo; boundary 250000000ns ±1; primo futuro; censura; contabilità mutuamente esclusiva; provenienza raw; immutabilità; isolamento FIRST_OBSERVED; rifiuto del report diagnostico come selettore; source binding nativo; CLI riproducibile con output esclusivo; fixture autentica dei quattro gruppi @107.

Oracle indipendente raw-wire: 318 risultati, scansione O(N²) dei prefissi e aritmetica manuale, senza le funzioni di proiezione/matching/diagnostica native. Concordanza per valore e record originale dell'entry. I test unitari non dipendono dalla presenza dei percorsi personali delle capture: la fixture autentica derivata è nel repository.

Prove: QUALIFICATION_EVIDENCE.zip contiene FULL e worker completi, manifest, config/profile set approvato e confronto identità. TEST_RUNS.zip contiene console, source_before, worker e harness di riproduzione. BASELINE_CAPTURE_EVIDENCE.zip conserva copie byte-identiche degli originali e la riproduzione M0; BASELINE_SOURCES.zip contiene i sorgenti storici 63d6199705d9671526311a8626b1be279c811f21. Le prove precedenti restano sotto HL_MARKET_SELECTION_REMEDIATION_V1/REVIEW_FOLLOWUP.

## Riproduzione senza modificare gli originali

Estrarre BASELINE_CAPTURE_EVIDENCE.zip in una directory nuova INPUTS e BASELINE_SOURCES.zip in una directory nuova HISTORICAL. Usare il runtime qualificato; non estrarre sopra alcun checkout o acquisizione esistente.

Dalla directory HISTORICAL, riprodurre la baseline 02:

```powershell
python -B -s -m research.run_hyperliquid_v2 evaluate --plan INPUTS_ABSOLUTE/explore02/design/plan.json --plan-sha256 cffb23a4ebfd146c777f550cd78bfe9cde8bdc190cdcc1865b7670bb11b34341 --research INPUTS_ABSOLUTE/explore02/capture > NEW_BASELINE_02.json
```

Confrontare semanticamente il JSON ottenuto con INPUTS/explore02/acquire_output.json. Per 01 usare explore01 e SHA 859906c43c3c87abcf0595c82fca4385ae14afe45561d8a67a03f693e2531a9e.

Dal branch corretto, eseguire l'analisi storica separata:

```powershell
python -B -s -m research.run_hyperliquid_causal_markouts --plan INPUTS_ABSOLUTE/explore02/design/plan.json --plan-sha256 cffb23a4ebfd146c777f550cd78bfe9cde8bdc190cdcc1865b7670bb11b34341 --research INPUTS_ABSOLUTE/explore02/capture --capture-source-manifest docs/HL_CAUSAL_MARKOUT_REMEDIATION_V1/evidence/explore02_CAPTURE_SOURCE_MANIFEST.json --output NEW_CAUSAL_02.json
```

Sostituire INPUTS_ABSOLUTE col percorso assoluto scelto e usare output nuovi. Il manifest storico non viene sostituito con quello del branch. Gli harness in TEST_RUNS documentano i percorsi originali del workspace; per rieseguirli integralmente prepararne una copia in un workspace nuovo, senza sovrascrivere le directory nominate. Il comando CLI qui sopra non richiede quei percorsi personali.
