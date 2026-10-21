# Hyperliquid: correzioni della review e verifica finale

## Risultato

La ricevuta V2 vincola esattamente tutti i 15 campi di `CampaignConfig`, inclusi capitale, timing, modello di coda, rischio, autorizzazione e limiti di risorse. Non sono previsti override impliciti. Una modifica richiede una nuova qualificazione esplicita. I campi mancanti o aggiuntivi e i valori con tipi diversi sono rifiutati.

Il nuovo comando `preflight` controlla in sola lettura la ricevuta corrente, la configurazione completa, il profilo research/costi, il piano e la classificazione per identità. `evaluate` esegue automaticamente lo stesso preflight. Il resolver della ricevuta predefinita e il controllo del profilo sono condivisi con il percorso Paper. Il risultato condizionale è `COMPATIBLE_IF_RESEARCH_QUALIFIED` oppure `REFUSED`, con motivi espliciti. Registry, Portfolio e Risk conservano `NOT_EVALUATED` quando manca una vera ammissione: il preflight non consuma trial, non alloca capitale, non crea sessioni e non diventa una credenziale di selezione.

## Validazione

- FULL: **4725 test, 4722 PASS, 3 SKIP**; zero errori o modifiche durante l'esecuzione. Tutte le 4709 identità precedenti conservano l'esito; 16 nuove identità coprono i due interventi.
- Tre ricevute reali rigenerate dopo FULL; tutte PASS sulla configurazione qualificata. **45 mutazioni rifiutate**, un campo per volta su ognuna delle tre ricevute. La prova iniziale RED è conservata.
- Quattro esecuzioni CLI reali, con piani FAST/SLOW preservati: ricevuta e profilo PASS; finalità esplorativa e classificazioni mantengono i propri veto. Con capture assenti, il ranking rimane vuoto anche se la release è compatibile.
- Test mirati impediscono la costruzione di Registry, client di rete e sessioni durante il preflight. I report diagnostici non autorizzano il selettore nativo.
- 308 file dei test originali invariati. Checkout originale preservato. Nessuna nuova acquisizione di mercato o esecuzione Paper.

Sorgenti qualificati: `08fbe7d3bb08156ba5bd703724359fd143abc0dabea1caaffd9a2765d51947a8`. Commit dei sorgenti: `a75ce6a96502c037ca41ed3dc1c2b0172a8c5647`. Base verificata: `6b26b7891f3b85ea4e88aa79686d39a77ff653b7`. L'albero del merge previsto coincide con l'albero del branch; il merge su GitHub sarà vincolato allo SHA finale del branch.

## Utilizzo

```powershell
python -B -s -m research.run_hyperliquid_funnel preflight --plan PLAN.json --plan-sha256 SHA256 --output NEW_PREFLIGHT.json
python -B -s -m research.run_hyperliquid_funnel evaluate --plan PLAN.json --plan-sha256 SHA256 --research CAPTURE_DIR --output NEW_FUNNEL.json
```

Usare il runtime qualificato. `--qualification RECEIPT.json` sceglie una ricevuta esplicita; altrimenti si usa la stessa ricevuta predefinita del Paper. `--known-at-ms EPOCH_MS` fissa l'orologio per riproduzioni diagnostiche; in assenza viene registrato l'orario corrente. Gli output devono essere nuovi. Il preflight non richiede capture e non avvia osservazioni.

`QUALIFICATION_EVIDENCE.zip` contiene sorgenti, profili approvati, identità, report FULL e stream dei worker. `TEST_RUNS.zip` conserva console, snapshot iniziale e prove mirate. `DISTRIBUTED_RELEASE_VERIFICATION.json`, `CLI_VERIFICATION.json` e `PRE_MERGE_VERIFICATION.json` contengono i controlli della release distribuita. Gli artefatti precedenti restano prove delle rispettive versioni storiche; le tre ricevute in `config/` sono quelle correnti.

La qualificazione riguarda il software offline: non dimostra edge economico e non autorizza trading reale.
