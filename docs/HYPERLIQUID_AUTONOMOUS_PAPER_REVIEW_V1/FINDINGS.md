# Finding della revisione V1

Base immutata: `8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02`. Scope: simulazione locale; nessuna perdita di capitale reale provata.

Matrice: CRITICAL 0 / HIGH 2 / MEDIUM 12 / LOW 0. I quattordici finding sotto sono corretti nel branch di revisione. La forza della prova è indicata separatamente; non tutti hanno una riproduzione RED integrata.

## R01 — MEDIUM — U1 moltiplica un ordine finanziato sui tick collassati

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [quote_engine/quote_files/u1_faithful.py:77](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/quote_engine/quote_files/u1_faithful.py#L77).
Correzione: `quote_engine/quote_files/u1_faithful.py:70` nel branch review.

Evidenza: 10 bande a spacing 0,01%, szDecimals=8, prezzo 100, ordine BID 99 qty=1, capitale libero zero: desiderato qty=10.

Impatto: Churn o intenti sovradimensionati prima delle guardie; nessuna prova di aggiramento del Risk o invio reale.

Riproducibilità / test: test_coarse_tick_never_multiplies_funded_quantity; RED feature → GREEN revisione. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Raggruppare i prezzi canonici prima del matching; trattenere ogni ordine finanziato una volta; sommare solo budget nuovi.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R02 — HIGH — Accounting lordo diverso dai token posseduti

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [integration/integration_files/hyperliquid_campaign_session.py:100](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/integration/integration_files/hyperliquid_campaign_session.py#L100).
Correzione: `integration/integration_files/hyperliquid_campaign_session.py:149` nel branch review.

Evidenza: Dopo un BUY con fee nel base, Accounting conserva size lorda mentre SpotFillLedger accredita size-fee; sonda confronta i due saldi.

Impatto: Capacità ASK ed equity basate su inventario inesistente. I rebate non erano simulabili nella campagna.

Riproducibilità / test: test_fee_received_token_balances_equal_executable_accounting RED/GREEN; test_rebates_credit_actual_token_and_keep_native_accounting_invariant; COMPONENT_PROBES.json. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Applicare flussi esatti nel token ricevuto prima della decisione successiva; conservare costo storico esatto, costo medio come vista, fee positive cumulative e rebate nei saldi. Riserve conservative e haircut Risk per rebate. Nessun cambio a FeeSchedule/MEXC.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R03 — MEDIUM — Metriche attraversano book invalidi e gap

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [pair_selection/selector_files/hyperliquid_observer.py:64](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/pair_selection/selector_files/hyperliquid_observer.py#L64).
Correzione: `pair_selection/selector_files/hyperliquid_observer.py:48` nel branch review.

Evidenza: L2 crossed dopo snapshot valido, oppure gap e trade immediato: entry_mid resta quello precedente. Rolling volatility concatenava returns di generazioni diverse.

Impatto: Proxy post-fill e volatilità possono usare continuità non osservata e contaminare ranking/qualificazione.

Riproducibilità / test: test_invalid_book_breaks_prior_mid_for_trade_proxy e test_reconnect_breaks_prior_mid_for_trade_proxy RED/GREEN; controllo statico rolling per epoch. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Epoch per strumento, invalidazione esplicita e entry_mid solo stessa epoch; rolling calcolato entro ciascuna epoch. Nessuna interpolazione.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R04 — MEDIUM — Receipt riutilizzabile fuori ambito e pin incompleto

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_policy.py:97](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_policy.py#L97).
Correzione: `orchestration/hyperliquid_policy.py:109` nel branch review.

Evidenza: Receipt con hash corretto ma scope UNRELATED_EVIDENCE ammette QUALIFICATION_TRIAL. La lista iniziale non copriva tutte le dipendenze Risk/normalizer/CLI/replay.

Impatto: Qualificazione locale applicabile a evidenze o profili diversi da quelli verificati; non è un attacco con credenziali.

Riproducibilità / test: test_receipt_scope_cannot_be_repurposed RED/GREEN; test_receipt_does_not_authorize_a_relaxed_selector_profile GREEN. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Verificare origin/scope/network/policy, pin normalizzato di 431 sorgenti e hash del profilo selector/freshness. Receipt locale fidata, non attestazione crittografica di terzi.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R05 — MEDIUM — Ammissione U1 senza warmup KAMA

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:76](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L76).
Correzione: `orchestration/hyperliquid_campaign.py:90` nel branch review.

Evidenza: Ranking positivo con candles={} apre sessioni U1; la policy poi non emette nuovi ordini.

Impatto: Capitale vincolato e sessione dichiarata ammessa senza input strategico essenziale; nessuna prova di ordine illecito.

Riproducibilità / test: test_missing_anchor_never_opens_u1_session RED/GREEN. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Gate su anchor 15m chiusa/contigua prima della partizione e creazione sessione; rifiuto motivato anche per book mancante/stale.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R06 — MEDIUM — Budget rifiutati spariscono dal totale

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:78](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L78).
Correzione: `orchestration/hyperliquid_campaign.py:101` nel branch review.

Evidenza: Virtual quote=50, due bucket da25, dieci bande non finanziabili: nessuna sessione ma report equity=0 anziché50.

Impatto: PNL e capitale aggregato falsi; riconciliazione di portafoglio incompleta.

Riproducibilità / test: test_underfunded_buckets_remain_idle RED/GREEN; confronto numerico Decimal, non formato 50/50.00. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Restituire al cash idle ogni bucket non avviato; marca mancante propaga UNAVAILABLE invece di contare zero.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R07 — MEDIUM — Trade stale ignorati durante Paper e input futuri accettati

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:143](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L143).
Correzione: `orchestration/hyperliquid_campaign.py:179` nel branch review.

Evidenza: Dopo l’ammissione, trade più vecchio del budget è saltato senza invalidare il run; L2 futuro di60s entra nelle osservazioni.

Impatto: Storia dei fill non identificabile trattata come completa o metriche basate su clock impossibile.

Riproducibilità / test: test_stale_trade_after_paper_is_quarantined e test_future_input_cannot_qualify_observations RED/GREEN. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Scartare/far invalidare input futuri; durante Paper mettere in quarantena trade stale e gap, senza backfill inventato. Prima di Paper i vecchi print iniziali sono esclusi e contati.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R08 — MEDIUM — Report sintetico senza etichetta di origine

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:277](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L277).
Correzione: `orchestration/hyperliquid_campaign.py:353` nel branch review.

Evidenza: header.data_origin=SYNTHETIC_TEST_ONLY non è propagato al report economico.

Impatto: Risultati di test possono essere scambiati per evidenza pubblica o rendimento.

Riproducibilità / test: test_synthetic_report_carries_origin RED/GREEN. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Propagare data_origin e classificazione economica; receipt sintetica non può autorizzare origin pubblico.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R09 — MEDIUM — Replay legge tutto in memoria e apre writer

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [replay/replay_files/hyperliquid_recording.py:55](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/replay/replay_files/hyperliquid_recording.py#L55).
Correzione: `replay/replay_files/hyperliquid_recording.py:76` nel branch review.

Evidenza: read_bytes() per hash dell’intero DB e read_records() seguito da lista payload. Ispezione apre DurableJournal scrivibile.

Impatto: Picchi RAM proporzionali al capture e accesso mutante non necessario durante inspection; inadatto a dichiarare multi-day.

Riproducibilità / test: Analisi statica base; test_capture_reader_never_opens_a_writer e roundtrip/checksum GREEN; nessuno stress256MiB completo dichiarato. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Hash a chunk, iter_checked/read_only_journal_uri streaming, chiusura esplicita connessioni/generatori; API lista limitata64MiB; budget payload e storage fisico.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R10 — MEDIUM — Errore nel primo close salta altri owner

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:236](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L236).
Correzione: `orchestration/hyperliquid_campaign.py:283` nel branch review.

Evidenza: Primo journal.close inietta OSError: il secondo journal non viene chiuso, mentre la lease viene rilasciata.

Impatto: Risorse residue e diagnosi di fallimento potenzialmente mascherata dal cleanup.

Riproducibilità / test: AdditionalForensicTests.test_close_failure_does_not_skip_other_owned_resources RED; test_all_resources_close_even_when_first_journal_fails GREEN. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Tentare tutti i close, rilasciare la lease in finally, aggregare errori e preservare il fallimento primario nella CLI. Validazione prima della lease e quarantena persistente.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R11 — HIGH — Replay esatto non attesta la traiettoria di esecuzione

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:229](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L229).
Correzione: `orchestration/hyperliquid_campaign.py:241` nel branch review.

Evidenza: Capture contiene frame, selection e final_report ma nessun desired/Risk/OMS/feedback completo; confronto finale non prova ogni passaggio.

Impatto: Differenze intermedie possono non essere rilevate se il finale coincide: claim EXACT_REPLAY troppo ampio.

Riproducibilità / test: AdditionalForensicTests.test_capture_contains_execution_trajectory RED; test_replay_checks_trajectory_not_only_final_pnl GREEN con comando alterato e finale lasciato invariato. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Registrare ogni ciclo con capitale, desired, Risk/reason codes, comandi, feedback, Accounting e costo storico; ReplayAudit confronta ogni record in streaming. Serialization stabile per set/Enum.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R12 — MEDIUM — Ownership H1 dipende dalla geometria più recente

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [integration/integration_files/hyperliquid_campaign_session.py:95](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/integration/integration_files/hyperliquid_campaign_session.py#L95).
Correzione: `integration/integration_files/hyperliquid_campaign_session.py:67` nel branch review.

Evidenza: Mapping mutabile (side,price)→level sovrascritto a ogni policy; collisioni di prezzo possono associare fill ritardato a lotto errato. Somme quantità float.

Impatto: TP/quantità del lotto scorretto, potenziale oversell nel modello H1; non è evidenza di esecuzione reale.

Riproducibilità / test: Analisi statica; COMPONENT_PROBES.json: ownership immutabile dopo cambio mappa, iniezione diretta hook; H1 integrato con partial fill/reconcile nei26 test. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Legare i livelli al client_order_id alla preparazione; pool quantità/target Decimal; collisioni BID una ownership, ASK aggregate con allocazione deterministica. Test componente non spacciato per OMS end-to-end.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R13 — MEDIUM — Equity finale usa L2 più vecchio del BBO

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:243](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L243).
Correzione: `orchestration/hyperliquid_campaign.py:296` nel branch review.

Evidenza: Inventario positivo, L2 mid100 e successivo BBO mid100.5: report marca100; riproduzione1001.162004 contro1001.667004.

Impatto: Equity/alpha finali divergono dal market state usato dalle decisioni e dal benchmark osservabile.

Riproducibilità / test: AdditionalForensicTests.test_newest_bbo_marks_inventory RED; test_report_uses_newest_observed_bbo_not_older_l2_mid GREEN. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Unico MarketState più recente; timestamp e semantica del mark espliciti. Drawdown aggregato segue sequenza effettiva dei campioni, senza riordinare coppie a parità di clock.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.

## R14 — MEDIUM — Budget tradizionale incoerente con cap Risk HL

Tipo: bug logico/implementativo confermato dal codice, con limiti di prova sotto.
File base: [orchestration/hyperliquid_campaign.py:83](https://github.com/RFlow02/trading_bot/blob/8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02/orchestration/hyperliquid_campaign.py#L83).
Correzione: `orchestration/hyperliquid_campaign.py:105` nel branch review.

Evidenza: Target tradizionale500 per lato contro max_order_notional200 nel bucket1000; native Risk può bloccare tutti i nuovi ordini del lato.

Impatto: Alternativa selezionabile ma non operativa sul fixture di confronto; nessuna motivazione economica per allargare il limite.

Riproducibilità / test: Configurazione base verificata staticamente; confronto offline H1/U2 dopo correzione produce fill e riconciliazione; non è prova di edge. I test senza prefisso sono in
`orchestration/orchestration_tests/test_hyperliquid_review.py`, salvo quelli del
recorder/replay documentati in TEST_EVIDENCE.md.

Correzione applicata: Ridurre solo il target HL al budget compatibile con il cap esistente; alias U2 del Quote Engine tradizionale, nessuna modifica a formule o soglie MEXC.

Stato: DONE nel percorso locale verificato; nessuna estensione al gateway live.
