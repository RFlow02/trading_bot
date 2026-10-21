# Correzione della classificazione entry e preparazione del merge

Il caso segnalato è riprodotto dalla regressione RED: una quote già ricevuta con timestamp exchange strettamente successivo al trade veniva descritta come ambiguità temporale. Il controllo usa ora l'esistenza effettiva di una quote same-source: `PRE_ENTRY_TIMESTAMP_AMBIGUOUS` soltanto per uguaglianza del timestamp, `NO_PRECEDING_QUOTE` quando tutte le quote già disponibili hanno source successivo e non c'è predecessore. Predecessori validi/stale, arrivo successivo e priorità degli ostacoli futuri mantengono i propri motivi.

La correzione è una riga del classificatore diagnostico. Schema, insieme dei motivi, contratto temporale, markout nativi, gate e autorità Paper restano invariati. Quattro nuove regressioni distinguono future-source, same-source anche con altra quote successiva, predecessori validi/stale e cause simultanee. I 24 test mirati passano.

FULL congelata: **4749 test, 4746 PASS, 3 SKIP**, nessun errore o modifica durante l'esecuzione. Tutte le 4745 identità precedenti conservano l'esito; 311 sorgenti di test preesistenti invariati. Tre receipt rigenerate dal protocollo ufficiale dopo FULL: 3 PASS, 45 mutazioni della configurazione REFUSED e 3 receipt della release precedente REFUSED.

Ricostruiti nuovamente entrambi i dataset autentici: tutte le 24 celle, i ledger diagnostici, gli shadow nativi e i report temporali sono identici ai precedenti risultati. Oracle raw-wire indipendente: 318 esiti concordi. Nessuna modifica degli originali e nessuna nuova acquisizione/sessione Paper. @107 conserva 50 validi, 52 entry stale, 15 futuri oltre 250ms e 1 censura.

Commit dei sorgenti `3292dfa6170a7a392ec6512610bb1256ba92db1a`; manifest `e039aa0df92d510dd3493b167587f9536b36af419d3de401104dd68fd74942d2`. Base master verificata `63d6199705d9671526311a8626b1be279c811f21`. Prima della pubblicazione, l'albero effettivo del merge deve coincidere col branch qualificato; il push sarà senza riscrittura della storia. Le evidenze precedenti restano congelate nelle proprie cartelle. Le tre receipt in config sono quelle correnti.

`VERIFICATION.json` contiene controlli e hash; `QUALIFICATION_EVIDENCE.zip` conserva sorgenti, profili, identità/esiti e worker ufficiali; `TEST_RUNS.zip` conserva snapshot iniziale e console. RED.log mostra il difetto prima della correzione; GREEN.log i test positivi. I due AFTER.json registrano separatamente manifest della capture e manifest dell'analisi corretta.
