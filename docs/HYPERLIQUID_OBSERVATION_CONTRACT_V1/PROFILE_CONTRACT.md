# Contratto del profilo

ID: `HL_FULL_PRECISION_MINIMUM_DEPTH_OBSERVED_QUOTES_V1`. I piani storici senza `data_profile` restano `HL_EXACT_FULL_BAND_BBO_V1`. Il nuovo prepare CLI espone il profilo e lo scrive nel piano prima dei dati; l'API Python conserva il default storico per compatibilità.

Il parametro booleano l2_fast è congelato nel piano e nel qualification profile. FAST_5 richiede il nuovo profilo e un envelope con fast:true, esattamente coin/time/levels/fast e non oltre cinque livelli per lato. SLOW_20 conserva il contratto core senza campi aggiuntivi. Non si mescolano due feed book nello stesso stato e non si accetta nSigFigs/aggregazione come se fosse full precision. Il default CLI per i nuovi piani è fast; le API e i piani precedenti rimangono slow. Il Paper verifica il parametro contro il piano V2 ricostruito, conserva raw e wire originali e normalizza soltanto il metadata esplicitamente riconosciuto.

## Profondità

Per ogni lato, touch p, banda b=10/10000: bid ammissibili x≥p(1−b), ask x≤p(1+b). L=Σ prezzo×size dei soli livelli visibili ammissibili. La size invisibile non negativa implica D≥L. U=L solo quando un livello strettamente esterno testimonia la completezza; altrimenti U è sconosciuto. Un livello esattamente al bordo è interno e non testimonia la completezza.

Per soglia R=order_notional/participation, un intervallo supporta certamente il minimo se L≥R; dimostra insufficienza se U<R; negli altri casi il predicato è sconosciuto. Nel percorso attuale order_notional=budget/10 e participation=0,1, quindi R=budget, calcolato esattamente dal Decimal configurato, senza float per il confronto.

Sugli intervalli campionati validi, tagliati alla scadenza di ticker e book e senza estrapolare la coda, T è la durata osservata. Per lato: persistenza_lower=T_certo_pass/T; persistenza_upper=1−T_certo_fail/T. Il valore two_sided nativo è min(persistenza_bid,persistenza_ask), NON la frazione di tempo in cui i due minimi sono contemporaneamente verificati. Questa limitazione preesistente è conservata e testata esplicitamente. PASS solo se lower≥soglia; FAIL solo se upper<soglia; altrimenti UNAVAILABLE. A T=0 resta UNAVAILABLE.

Razionale esatto per somme e confronti, nanosecondi interi per durate. Float solo per visualizzare frazioni/margini. La coverage è distinta dalla persistenza e resta soggetta al gate nativo. Quantili della profondità e replenishment rimangono metriche esatte: mai ricavati dalle variazioni di lower bound.

## Prezzi e tempo

Usare soltanto BBO reali e touch full precision realmente contenute negli snapshot L2. Nessuna interpolazione, riempimento, deduzione di un prezzo invariato fra estremi uguali o heartbeat locale. Source time, receipt time e availability restano separati. L2 vecchio può fornire il suo book, ma non sostituire una quote con source time più recente. Stessa source time e touch conflittuali invalidano la finestra. Stessa source e touch duplicata non rinnova freshness.

Pre-trade mid: osservato prima del trade, source timestamp strettamente precedente e age≤250 ms. Future mid: primo evento effettivamente ricevuto a target o dopo, lag≤250 ms. Orizzonti 1 e 5 s; oltre fine finestra è censura. Il profilo congela Research 8 s, sample 500 ms e Paper/Risk 5 s per la configurazione consegnata. Ogni variazione è vincolata al piano e all'hash della qualification profile.

## Gate e ranking

V1 viene ricostruito per confronto e rimane non modificato. I sette gate nativi vengono ricalcolati con le stesse formule/soglie applicabili, sostituendo soltanto la prova intervallare per il predicato minimo e distinguendo la coverage osservativa. Il valutatore rifiuta nomi, regole o soglie differenti dal selector congelato. La statistica V2 (blocchi, intervalli, missingness, autocorrelazione, regimi) non cambia. Le feature del ranking V1 non sono requisiti del distinto ranking economico V2. Quest'ultimo richiede ancora la propria qualificazione di margine, regimi, concentrazione, coverage e identità.

La nuova semantica entra nel qualification profile insieme a feed, banda, clocks, freshness e ranking. Una receipt legacy non autorizza il nuovo profilo; gli archivi storici non vengono riscritti o riqualificati retroattivamente.
