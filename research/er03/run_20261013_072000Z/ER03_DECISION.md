# ER03 — Decisione

**H1 ENA/BNB: `REPLICATED_WITHIN_TESTED_MODELS`**, condizionata alle metriche disponibili e ai quattro modelli. INJ: direzione secondaria `NEGATIVE`, stato comparativo `NOT_IDENTIFIABLE`.

La cattura autorizzata è completa e qualificata; protocollo/scripts/input congelati prima degli outcome, replay storico integrale esatto e replay indipendente con invarianti superati. Risultati e IC nel report ER03_RESULTS e nei JSON/CSV. Nessuna conclusione di P&L netto o redditività live.
H1 nominale per simbolo `{"ENA": "REPLICATED_WITHIN_TESTED_MODELS", "BNB": "REPLICATED_WITHIN_TESTED_MODELS", "INJ": "NOT_IDENTIFIABLE"}`; conferma congiunta primaryfamilywise True. Mancata significatività non prova equivalenza; INJ originario era inconclusivo, un nuovo segno più preciso va riportato separatamente dalla replica di una direzione originaria identificata.
Benchmark5s mancanti: `{"ENA": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}, "BNB": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}, "INJ": {"BASELINE": 0, "CONTINUITY_V1": 0, "SNAPSHOT_CONSISTENT": 0, "SNAPSHOT_NATIVE_PRIORITY": 0}}`. Dove presenti, la co-primaria perdecisione e i suoi contrasti non sono confermativi; valorilegacy-zero solo diagnostici, nessuna modifica della finestra a posteriori.

## Evidenza e integrità

Storico: 214,776 righe modello esatte; indipendente: 214,512 righe validate; qualifier5/5,adapter12/12,runner1/1. Suite produttiva3437,2FAIL/6ERROR storici,0skip e0nuove regressioni. Preservazione: 22111 file, modificati/mancanti=0.
H2/H3 sono secondarie nominali; all-pair sensitivities e audit di precisione delle parziali sono diagnostiche aggiunte dopo freeze, dichiarate separatamente. Nessun componente produttivo, dato storico, test o manifest precedente modificato.

## Prossimo esperimento prioritario

Un solo esperimento prioritario: studio offline di identificabilità INJ sui due raw disponibili, focalizzato sui tie trade/snapshot al millisecondo e sulle differenze fra i due modelli snapshot. Dossier di quantità/linea/nonce/receive/causa nativa; policy, parametri e priorità native invariati. Nessun ordine wire o FIFO inventato, nessuna nuova acquisizione o strategia. Motivazione e risultati dettagliati in ER03_INTERPRETATION.md.

## Consegne e commit

Protocollo1.0, qualificazione, risultati, limitations, decisione e review; configurazione/EXPERIMENT_FREEZE; capture manifest; JSON/CSV e righe native; log/test e strumenti riproducibili nel pacchetto isolato. La documentazione preliminare resta intatta e viene conservata separatamente nel repository. Commit locale richiesto dall’utente, senza push automatico e senza includere le modifiche locali preesistenti.

## Conclusione ragionata

ENA/BNB: negatività replicata nei quattro modelli e nel controllo familywise primario. INJ: nominalmente negativo nel modello qualificato, ma sensibile alla convenzione del modello e non identificabile in modo robusto. H2 cresce su INJ; H3 conserva un divario descrittivo negativo senza identificazione univoca dell’evento aggregato né prova di filtro operativo. Nessun P&L netto.

Risultati machine-readable validati in ER03_RESULTS.json; results.json resta l’output frozen originale. La sola correzione riguarda il conteggio secondario delle parziali e non cambia primarie/IC/H1.
