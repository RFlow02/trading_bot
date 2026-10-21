# Prossimo esperimento minimo — proposta, non eseguita

Scopo: verificare se una piccola selezione diversificata offre spread osservabile e markout causalmente utilizzabili. Non dimostrare redditività e non autorizzare Paper.

Prima dei dati, congelare un nuovo piano EXPLORATORY, sorgenti, profilo FAST_5, policy diagnostica e identità. Una sola richiesta pubblica metadata; selezionare al massimo tre Spot/USDC tramite la regola `ROUND_ROBIN_NOTIONAL_STRATA_V1`, con floor 20.000 di daily notional e identità/venue constraints native. Nessuna selezione basata sui risultati osservati successivamente. Classificazioni UNKNOWN restano UNKNOWN.

Budget proposto: una connessione pubblica WS, una finestra fissa di 120 s, massimo tre coin, BBO + trade + full-precision FAST L2, checkpoint 500 ms, zero reconnect, massimo 30.000 frame, 60.000 eventi, queue 256, capture 16 MiB, RSS soft stop 768 MiB. Eventuali candele 15m di contesto: una richiesta per coin, fino a 90 chiuse, esplicitamente comprese nell'autorizzazione. Nessun account.

Stop al primo gap, errore identità/wire, overflow o limite risorse. Conservare tutti i candidati, fallimenti e casi indisponibili. Nessuna estensione della finestra o ricerca iterativa di soglie favorevoli. Matching nativo 250 ms invariato.

Readout: tutti i sette gate, spread e persistenza, depth bounds, source/receipt age, cadenza, missingness/censura e blocchi per lato/orizzonte, limiti di sizing. Questo pilot ha una sola finestra: non può qualificare Research V2. Un segnale utile giustifica soltanto il disegno di un successivo VALIDATION preregistrato e fuori campione.

**Richiede autorizzazione umana separata prima di qualsiasi chiamata pubblica.** Nessuna richiesta di rete è implicita nell'esecuzione del diagnostico offline o nella rigenerazione receipt.
