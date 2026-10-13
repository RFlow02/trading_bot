# Economic Research 03 — Out-of-Sample Replication

**ENA/BNB: REPLICATED_WITHIN_TESTED_MODELS. INJ: NOT_IDENTIFIABLE per una conclusione robusta al modello.**

Una cattura pubblica indipendente di30minuti, 13 ottobre2026 09:20–09:50 Europe/Rome, con Q0 proprio e protocollo congelato prima degli outcome. PolicyA e matching originali. ENA/BNB restano negativi nei4modelli e nel controllo familywise primario; INJ è nominalmente negativo inSNAPSHOT_CONSISTENT ma la conclusione sul dedup cambia con il modello. Questi non sono P&L netto o redditività live.

- [Risultati completi](run_20261013_072000Z/ER03_RESULTS.md)
- [Decisione e prossimo esperimento prioritario](run_20261013_072000Z/ER03_DECISION.md)
- [Protocollo1.0 preregistrato](run_20261013_072000Z/ER03_PROTOCOL.md)
- [Qualificazione dei dati](run_20261013_072000Z/ER03_DATA_QUALIFICATION.md)
- [Limiti](run_20261013_072000Z/ER03_LIMITATIONS.md)
- [Review avversaria](run_20261013_072000Z/ER03_ADVERSARIAL_REVIEW.md)
- [Risultati JSON validati](run_20261013_072000Z/ER03_RESULTS.json), [CSV](run_20261013_072000Z/results.csv)

La cartella preflight_20261013 conserva i documenti originali del gate inizialmente bloccato, prima dell’autorizzazione. La cartella run_20261013_072000Z contiene il risultato della fase successivamente autorizzata. Non confondere gli stati storici del preflight con lo stato finale.

Replay storico integrale: 214,776 righe esatte; replica: 214,512 righe validate. Qualifier5/5, regressionAudit04 12/12, runner1/1. Suite produttiva3437,2FAIL/6ERROR storici,0skip e nessuna nuova regressione; nomi e traceback identici. Zero benchmark5s mancanti; nessuna violazione delle quantità native.

Primarie/scripts congelati preservati. Una correzione secondaria post-freeze riguarda il conteggio delle parziali: sommaDecimal anziché confronto float. results.json originale è nel pacchetto locale; ER03_RESULTS.json ne conserva esattamente primarie e IC con il conteggio secondario corretto. La matrice all-pair è diagnostica post-freeze, non risultato confermativo aggiuntivo.

## Artefatti riproducibili locali

Pacchetto completo: `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\economic_research_03_run_20261013_072000Z`. Input, righe volumetriche, log e script restano isolati fuori dal repository produttivo. Raw nuovo SHA256 `3dc35b1c5519e7bebfd97647b9381832ce4f03bd8c358e7a94c874b742bfcbc7`; raw ER02E `3904b10d3b2cd6692d33f45569b94e34f96d1f21f5670bcdf5ec3ca5bab30107`. EXPERIMENT_FREEZE.json conserva hash di codice, dati, configurazioni e versioni; capture/capture_files.sha256 e DELIVERY.sha256 sigillano acquisizione e consegna. Il runtime verificato è CPython3.14.7/ccxt4.5.78, con le class source pin originarie.

Documenti con hash preregistrati sono conservati byte per byte: gli attributi Git di questa sola cartella evitano conversioni dei newline. DOCUMENTATION.sha256 ha base relativa research/er03/ ed esclude sé stesso.

Questo commit contiene soltanto documentazione e risultati compatti. Componenti produttivi, test e modifiche locali preesistenti sono preservati. Il commit è locale; l'hook post-commit che avvia push viene evitato per la singola operazione senza modificare l'hook storico.
