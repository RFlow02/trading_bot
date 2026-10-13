# Test e falsificazione

Replay completo di tutti i4 modelli INJ su entrambe le catture: **143096 righe esatte**, zero mismatch. Decision generation, campi frozen, native traces, quantità, opportunità e diagnostiche verificati. Statistiche primarie/IC storiche esatte, compreso il contrasto post-freeze ER03. Oracle full/projection su3 posizioni per ciascun modello snapshot e input:12 confronti reali;12 regressioni Audit04 includono l'oracle sintetico originale e native-class identity.

14 test diagnostici tutti PASS: trade-before-snapshot same-ms; fixture sub-ms osservabile book-before-trade; più trade/ms; print uguali con source diverse e duplicate; print non causativo post-fill; snapshot invariata; partial/queue consumption; gap/L2 invalid; future mutation/prefix; full replay gate; receive/nonce insufficienti; collisioni native; osservazione passiva identica; quantità/markout/decomposizione.

4 falsificatori replay aggiuntivi tutti PASS:18 reinitialization contro2 invalidazioni al top;17 collisioni H3 fuori dai tie book/trade; common markout e chiusure razionali esatti;320 identità causative modificate mai antecedenti alla prima divergenza. Tutti i233 replay strumentati ×2 modelli sono uguali alle rispettive righe frozen.

Suite produttiva originale: **3437 test, 2 FAIL, 6 ERROR,0 skip**, nomi e traceback identici alla baseline ER03/Audit04. Nessuna nuova regressione. Dettaglio machine-readable in suite_comparison.json e log integrale production_suite.log. La suite non è interamente verde.

Problemi dell'harness nuovo trovati e corretti prima dell'accettazione: nome iniziale replay.py in conflitto con il package produttivo; attributo residual non serializzato nel test; keyword-only full da passare esplicitamente al code-object clone. La review ha inoltre respinto l'assunzione che tutte le divergenze attive fossero invalidazioni al trade e ha distinto i18 recuperi EMPTY. Log di tentativi falliti preservati; nessun test o componente produttivo modificato. Nessuno di questi problemi ha cambiato risultati ER03 storici.

Gli esiti di test non provano wire ordering reale o FIFO. La fixture sub-ms è dichiaratamente sintetica e non viene applicata alle catture. Le verifiche rifiutano la trasformazione di receive order, tail nonce, print successivi o collisioni di classe in prove di esecuzione exchange.
