# Prossimo esperimento: proposta non eseguita

Obiettivo: misurare quanto la disponibilità nativa dipende da cadenza quote e ritardo dei trade, distinguendola dall'estimatore first-observed. Nessuna selezione a posteriori per ottenere una shortlist.

Preregistrare tre finestre da **600s** in almeno due regimi UTC8h, con calendario preciso e piano congelato prima della prima acquisizione. Universo esplicito di tre strumenti, includendo @107 e controlli con attività diversa scelti prima dei risultati; identità metadata/classificazioni vanno verificate nel nuovo piano. Dieci minuti consentono al massimo 60 blocchi da 10s per finestra: non garantiscono 20 blocchi popolati o indipendenti.

Budget proposto da sottoporre al preflight: sample 500ms, massimo 30000 frame/20000 eventi per finestra, 60000 eventi di campagna, queue 256, 32MiB raw per finestra, 128MiB di evidence e RSS soft stop 768MiB. Su tre strumenti, 1202 checkpoint teorici per strumento danno 3606 righe e circa 5.05MB nella stima conservativa, entro la guardia nativa di 8MiB. Il piano definitivo deve passare il preflight reale; un superamento del budget interrompe senza spostare finestre o soglie.

Esiti preregistrati: per lato/orizzonte, cause esclusive e ostacoli simultanei, età entry source/receipt, cadenza quote, ritardi transport→bus→worker, validi nativi, censura e blocchi popolati; profilo FIRST_OBSERVED separato e hashato. Conservare le soglie >=20 blocchi e missingness <=20%, i gate e i costi nativi. Confrontare i regimi senza imputare dati mancanti né attribuire significato a una variazione della sola misura post hoc.

La raccolta aggiuntiva richiede una nuova autorizzazione esplicita con calendario/budget; questa proposta non avvia reti, Paper o account exchange.
