# Discovery Manager V1 — implementazione e qualificazione offline

La policy opt-in `BALANCED_DISCOVERY_V1` assegna il budget di osservazione a regioni differenti dello snapshot. Il percorso predefinito resta `LEGACY_SPREAD_V1`. Il Pair Selector, la strategia E3B-4 e gli owner di esecuzione conservano le loro regole.

Sul file disponibile di 928 candidate, cinque posti coprono cinque regioni su nove, contro una per legacy e Pareto. Questo verifica l'obiettivo di copertura; **non dimostra più mercati utilizzabili, migliore P&L o sicurezza di listing**.

Baseline di sviluppo: `origin/master` aggiornato a `9e5997b5495e0abbf06cbf6b8f71cb199481697d`. Nessuna acquisizione MEXC o ordine durante questo incarico. Il lavoro usa un worktree e un branch separati.

## Audit del percorso esistente

| Punto | Comportamento osservato e intervento |
|---|---|
| `market_universe_updated.py:prescreen_market_making_candidates` | Gate tecnici/budget, spread e volume minimi; ordine `(-spread_bps, -quote_volume, symbol)`. Primitiva congelata, non modificata. |
| `research/run_pair_selection.py:run_selection` | Due tagli successivi: `prescreen_count`, poi `live_candidate_count`; storia opzionale e infine observer. Qui si integra l'opt-in. |
| `market_observer.py:observe_pair_profiles` | Warm-up e freshness congelati; uno strumento non pronto viene scartato. Se nessuno completa il warm-up, solleva `TimeoutError`. Prima non esisteva una sostituzione nel runner. Observer non modificato. |
| `pair_selector.py:select_pairs` | Hard gate e ranking relativo dopo l'osservazione. Non modificato e non usato per decidere le sostituzioni. |
| `orchestration/evaluation.py` | Misura l'attività sulla stessa osservazione. Nell'opt-in azzera i contatori al confine di ogni finestra e riusa i metadata già acquisiti. |
| `orchestration/decision.py` | Ranking, qualità, registro, attività, economia e operatività separati; UNKNOWN non passa. Contratto e gruppi non modificati. |
| `orchestration/controller.py` | Conserva il report integrale, referenziato dall'artefatto selection. Aggiunge soltanto un veto listing nel gruppo operativo per la nuova Discovery. |
| `activity.py`, `instrument_registry.py` | Soglie e qualificazioni restano autorevoli. Nessuna promozione, consenso o riqualificazione automatica. |
| `research/discovery_manager.py` preesistente | È il manager di campagne Controlled Discovery, cache e registrazioni. Non è stato sostituito. Può leggere un prescreen completo opt-in perché formato e ranghi contigui restano validi; la sua policy di campagne rimane distinta. |

Il Pair Selector esistente normalizza i competition rank con `1 - (rank - 1) / N`, media le feature dentro ciascuna categoria e poi le cinque categorie. Un singleton riceve 1. La nuova Discovery non modifica questi pesi né li presenta come una funzione di utilità validata: cambia quali mercati vengono studiati prima del ranking. Un insieme più vario non rende automaticamente migliore quel vecchio aggregatore.

## Perché non una somma pesata

Un peso su spread e volume implica una funzione di utilità non dimostrata: uno spread maggiore può descrivere selezione avversa o inattività; volume 24h non equivale a flusso corrente al prezzo delle quote. Non si può ricavare un rapporto economicamente corretto fra i due dal solo snapshot.

La policy implementata assegna **priorità di studio**, non qualità economica:

1. Rifiuta misure mancanti, negative, nonfinite, booleane o non numeriche. Volume deve essere positivo. Non imputa zero o mediane ai dati assenti.
2. Rifiuta identità incoerenti e ID condivisi tra simboli; collassa solo duplicati esatti. Un duplicato invalido non rende valida l'altra versione dello stesso simbolo. Nel runner verifica inoltre l'identità pubblicata tramite il contratto `Instrument` esistente, senza ricostruire campi mancanti. Strumenti fuori da quel contratto vengono esclusi esplicitamente.
3. Registra `log1p(quote_volume)` e calcola midrank empirici per spread e volume. I valori uguali condividono il quantile; non vengono spezzati per riempire artificialmente le celle.
4. Costruisce una griglia configurabile, per default 3 × 3. Nessuna fascia di spread è chiamata ottimale.
5. Sceglie la prossima cella minimizzando, in ordine lessicografico: massima occupazione dei due margini; somma delle occupazioni; occupazione della cella; indice della cella.
6. Dentro la cella sceglie il rappresentante più vicino al centro in distanza massima, poi distanza totale, poi simbolo. Le distanze sono fra coordinate di quantile e **non sono pesi di utilità spread/volume**.
7. Prosegue con lo stesso ordine per le riserve e conserva anche tutte le candidate oltre budget.

Con i quantili, `log1p` è una trasformazione monotona e non aggiunge capacità predittiva: è una diagnostica di scala. Il miglioramento strutturale sta nell'allocazione della copertura. Il tie-break lessicografico privilegia i primi indici quando il budget non divide i margini: è esplicito e deterministico, non una preferenza economica validata.

Il costo della policy è ordinamento più scansione delle celle occupate: O(n log n + nC), C ≤ 100. La preparazione degli ID condivisi ha un ramo conservativo di rimozione fino a O(n²) su input patologici. Il comparatore Pareto è O(n²); non viene usato nelle campagne.

## Confronto sullo stesso file

Fonte: `evidence/source_snapshot.json`, inizio `2026-10-17T19:33:52.123015+00:00`, SHA-256 `30393fa54bf96723c0744976beff0f9943e49a22f352d5461d5a6df26fe1f497`.

Il file contiene **3.058 mercati**, 1.400 compatibili e 928 candidate. La richiesta cita 3.088 per la prima campagna: non sono stati assimilati i due eventi. L'osservazione SMARS e i volumi indicati nella richiesta non vengono attribuiti retroattivamente a questo snapshot. Il confronto isola l'allocatore sulle stesse 928 righe: mancando i metadata originali non riproduce i veto aggiuntivi di identità e listing del runner opt-in.

| Algoritmo, budget 5 | Celle / 9 | Margini spread | Margini volume | Tempo osservato, solo allocazione | Jaccard medio, perturbazione ±0,1% |
|---|---:|---|---|---:|---:|
| Legacy spread | 1 | 0 / 0 / 5 | 0 / 0 / 5 | 6,3 ms | 0,676 |
| Frontiere Pareto | 1 | 0 / 0 / 5 | 0 / 0 / 5 | 36,8 ms | 1,000 |
| Quantili bilanciati | 5 | 2 / 2 / 1 | 2 / 2 / 1 | 8,3 ms | 1,000 |

Pareto massimizza spread e volume, ordina le frontiere e usa il migliore minimo dei due quantili come tie-break: continua a preferire la coda alta di entrambi. Per un obiettivo informativo non è la scelta giusta. La policy a griglia copre il massimo di cinque celle distinte consentito da cinque posti in questo caso. **La metrica di copertura coincide con l'obiettivo del metodo: non è una validazione indipendente della qualità dei mercati.**

Selezione bilanciata osservata:

| Simbolo | Spread bps | Volume quote 24h USDT | Regione spread / volume |
|---|---:|---:|---|
| FORM/USDT | 7,794 | 54.652 | bassa / bassa |
| XAN/USDT | 21,968 | 67.620 | media / media |
| PDDON/USDT | 62,804 | 158.436 | alta / alta |
| BOME/USDT | 7,659 | 65.354 | bassa / media |
| HOLO/USDT | 22,595 | 55.178 | media / bassa |

Sono candidate da studiare, non strumenti qualificati o raccomandati. I risultati completi di tutti i metodi, componenti, ranghi, esclusioni e parametri sono in `evidence/comparison.json`; i digest dei due file sono in `evidence/MANIFEST.json`. Il tempo è una singola misurazione su questo PC, esclude import e acquisizione e non è una garanzia prestazionale. La stabilità riguarda dieci perturbazioni sintetiche dello stesso file; non misura stabilità temporale, altri regimi o errori sistematici del feed.

## Finestre successive e budget finito

L'opt-in conserva l'observer esistente e non modifica la coorte mentre i suoi stream sono attivi. Per default: massimo due finestre, dieci osservazioni candidata-finestra, cinque membri simultanei dal parametro del runner, riserve entro `prescreen_count`.

- Ogni finestra dichiara membri ordinati e hash prima dell'osservazione. Un sopravvissuto riosservato costa un altro posto.
- Si sostituiscono warm-up non pronti/freschi o osservazioni con frazione registrata insufficiente. La frazione usa i tentativi con campione registrato, non l'intersezione temporale esatta di tutte le feature. La soglia configurabile è un requisito di ricerca; non modifica Health o Risk e non dimostra che il mercato sia inattivo.
- Guasti di stream, errori tecnici o diagnostica malformata interrompono la ricerca. Non vengono nascosti provando altri simboli.
- Storia non dimostrata esclude la candidata con il motivo del relativo owner. Nessun retry/paginazione viene aggiunto; al massimo una verifica per nuova candidata entro il pool finito. I sopravvissuti non ripetono quel controllo.
- Se le riserve non superano lo storico, non si elimina silenziosamente il membro fallito per trasformare una coorte parziale in completa.
- **Solo i profili della finestra finale** arrivano al Pair Selector. Tutte le finestre precedenti, tentativi, motivi e sostituzioni rimangono nel report. Nessuna sostituzione dipende da rank, markout o P&L.
- I contatori ActivityRecorder vengono azzerati al confine di finestra; i campioni scartati della finestra finale restano non quotabili.
- Una finestra finale incompleta o sotto copertura rimane PARTIAL; i gate esistenti impediscono la sessione.

Costo massimo pianificato: tre chiamate pubbliche iniziali alle primitive del runner (`load_markets`, API symbols, `fetch_tickers`), al massimo `prescreen_count` verifiche storiche se abilitate, al massimo `max_windows` invocazioni dell'observer. Ogni observer conserva la propria lettura metadata, warm-up limitato e pulizia nativa. I dettagli dei messaggi REST/WS dipendono dagli owner già esistenti: una primitiva può eseguire più richieste e il limite sulle candidata-finestre non è un conteggio esatto di pacchetti. Nell'opt-in il ResearchSource non aggiunge una seconda lettura di metadata dopo il runner.

## Listing risk: evidenza disponibile, non inferenza

Documentazione ufficiale consultata il 17 ottobre 2026:

- [Exchange information](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/exchange-information): `st`, `status`, `isSpotTradingAllowed`, `tradeSideType`. Per `st` la tabella documenta stringhe, l'esempio booleani: entrambe le forme esatte sono supportate.
- [Offline symbols](https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/query-offline-symbols): sospensioni/delisting e relativo tempo quando disponibile.
- [Announcements](https://www.mexc.com/api-docs/spot-v3/mexc-platform/get-announcements): lista paginata di titoli, URL e date; non un mapping completo e già normalizzato fra ID mercato e delisting futuro.
- [ST warning rules](https://www.mexc.com/en-GB/announcements/article/st-warning-rules-4407134392857).

Il codice legge soltanto i metadata `info` della risposta già posseduta. ST esplicito, pausa/offline, divieto spot, restrizioni di lato o contraddizioni producono veto. Campi assenti o malformati producono UNKNOWN. Non vengono scaricati annunci, eseguiti nuovi endpoint o dedotti tag da spread/volatilità. Il file storico del benchmark non contiene i metadata grezzi: lì il listing non è verificabile.

La copertura dei delisting annunciati resta `UNKNOWN` anche con `st=false` e mercato online. L'osservazione Research senza warning noto è consentita; **non è una dichiarazione di sicurezza**. Nell'opt-in il veto operativo impedisce Shadow/Paper finché il rischio listing non è chiarito da un contratto e una fonte adeguati. Non esiste un flag per trasformare UNKNOWN in PASS. Gli eventuali gate nativi FAIL e le loro ragioni restano FAIL.

## Evidenza durevole e compatibilità

L'oggetto additivo `report.discovery` contiene universo originale e ticker grezzi, API IDs, audit per mercato, motivi del primo gate esclusivo, componenti normalizzate, ordine completo, allocazione e hash, finestre, diagnostica, sostituzioni e coorte finale. `legacy_prescreen_rank` conserva l'ordine per spread nel sottoinsieme valido; `prescreen_rank` rappresenta la priorità effettiva opt-in. In prescreen-only l'elenco resta completo e non parte alcuna osservazione.

L'orchestratore conserva `STARK_RESEARCH_REPORT_V1` in `control/artifacts` e ne mette il riferimento hashato in `STARK_SELECTION_V1`. I vecchi campi restano presenti; nessun manifest precedente viene riscritto. La decisione continua a riportare i gate del Pair Selector e i motivi di NO_SESSION. Un prescreen standalone viene salvato nel JSON indicato da `--output` come prima.

Le regole Git del dossier preservano i byte originali dell'evidenza, incluse le terminazioni di riga. È stato verificato anche un checkout nuovo dall'indice: sorgenti, configurazione e artefatti mantengono i byte usati per i digest. I nuovi sorgenti Discovery hanno LF esplicito, senza rinormalizzare i sorgenti congelati.

Il registro mantiene i suoi source pin. Modificando codice incluso nei pin una qualifica può risultare `CODE_COMPATIBILITY_DIFFERS`: non sono stati aggiornati gli hash per autoapprovare il branch. La qualificazione di un componente offline non qualifica un nuovo strumento o una modalità pubblica.

## Verifica e limiti aperti

Comandi riproducibili e risultati sono in [QUALIFICATION.md](QUALIFICATION.md) e nella guida [POWERSHELL.md](POWERSHELL.md). I risultati di regressione sul master e sul branch vengono confrontati per identità dei test, non solo per totale.

Difetti della bozza scoperti e corretti: uso di `candidates` prima dell'inizializzazione; aggiornamento dello storico con firma errata di `dict.update`; contatori che mischiavano finestre; coorte che avrebbe potuto restringersi senza alternativa valida; diagnostica mancante scambiata per successo; stato UNKNOWN che avrebbe attenuato un FAIL nativo; tentativi precedenti etichettati come mai osservati; firma dipendente dall'ordine per duplicati numericamente uguali ma con rappresentazione JSON diversa. I test dedicati e le mutazioni coprono le proprietà operative rilevanti.

Limiti che richiedono altri dati o una nuova decisione:

1. Frazione utilizzabile e rankable per policy: non misurabile qui. Serve osservazione temporale comparabile, con budget, intervalli, simboli esclusi e costi dichiarati; non basta il caso SMARS.
2. Quote volume 24h, grana dei quantili e celle sparse possono sprecare osservazioni. Il default 3×3 è un criterio operativo trasparente, non un optimum economico. Un prior dinamico di attività richiederebbe nuova evidenza; non è stato inventato.
3. Copertura annunci e validità temporale del listing non qualificate. Servono ID, istanti di disponibilità, completezza, aggiornamento e trattamento delle rettifiche; niente parsing euristico dei titoli come prova di sicurezza.
4. Se cambiano sostanzialmente le soglie della popolazione, i quantili cambiano: la normalizzazione è relativa alla coorte. Ticker stantii, volumi non rappresentativi e metadata del provider restano rischi del dato.
5. Il TTL della selezione del LiveResearchSource preesistente decorre dall'inizio dell'osservazione. Finestre lunghe possono esaurirlo e portare a rifiuto conservativo. Non è stato esteso o aggirato da questa policy.
6. Molte candidate simultanee, spesa API effettiva e robustezza pubblica dell'opt-in non sono qualificate da test sintetici. Non sono stati allentati i gate pubblici per eseguire una prova.
7. Nessuna nuova strategia economica, edge, redditività o maggiore sicurezza di trading è dimostrata da questo rilascio.

### Rilievo separato sulla primitiva legacy

`minimum_order_notional` usa il controllo numerico legacy basato su `math.isfinite`, che in Python accetta anche booleani: con `limits.cost.min=True` restituisce `True` e un budget di 1 risulta compatibile. Il caso è stato riprodotto in lettura, senza modificarne la semantica congelata. La validazione stretta dei limiti pubblicati e delle relative unità va affrontata separatamente; questo prescreen conserva il controllo minimo esistente e non certifica fattibilità degli ordini, rounding, bande di prezzo o capitale. I controlli nativi successivi e il veto listing restano necessari. Questo difetto preesistente non è stato nascosto come risultato della nuova Discovery.
