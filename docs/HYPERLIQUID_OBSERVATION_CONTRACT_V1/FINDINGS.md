# Findings verificati

| ID | Gravità | Natura | Stato |
|---|---|---|---|
| OBS-01 | HIGH | Difetto di identificazione software | ROOT_CAUSE_CONFIRMED_AND_FIXED nel nuovo profilo |
| OBS-02 | HIGH | Accoppiamento ammissione V2/ranking V1 | ROOT_CAUSE_CONFIRMED_AND_FIXED nel nuovo profilo |
| OBS-03 | MEDIUM | Informazioni L2 non usate per il matching | ROOT_CAUSE_CONFIRMED_AND_FIXED; missing complessiva PARTIAL |
| OBS-04 | HIGH | Incompatibilità osservativa col protocollo congelato | OPEN per qualificazione pubblica; nessuna tolleranza allargata |
| OBS-05 | LOW | Affermazioni diagnostiche non supportate nell'immagine | Confutate mediante codice/dati |
| OBS-06 | HIGH | Feed slow predefinito e envelope fast non supportato | FIXED per codice/contratto; qualifica statistica ancora assente |

## OBS-01 — un requisito minimo era subordinato alla misura esatta

File: `research/research_files/hyperliquid_v2_channels.py:105–120`, `research/research_files/research_evidence.py:318–337`; fix: `hyperliquid_observation_profile.py:74–124`.

Evidenza: RED_DEPTH.log mostra BOOK_READY=False con livelli visibili che sommano oltre 1.000 USDC entro 10 bps. La selezione perdeva un predicato già provato perché il totale completo era ignoto. Riproducibile su baseline 220c9a0 con red_probe.py e nei raw storici. Il nuovo pubblico mostra sei UNAVAILABLE→PASS del gate di profondità, lasciando quantili e replenishment null. Impatto: esclusione sistematica di prefissi liquidi anche quando il minimo è dimostrato. Correzione: intervalli rigorosi per lato, persistenza con lower/upper bound, completezza separata. Verifiche numeriche di soglia, scadenza, unknown, book completo insufficiente e 300 oracle temporali avversariali.

## OBS-02 — requisito non pertinente ereditato dal ranking V1

File: `pair_selection/selector_files/research_selector_v2.py:225–273`; fix: callback esplicito native_gate_evidence, controllo dei sette nomi/regole/soglie; `hyperliquid_v2_evidence.py:122–152`.

Evidenza: il codice precedente richiede eligible e rankable V1 per RESEARCH_CANDIDATE; rankable richiede anche replenishment e quantili esatti. Il ranking V2 successivo usa invece margine, regimi, concentrazione e coverage. Una sola modifica al gate di profondità non rimuoverebbe questo blocco. La fixture completa produce sette PASS e shortlist V2 pur mantenendo V1 non rankable; vietare il metodo di fallback V1 non impedisce il Paper sintetico e il replay esatto. Impatto: correzione della profondità apparentemente efficace ma ancora incapace di attraversare la pipeline. Correzione: contratto esplicito e distinto, receipt separata; nessun riempimento delle feature V1 e nessuna sostituzione di gate.

## OBS-03 — l'osservazione L2 era assente dalla serie dei mid

File: `research/research_files/hyperliquid_v2_evidence.py:98–110`; fix: `hyperliquid_observation_profile.py:35–71`.

Evidenza: caso esatto con entry e future touch L2 osservate entro i limiti, nessun evento BBO: vecchio replay produce missing, nuovo produce due markout validi con known-at ai receipt reali. Nei 434 esiti storici recupera 5 valori, nei 208 nuovi ne recupera 10. Riproducibile con test_hyperliquid_observed_quotes.py e le due proiezioni raw. Impatto: informazioni effettivamente disponibili venivano escluse. Correzione: proiezione causale di osservazioni reali, conflitti fail-closed, niente duplicati che rinnovano il clock. Il fix non promette osservazioni non pubblicate.

## OBS-04 — gli esiti residui non sono identificati entro 250 ms

File: `research/research_files/research_evidence.py:365–391`; EVIDENCE/PUBLIC_DIFFERENTIAL.log e CAUSAL_TRACES.json nell'archivio pubblico.

Evidenza nuova: 42 esiti senza pre-trade mid entro age 250 ms, 70 con primo future quote oltre lag 250 ms, 2 senza future quote in finestra; 9 separatamente censurati. Le ragioni descrivono la causa principale secondo precedenza, e le tracce conservano anche entry e future separati. Non è corretto contare i censurati come missing. Riproducibilità: confronto offline sul medesimo archivio e oracle intero indipendente concordante con tutti gli outcome. Impatto: la campagna non soddisfa la missingness V2. Proposta: testare feed documentati alternativi senza alterare clocks e tolleranza, oppure formulare un nuovo estimando/piano da qualificare; nessuna qualificazione retroattiva o promozione automatica.

## OBS-05 — due assunzioni dell'immagine erano errate

File: `orchestration/hyperliquid_policy.py:40–47,77–91` (immutato); test_hyperliquid_observation_contract.py verifica veto ticker/depth a 5.000 ms. Non esiste qui il presunto veto a 100 ms. Due snapshot uguali possono racchiudere una traiettoria 100→110→100: quindi non identificano il prezzo intermedio. Il nuovo test di endpoint uguali conserva missing. Non sono stati allargati Risk o markout per far passare dati quieti.

I numeri di linea indicano i sorgenti congelati nel source manifest; per la baseline consultare il commit dichiarato e il diff. Nessun CRITICAL dimostrato entro questo perimetro. L'assenza di finding CRITICAL non è una certificazione di sicurezza o disponibilità.

## OBS-06 — l'alternativa fast documentata era esclusa da configurazione e parser

File: market_data/market_files/hyperliquid_public.py, nuovo hyperliquid_snapshot_feed.py, research/run_hyperliquid_v2.py, orchestration/hyperliquid_v2_campaign.py e hyperliquid_campaign.py. La sonda simultanea documenta slow circa 5 s contro fast circa 0,5 s, ma il primo parser strict rifiuta fast:true. L'errore originale è conservato, seguito da una proiezione offline con envelope esatto e nessuna autorità di selezione. La correzione produttiva separa quel metadata dal core soltanto nel modo dichiarato e limita a cinque livelli; unknown/aggregazione/fast falso o non booleano falliscono. Il flag entra in source/profile receipt, header Paper e controlli di coerenza. Un Paper legacy non può attivare fast tramite un header non verificato. Nuovo smoke source-pinned da 20 s e test end-to-end fast confermano registrazione, sette gate, OMS, Accounting e replay senza fallback V1. La causa software è corretta; la discrezione delle osservazioni e l'insufficienza statistica non sono dichiarate risolte.
