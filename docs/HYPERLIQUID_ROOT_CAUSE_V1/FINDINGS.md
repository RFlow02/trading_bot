# Finding e stato finale

| ID / gravità | Categoria e primo punto | Evidenza riproducibile | Impatto | Correzione / stato |
|---|---|---|---|---|
|Q04 / MEDIUM|Difetto architetturale; baseline research_evidence.py:19–29, market_observer.py:4/9, orchestration/contracts.py:13|q04_red.log contro629; q04_green.log; DEPENDENCIES_baseline/candidate;12AST identici|Research dipende da packaging/inizializzazione degli import CCXT/MEXC non necessari; nessuna connessione provata|common/*, loader/import Paper locali; ROOT_CAUSE_CONFIRMED_AND_FIXED nel percorso Research/CLI|
|Q05 / HIGH|Limite di osservabilità al wire; market_data/market_files/hyperliquid_spot.py:154/220 riconosce correttamente il prefisso e il witness|28/28snapshot per ciascuno di HYPE/UBTC/UETH incompleti; raw e EXACT_VISIBLE_DEPTH; oracle/counterexample|Depth completa non identificata; copertura0e nessuna selezione; non prova assenza di liquidità reale|Nessun bug di unità o delta confermato. Lower bound full precision separato, aggregazione non qualificata; ROOT_CAUSE_CONFIRMED_STRUCTURAL_LIMIT|
|Q06a / MEDIUM|Bug confermato di precisione del join; research/research_files/research_evidence.py:352–375, legacy pair_metrics_updated.py:816–826|q06_boundary_red/green, boundary_markout_probe.py, test a±1ns e tempi diversi|Un match esattamente250ms può essere escluso e ridurre i conteggi; nessun caso osservato nei434outcome storici|Builder HL:102 abilita interi, prezzo/formule invariati; ROOT_CAUSE_CONFIRMED_AND_FIXED su HL|
|Q06b / MEDIUM|Limite di canale e protocollo causale; ResearchChannels:75–99, replay_symbol:336–375|434tracce, CAUSE_CROSSTAB, FRAME_CLOCKS;126validi/45censurati/263missing|Quote assenti, stale o oltre lag; non riparabili da un numero elevato di messaggi complessivi|Trace individuali e BBO+L2 separato:5match diagnostici aggiuntivi. PARTIALLY_MITIGATED; sufficienza empirica OPEN|
|Q07 / LOW|Disallineamento schema aggregato osservato/native; hyperliquid_spot.py:154–156|24raw aggregati storici e4nuovi con spread, tutti HTTP200; AGGREGATE_SCHEMA_DIFFERENTIAL e PUBLIC_CORRECTED|Rifiuto prima di Market State, nessun notional erroneamente qualificato; estensione semantica non definita|hyperliquid_aggregate_quarantine.py:10–36, chiavi/versioni/modi stretti, nessuna eleggibilità. PARTIALLY_MITIGATED; semantica ufficiale UNRESOLVED|

Ogni riga indica la prima causa, non soltanto il modulo che ne riporta il sintomo.
Le linee fanno riferimento alla baseline629per i difetti originari e ai sorgenti
a4c69a6per le correzioni; i relativi file sono nel repository.

Riprodurre Q04/Q06a usa la medesima sonda su due checkout. Le sonde RED di
Q05/Q07 e della nuova diagnostica provano assenza di capacità, non trasformano
un rifiuto deliberato o un limite informativo in un bug software. Nessun CRITICAL
confermato; non è una prova di assenza di difetti fuori dal perimetro.

Limite legacy esplicito: il matcher MEXC mantiene il default float e quindi il
difetto teorico di confine. Il mandato richiede comportamento legacy invariato:
correggerlo richiede una qualifica separata. Non si dichiara FIXED l'intero modulo
per ogni consumer. Le nuove rappresentazioni non hanno alcuna receipt operativa.
