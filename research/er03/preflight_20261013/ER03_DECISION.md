# ER03 — Decisione e prossimo passo

**Classificazione ER03: `INSUFFICIENT_EVIDENCE`. GATE 1 bloccato per assenza di una sessione indipendente qualificata Q0. ER03 non eseguita; nessuna conclusione economica fuori campione.**

## Risposta alla domanda di ricerca

Con gli input oggi disponibili non si può stabilire se i risultati negativi ENA/BNB o l’incertezza INJ siano riproducibili nel tempo. Nessuna etichetta REPLICATED/NOT_REPLICATED è giustificata senza la seconda sessione. Il blocco riguarda dati e timing, non una prova di redditività o un nuovo difetto della policy.

## Gate e verifiche completate

| Gate | Stato osservato |
|---|---|
| 0 Inventory | Completato: 4.246 contenitori, 14 raw riconosciuti; repository/source/runtime/storico inventariati |
| 1 Data qualification | FAIL: originale non indipendente; candidata INJ senza Q0 associato e manifest originario individuato |
| 2 Experiment freeze | Solo protocollo 0.1/configurazione preliminari hashati; runner/input ER03 non congelati |
| 3 Replay validation | Regression e diagnostiche storiche disponibili; validazione ER03 non raggiunta |
| 4 Economic analysis | Non eseguita |
| 5 Adversarial review | Review del preflight disponibile; review economica ER03 non raggiunta |
| 6 Conclusions | Stop documentato; richiesta di autorizzazione per un solo prossimo esperimento |

## Riproducibilità storica verificata, distinta dalla replica

Tutti e sette i file del freeze Audit04 verificati, 260 file di codice produttivo pinned identici. Regression adapter e native-class: 12/12 pass. Replay nativo campionato: 84 righe esatte, zero mismatch; 42 confronti full/projection esatti. Metriche primarie e IC95 da tutte le righe archiviate dei quattro modelli riprodotti esattamente. Non è un nuovo replay completo delle 214.776 righe modello e non è ER03.

**Solo sessione originale ER02E, bps/decisione con IC95:**

| Simbolo | BASELINE | SNAPSHOT_CONSISTENT |
|---|---:|---:|
| ENA | -0.227968 [-0.375927; -0.100234] | -0.184003 [-0.307908; -0.079482] |
| BNB | -0.071208 [-0.093742; -0.047597] | -0.077954 [-0.104105; -0.051314] |
| INJ | -0.039419 [-0.187023; +0.114485] | -0.035770 [-0.185252; +0.120938] |

Valori autorevoli da Audit04/results.json e righe congelate, riverificati nei JSON/CSV historical_primary_reproduction. Non sono P&L netto né risultati della candidata indipendente.

## Suite corrente

Esito corrente: **3.437 test, 2 FAIL, 6 ERROR, 0 skip**. Suite non interamente verde.
Nomi dei problemi identici ad Audit04: True; traceback identici: True; nuovi problemi: 0. Dettagli e traceback nei log e in suite_comparison_current.json.
Due tentativi nella sandbox si sono bloccati nella creazione del socket locale interno di asyncio prima di completare la suite. La traccia identifica socket._fallback_socketpair/accept; interrotti soltanto quei processi ER03, quindi suite originale rieseguita con socket locale consentito. Nessun test modificato/saltato e nessuna acquisizione live.

## Integrità e preservazione

325 voci dei manifest allargati: 324 MATCH e un mismatch pre-fix ER02D documentato; digest originale soddisfatto dalla copia pre-fix conservata, digest corretto dal manifest successivo. Tutti i manifest ER02E/Audit03/Audit04 sono validi. Nessuna riscrittura degli artefatti per far passare i controlli.
Preservazione finale: 22111 file preesistenti controllati; modificati/mancanti 0; nuovi file nei root storici 0. Git status identico: True; HEAD identico: True. Le nuove consegne sono nel workspace Project, fuori dai repository produttivi e da sources/.

## Un solo prossimo esperimento prioritario

Autorizzare una cattura pubblica di 30 minuti su ENA/USDT, BNB/USDT e INJ/USDT, con orario fissato prima dell’acquisizione e diverso dalla finestra civile originale, Q0 pre/closure proprio, manifest/provenienza e FAIL_STOP senza retry applicativo. Seguire ER03_CAPTURE_RUNBOOK.md. Lo scopo è riempire il gap temporale, non cercare un risultato favorevole.
Dopo qualificazione: runner isolato parametrizzato, replay completo della baseline, test e freeze 1.0 prima degli outcome nuovi. Se la cattura fallisce, conservarla e fermarsi senza sostituzione autonoma. Nessun tuning né cambiamento della policy A.

## Consegne

ER03_PROTOCOL.md, ER03_DATA_QUALIFICATION.md, ER03_FROZEN_CONFIG.json, ER03_LIMITATIONS.md, ER03_CAPTURE_RUNBOOK.md, ER03_ADVERSARIAL_REVIEW.md; inventari e qualificazione machine-readable; controlli manifest/runtime/preservazione; test/log; riproduzione primaria storica JSON/CSV; preflight_summary.json; PRELIMINARY_FREEZE.json e manifest di consegna. ER03_RESULTS.md e runner di outcome ER03 intenzionalmente non creati perché il data gate è fallito.
