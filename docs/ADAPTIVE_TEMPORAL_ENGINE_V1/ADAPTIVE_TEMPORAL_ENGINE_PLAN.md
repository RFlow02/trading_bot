# Adaptive Temporal Engine — piano prima dei sorgenti

Baseline remota verificata il 21 ottobre 2026: `fix/hyperliquid-research-root-causes-v1`, SHA `7f1be38c08433b6c34244f051de10ab81be0edec`. Master remoto `07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb`. Nuovo branch `feature/adaptive-temporal-engine-v1`; checkout baseline separato e immutabile. FULL iniziale avviata prima di qualunque modifica produttiva; esito e identità saranno allegati. Nessun merge.

## Architettura verificata e perdita di generalità

HL public transport → ResearchChannels (identità/clocks/snapshot replacement) → recorder SQLite/checkpoint/seal → build_window → replay_symbol → profile_from_channels → sette gate → evaluate_campaign → select_verified → Registry/Portfolio/U1/Risk/OMS/Paper/Accounting/Journal. MEXC usa lo stesso replay con default storici diversi. Non si devono sostituire snapshot con delta o confrontare direttamente epoch exchange e monotonic locale.

Il matching è incorporato in replay_symbol: entry source age 250 ms, future lag 250 ms, orizzonti 1/5 s, history 1000. Profile e statistics reiterano i due orizzonti; V2 aggrega in blocchi di 10 s, quattro celle side×horizon, 20 blocchi, missing 20%, coverage 80%. Queste non sono tutte costanti dello stesso tipo. Risk HL è già 5 s, Research 8 s: nessun collegamento automatico fra tolleranza di studio e autorizzazione.

## Contratti e moduli previsti

- `common/temporal_config.py`: dataclass frozen, schema/versione, durate in ns interi, parser strict di JSON, default espliciti, budget, estimator e statistical settings separati. Parametri strategy/risk/execution restano riferimenti hash ai contratti esistenti; nessun override di protezioni tramite Research. Config effettiva restituita per copia e hash canonico.
- `common/temporal_engine.py`: motore puro, senza exchange, I/O, wallet, strategia o ordini. Eventi normalizzati immutabili con venue/instrument/channel, identità, source clock, receive clock/domain, processing se conosciuto, origine e quote/reference/health. Risultati con entry, nominal target, osservazione reale, known-at, lag, stato, epoch, parametri effettivi e prova dell'adattamento.
- `common/temporal_cadence.py`: stimatore causale bounded, warm-up e stabilizzazione, quantili/MAD, burst e silenzio, reset su gap e cambio di regime. Frequenza di osservazioni, non prova di frequenza di cambiamento dei prezzi.
- `research/research_files/temporal_adapter.py`: normalizzazione esplicita dei record esistenti, manifest input, adapter verso le funzioni statistiche V2 riusate, confronto per estimando e fascia di lag. Processing sconosciuto resta sconosciuto, non viene inventato dal writer timestamp.
- Piano/CLI HL: opt-in `temporal_config` congelata nel piano prima dei dati; ricostruzione nativa e source pin invariati. Risultato temporal distinto dal canale legacy, summary V2 versionata e blocco esplicito della promozione di profili nuovi non qualificati. Nessuna sostituzione di output legacy, nessun fallback V1.
- Nuovi test in cartelle già raccolte da FULL, esempi JSON sotto config, sonde e benchmark esterni al checkout, documentazione ed evidenze nella presente cartella.

## Estimandi

1. FIXED_HORIZON: primo evento realmente ricevuto a target o dopo, entro max_lag preregistrato; non interpolato. Entry maximum age esplicita. Target e matching in ns interi.
2. FIRST_OBSERVED_AFTER_HORIZON: prima osservazione effettiva, con lag reale e budget massimo dichiarato. Non viene chiamata osservazione esatta all'orizzonte. No evento entro budget → missing esplicito, non valore riciclato.
3. ADAPTIVE_TOLERANCE: per ciascun reference congelare entry limit e future lag usando soltanto quote già causalmente disponibili. Future outcome e future cadence non possono modificare questa scelta. Nessun warm-up sufficiente o stream non stabilizzato → UNAVAILABLE; niente fallback adattivo permissivo.

L'entry deve precedere il reference nell'ordine osservato ed essere disponibile entro la sua ricezione: source age e disponibilità sono verifiche distinte. Il profilo legacy usa source timestamp strettamente precedente. Quote duplicate non rinnovano freshness né alimentano la frequenza; conflitti di identità invalidano. Source rollback non viene nascosto riordinando. I clock di ricezione/applicazione devono essere coerenti nel dominio dichiarato; il motore rifiuta sequenze non causalmente normalizzate.

Un gap/disconnect incrementa epoch, cancella entry e warm-up e impedisce future join attraverso il gap. Un silenzio senza segnale di trasporto è mancanza di osservazioni, non prova di disconnessione o di prezzo costante. Target oltre fine finestra → censored; target interno senza osservazione → missing, con causa e eventuale gap. Nessuna osservazione disponibile oltre il limite della finestra viene usata.

## Modello adattivo preregistrato

Deque bounded di intervalli positivi fra osservazioni informative deduplicate; quantile nearest-rank esatto, mediana e MAD, jitter, burst, source receive delay. Finestra, warm-up, stabilizzazione, quantile razionale, moltiplicatori razionali e min/max espliciti. Cambio di regime robusto confrontando gruppi recenti e passati; reset del solo stimatore, non dei prezzi, quando verificato. Gap resetta anche la continuità. Silenzio oltre budget fa decadere la stima, senza ampliare i limiti.

Formula base: proposal = ceil(multiplier × quantile + jitter_weight × MAD), poi clamp(min,max), dopo warm-up/stabilizzazione. Entry e future possono avere limiti/multiplicatori distinti. Storia bounded, revisione e known-at della stima salvati per ogni reference, condivisi nel report se identici per evitare duplicazioni di memoria. Defaults scelti prima della valutazione dei capture; nessuna ottimizzazione sul dataset storico.

## Complessità e risorse

Normalizzazione e scansione causale O(E); indice quote monotono per stream/epoch e lookup O(log Q) per reference×horizon. Nessuna scansione integrale delle quote per ogni trade. Percentili su deque di dimensione massima configurata, con cache per revisione. Output bounded da max_events, max_references×horizons e byte budget; rifiuto prima di produrre grafi incontrollati. Benchmark N e 2N, CPU/memoria, non SLA.

## Integrazione scientifica e compatibilità

Il percorso legacy rimane esattamente quello congelato, compresa la semantica float MEXC storica; non viene corretto incidentalmente. La nuova modalità equivalente 1s/5s/250ms viene confrontata su stati, outcome e timestamp; ogni eventuale differenza numerica viene esplicitata. I nuovi profili hanno nuovi hash e non riutilizzano receipt o source pin storici.

Il nuovo adapter riusa intervalli della mediana e test di dipendenza V2, separando side/horizon/estimando, blocchi e regimi. Per un numero diverso di celle, la correzione della famiglia deve essere ricalcolata, non copiare la costante per quattro celle. Threshold/statistical configuration versionata e dichiarata; minore missing non è validità statistica o edge. Tutti i nuovi estimandi rimangono research-only finché manca qualificazione indipendente. La scelta operativa può solo ricevere un veto aggiuntivo.

## Milestone e accettazione

M0 PLAN: questo documento + inventario hardcoded; commit prima dei sorgenti.

M1 CONFIG/FIXED: config strict/frozen e motore multi-horizon fixed/first; unità, ns boundary, clock/identità/gap/censura e risorse. Accettazione: durate arbitrarie valide, enum/versioni/unknown rifiutati, config immutabile e roundtrip/hash stabili.

M2 ADAPTIVE: stimatore e policy causalmente congelata. Accettazione: suffix-invariance delle decisioni, reset e warm-up, min/max, regime/silenzio, fixed vs adaptive separati, determinismo e limiti.

M3 ADAPTER/V2: adapter exchange-neutral, opt-in piano, metriche e shadow strutturate, provenance e veto nuovi profili non qualificati. Accettazione: vecchi piani/output immutati, nuova config source/profile-bound, nessuna modifica Risk/U1/OMS/Accounting, nuova pipeline di studio realmente eseguibile.

M4 VALIDATE/AUDIT: confronti su tutti i capture conservati pertinenti, benchmark, smoke pubblico breve solo dopo prove offline se necessario, FULL frozen finale, confronto completo delle identità, audit finale richiesto dall'utente su bugs/edge cases e correzioni con RED/GREEN. Commit separati per milestone e push sul branch dedicato.

## Rollback e limiti

Rollback tramite piani senza temporal_config e codice/receipt corrispondenti; i vecchi sorgenti restano disponibili per i recording source-pinned. Revert dei commit del nuovo motore senza eliminare dati, journal o inventario. Nessun force-push/reset dei lavori altrui.

Rischi: confondere clock, usare la cadenza futura, confondere evento uguale con nuova osservazione, aggregare estimandi diversi, trattare silenzio come continuità, allargare Risk, quantità di output e false comparabilità. Saranno esplicitamente oggetto dell'audit finale. Una conclusione statistica dei nuovi estimandi non può essere qualificata dai soli test o dai capture esplorativi; quella parte operativa resta separata se non dimostrata.


## Esiti e modifica esplicita del piano dopo il benchmark

FULL iniziale:4610 test,4607PASS,3SKIP. M0 piano salvato/committato prima dei sorgenti; l'indice esaustivo degli hardcoded è stato completato nella consegna, estendendo la ricognizione iniziale riportata nel piano. M1/M2/M3/M4 completate; i nuovi estimandi operativi restano OPEN per qualifica indipendente, come previsto.

Su richiesta dell'utente dopo il benchmark è stata aggiunta M5: memoria del percorso temporale incrementale stabile al crescere della storia. Il batch conserva per contratto l'intero report e resta opzionale; CLI streaming, indice temporaneo su disco, cache/query batch bounded e footer versionato sono in `MEMORY_ARCHITECTURE_AMENDMENT.md`. Causa misurata e confronto in `MEMORY_ROOT_CAUSE_AND_FIX.md`. Nessuna promessa di tempo totale costante o spazio disco costante.

FULL finale:4683 test,4680PASS,3SKIP;73 aggiunti,0 rimossi,stessi skip,0 problemi di identità. Sorgenti congelati09b8f68; nessuna modifica durante la suite.5,085 risultati streaming uguali al batch;678 outcome legacy senza differenze. Branch dedicato,nessun merge.
