# Hyperliquid: verifica della causa e correzione del contratto osservativo

Baseline: `220c9a0d6fb175d80850cdb7ede6adee480744f4`, branch `fix/hyperliquid-research-root-causes-v1`. Master e checkout operativo conservati. Questa revisione corregge anche la conclusione incompleta del precedente audit: conoscere l'intera profondità non è necessario per dimostrare un suo minimo.

## Esito verificato

- **FIXED — minimo di profondità:** prefisso full precision → intervallo rigoroso → persistenza del predicato minimo → stesso gate nativo. Nelle sei osservazioni pubbliche il gate passa senza conoscere il totale della banda.
- **FIXED — dipendenza dal ranking V1:** il nuovo profilo conserva i sette gate, le loro soglie e tutta la statistica V2, ma non pretende metriche del ranking V1 che il ranking economico V2 non usa. Le metriche esatte mancanti restano `null`; non viene sintetizzato replenishment.
- **PARTIAL — markout:** gli snapshot L2 forniscono ulteriori prezzi realmente osservati. Nei raw storici i validi passano da 126 a 131 su 434 esiti. Nel nuovo pubblico passano da 75 a 85 su 208; 114 rimangono missing e 9 censurati. Entry e lag restano 250 ms.
- **CONFUTATO — Risk a 100 ms:** il percorso Hyperliquid usa già 5.000 ms. Nessun parametro Risk viene allargato. Il profilo dichiara esplicitamente Research 8.000 ms e Paper/Risk 5.000 ms, per scopi differenti.
- **FIXED — feed e compatibilità fast:** supporto esplicito al feed documentato FAST_5, parser stretto per il solo campo osservato fast:true, piano/qualification vincolati e stessa modalità fino al Paper. Il default del nuovo prepare CLI usa FAST_5; i piani vecchi restano SLOW_20. Nessun cambio ai limiti Risk o ai 250 ms.

**FULL finale:** 4610 test: 4607 PASS, 3 SKIP; 284 moduli; 298.04 s. Tutte le 4571 identità precedenti conservate, nessun test precedente modificato, nessuna mutazione dei file durante la FULL.

## Prova pubblica successiva alle correzioni

Tre finestre SLOW_20 fisse di 60 s, @107/HYPE e @142/UBTC, preregistrazione esplorativa, una connessione alla volta, zero riconnessioni, 1477 frame e 1485 eventi normalizzati. I timestamp effettivi sono conservati nel piano. Source manifest intermedio: `f630223dfbd53c5b309a841476c35ca8b2c8cfa49876c0193fc6cc75e196fe38`, riproducibile con il checkout immutabile 8c9fb6b. Replay nativo byte-identico: `da357dbe2482ceef4f727a7c7a084df984e723211c9eb69c08135931bd37f871`. Questi dati non vengono rietichettati con i sorgenti finali.

| Coin | Finestra | Gate profondità | Coverage del nuovo profilo | Markout validi |
|---|---|---|---:|---:|
| @107 | observability_1 | UNAVAILABLE → PASS | 97.3083% | 15 → 17 |
| @142 | observability_1 | UNAVAILABLE → PASS | 97.3083% | 10 → 12 |
| @107 | observability_2 | UNAVAILABLE → PASS | 97.8483% | 22 → 24 |
| @142 | observability_2 | UNAVAILABLE → PASS | 97.8483% | 8 → 10 |
| @107 | observability_3 | UNAVAILABLE → PASS | 98.0583% | 13 → 15 |
| @142 | observability_3 | UNAVAILABLE → PASS | 98.0583% | 7 → 7 |

Il PASS riguarda il requisito minimo di profondità. Non equivale a PASS degli altri gate, qualificazione statistica o ammissione. Il pubblico produce shortlist vuota: mancano requisiti di durata/disegno/assunzioni/statistica e alcuni spread falliscono i gate congelati. Nessun Paper pubblico viene avviato.

## Verifica ulteriore e correzione del feed alla fonte

La documentazione ufficiale espone fast, con cinque livelli invece di venti. Una sonda preregistrata di 30 s, due connessioni contemporanee, ha osservato 118 messaggi fast contro 14 slow includendo warm-up. Le 55 osservazioni in finestra per coin hanno mediana interarrivo 536 ms e massimo 891 ms. Gli acknowledgement e il raw sono conservati. Il parser originale rifiuta il campo aggiuntivo fast:true: è un'incompatibilità reale da correggere con un envelope esplicito, non una ragione per scartare il feed.

Su quegli stessi trade, aggiungere le touch fast realmente osservate porta HYPE da 4 a 12 markout validi su 28; UBTC resta a 0 su 12. Questo falsifica sia «fast è inutilizzabile» sia «fast risolve tutti i missing». Il confronto è esplorativo; il campo fast è osservato sul wire e non incluso nella definizione WsBook della pagina ufficiale. Il nuovo adapter accetta soltanto la forma esatta, fast:true e al massimo cinque livelli, con request full precision e piano fast dichiarati; gli altri controlli restano quelli nativi.

Dopo la correzione è stato acquisito un nuovo smoke nativo FAST_5 di 20 s, una connessione, due coin, 260 frame/263 eventi: nessun errore, replay esatto `f21ed2551828cc11e08798651a8f2dd0b96a5c1c4987c22f40c48ad613bb516c`, source finale `a7b375283768f07eb820fd729f976a82b7c7ba8a65b2031fcd964bda836349b4`. Entrambi i gate di profondità passano; 19 markout validi su 36 esiti, 12 missing e 5 censurati; coverage osservativa 91,455%, limitata anche dall'avvio della finestra breve. Non confrontare questi conteggi con le precedenti finestre come se fossero un esperimento simultaneo. Tutti gli altri requisiti restano attivi e la shortlist rimane vuota. [Dettagli](FAST_FEED_REVIEW.md).

## Catena e punto della perdita

`WS full-precision snapshot → parse_l2_snapshot → L2SnapshotBook.raw_state_fields → ResearchChannels → checkpoint/SQLite → replay_symbol → PairProfile + gate_evidence → evaluate_campaign → select_verified → Registry/Portfolio/U1/Risk/OMS/Paper/Accounting/Journal`.

La perdita primaria avveniva in `ResearchChannels`: se mancava un livello esterno alla banda su uno dei lati, l'intera coppia di profondità veniva sostituita da `None`. Replay e coverage scartavano quindi anche il predicato minimo già dimostrabile. Il nuovo payload separa l'intervallo dalla profondità esatta. Il gate usa solo la prova pertinente; quantili e replenishment non ricevono i lower bound come se fossero misure esatte.

La seconda perdita avveniva nel solo uso del canale BBO per i mid: il nuovo profilo include anche le touch L2 osservate. Mantiene ordine di ricezione, source time e known-at; ignora rollback di quote obsolete, invalida conflitti alla stessa source time e non rinnova duplicati. Nessun prezzo viene inventato fra due messaggi.

La terza causa era nella scelta di feed: lo slow è inadatto a fornire osservazioni frequenti entro un protocollo a 250 ms. Il feed fast è ora selezionabile e preregistrato, ed è portato coerentemente anche nel trasporto Paper e nel replay. Rimane comunque un flusso discreto, senza garanzia di osservazione entro ogni deadline.

## Correzioni alle ipotesi dell'immagine

La proposta sul minimo di profondità è valida. L'ipotesi «snapshot identici prima e dopo ⇒ prezzo invariato nel mezzo» è invece falsa: il prezzo potrebbe muoversi e tornare. La documentazione non promette un intervallo massimo di 0,5 s. In queste acquisizioni lo slow L2 ha mediane intorno a 5,2–5,35 s e massimi fino a 5,638 s. Il BBO è un flusso di cambiamenti, non un heartbeat. [Documentazione ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions).

La mancanza di informazioni entro la tolleranza congelata non si corregge etichettandole valide. Eventuali feed alternativi, nuovi estimandi o tolleranze richiedono un piano e una qualificazione distinti. Vedi [evidenze](TEST_EVIDENCE.md) e [passi successivi](INTEGRATION_AND_ROLLBACK.md).

## Limiti

Il feed troncato continua a non identificare la profondità totale, i suoi quantili o replenishment. Il nuovo profilo identifica un requisito minimo, non queste altre grandezze. I risultati temporali mantengono l'asse locale di ricezione del protocollo: non sono rendimenti di un ordine eseguito né una prova di prezzo exchange a latenza zero. La freshness limita l'uso di uno stato osservato; non certifica la liquidità continua fra snapshot.

Non esistono evidenze di edge economico o production readiness. La receipt distingue qualificazione del codice offline, piano e dati statistici; non sostituisce i gate né abilita trading reale. Nessun merge, cancellazione di branch, wallet, chiave, endpoint privato o ordine venue.
