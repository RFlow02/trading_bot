# Evidenze di verifica

- Baseline master nel runtime qualificato: 4683 test, 4680 PASS, 3 SKIP; 288 moduli, 362.36 s.
- FULL finale: 4709 test, 4706 PASS, 3 SKIP; 289 moduli, 334.1 s. Exit 0.
- Confronto per identità: 4683 precedenti preservate, 26 nuove, zero rimosse, zero variazioni d'esito. Zero fixture error e zero identity problems.
- Il manifest prima/dopo la FULL non rileva file modificati durante il run. Codice sorgente e configurazione del pilot congelati prima della suite; receipt/evidenze di release emesse successivamente come previsto dal protocollo.
- I test mirati comprendono i nuovi casi, gate e markout mancanti, receipt stale/incomplete/false/expiry, isolamento temporale, universo congelato, U1 multipair completo e replay esatto. Il percorso V1 è reso non chiamabile nei test E2E esistenti.
- Ricostruzione storica FAST e SLOW byte-identica sui rispettivi source pin; zero richieste di rete.

Comando ufficiale, con il runtime preesistente `C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe`:

```text
python -B -s -m tools.run_suite FULL --jobs 8 --output <NUOVA_DIRECTORY_ESTERNA>
```

L'ambiente delle suite contiene soltanto variabili di sistema, senza credenziali. I test di rete restano opt-in; un audit hook blocca connessioni esterne nei processi che ne ereditano il percorso. I subprocess con `-E` ignorano PYTHONPATH: non viene dichiarata una sandbox di rete assoluta per questi processi. Nessun runner live è stato avviato.

`evidence/QUALIFICATION_EVIDENCE.zip` contiene FULL finale, tutti gli stream worker, freeze, sorgenti e identità di regressione. Il bundle baseline e i run mirati sono preservati in `evidence/TEST_RUNS.zip`. L'esecuzione preliminare con SQLite non supportata è mantenuta come evidenza ambientale, senza rilassare Journal né test.

## Rigenerazione receipt

1. Congelare codice e configurazione. Usare un nuovo output esterno per FULL e conservare `RUN.json` e `source_before.json` accanto a `suite/`.
2. Confrontare con la baseline per identità e stato, non solo per conteggio. Non correggere manualmente i digest delle receipt.
3. Eseguire `python -B -s -m tools.run_hyperliquid_qualification --suite <RUN_FINALE> --baseline <RUN_BASELINE> --bundle docs/HL_MARKET_SELECTION_REMEDIATION_V1/evidence/<NUOVO_BUNDLE>.zip --config config/hyperliquid_u1_paper_pilot_v1.json --templates <TEMPLATE_EXACT> <TEMPLATE_SLOW> <TEMPLATE_FAST> --output <NUOVA_DIRECTORY_RECEIPT>`.
4. Lo strumento verifica il tree testato e ricostruisce il profilo semantico corrente. Distribuire esclusivamente le receipt generate e il bundle esatto; conservare le precedenti. Verificare `verify_public_receipt` sui file distribuiti e ripetere sonde negative.
5. Qualifica software offline non equivale a validazione empirica, economica o produzione. Le receipt non concedono permessi account.

Le copie delle receipt precedenti sono in `evidence/PRE_REMEDIATION_RECEIPTS/`. Le copie nei documenti storici restano inalterate.

## Verifica della release distribuita

Tre receipt correnti PASS; 27 mutazioni di source, digest, profilo, configurazione, permessi e tempo REFUSED. Le prove sono in `evidence/FINAL_RECEIPT_VERIFICATION.json`. Il verificatore controlla anche il completamento dei moduli opt-in con zero test, senza abilitarli o ometterli.

I comandi CLI universo e shadow riproducono esattamente i report: `evidence/CLI_REPRODUCTION_VERIFICATION.json`. Tutti i 308 file Python dei test preesistenti conservano i byte della baseline.

Il harness `reproduction/hl_remediation_run_suite.py` nel bundle TEST_RUNS si estrae nella directory padre del clone `hl_market_selection_remediation_v1`; con il runtime qualificato e un nuovo nome di run salva automaticamente `source_before.json`, `RUN.json` e gli output ufficiali sotto `hl_remediation_evidence/<nome>`. La directory guard referenziata appartiene alle evidenze preesistenti conservate in questo workspace.
