# Test, sonde e limiti

## Baseline e suite nativa

SHA `9dcc77d3777784d240b1c481b1817c9f5c64120f`; Python 3.14.7 / SQLite 3.54.0 / CCXT 4.5.78. `python -B -s -m tools.run_suite FULL --jobs 8 --output DIR_ESTERNA`: **4.386 PASS, 3 SKIP, 0 errori**, 255 moduli, 292,41 s. Un'unica esecuzione full condivisa con audit OMS, effettuata prima di aggiungere i documenti. [Report](evidence/SUITE_REPORT.json), [console](evidence/full_suite_console.log), [comando/ambiente](evidence/FULL_RUN.json).

I tre skip ereditati sono `V3IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay` in test_g2_bounded_checkpoint, `V4IncrementalSessionTests.test_incremental_inspection_is_identical_to_independent_full_replay` e `V4TrialDiagnosticsTests.test_v3_rows_equal_v2_rows_except_the_declared_state_commitment` in test_long_run_bounded_v4. Identità complete nel report. Non sono convertiti in PASS; nessun test modificato.

Motivi raw: API accelerazione V2 distinta dai test V3; API V2 distinta dai differential V4; diagnostics V2 rifiutata su V4. I nomi dei test alternativi sono indicazioni del repository, non una misura di coverage equivalente: [dettagli raw](evidence/NATIVE_FAULT_TEST_DETAILS.json).

La suite è stata lanciata con env allowlist senza variabili di credenziali e guardia di rete sui processi che ereditano PYTHONPATH, permettendo loopback di servizio Windows. I subprocess `-E` non caricano tale guardia: limite esplicito, non un isolamento firewall certificato. I test live restano opt-in, non attivati. Nessuna credenziale/account è stata usata; nessun endpoint privato, ordine, firma o wallet. Gli script guardia/runner originali sono conservati `.py.txt` e non fanno parte del prodotto.

## Sonde nuove deterministiche

[quote_probe.py](evidence/quote_probe.py), [output](evidence/quote_probe.json), [driver](evidence/run_diagnostics.py), [determinismo](evidence/determinism/determinism.json). Insieme ripetuto con PYTHONHASHSEED 0/12345: output quote identico, SHA256 `7fec789adc47752153c1b80aaea50134628f510cf3202d1245a4ee32de0b793d`. La randomizzazione interna è fissata a 20261019. Le sonde rifiutano connect/getaddrinfo/sendto e non leggono credenziali.

Le proprietà generate coprono 3.000 configurazioni finite nel dominio ordinario: mid da circa 1e-6 a 1e7, half spread relativo .00001..02, L=1..8, k=.5..3, step=.01..1, decay=.1..1 e budget 1..1e5. Verifiche: should_quote, own bid<ask, prezzi/notional positivi finiti, monotonicità livelli, conservazione del budget per lato, normalizzazione quantità che non supera notional oltre tolleranza. **3.000/3.000 senza violazioni** in questo dominio, non una copertura di tutti i float.

Tolleranze: somma notional rel_tol 1e-12; controllo quantità/notional max(1e-9 quote, 1e-12 relativo). Non sono tolleranze proposte per Risk o ordine live e possono nascondere dust più piccolo. I near-grid snap sono testati separatamente proprio perché la proprietà stretta non vale universalmente.

Altre proprietà mirate: crescita sigma non avvicina i lati con config simmetrica; simmetria delle distanze dal mid entro 1e-10; crescita inventory ratio nel range .21..79 sposta entrambi i prezzi verso il basso; crescita depth non supera min(target,rho*depth). Output puntuali e 140 righe di sensitivity (4 spread × 5 sigma × 7 ratio) sono conservati, non trasformati in redditività.

| Scenario sintetico | Esito osservato | Classificazione |
| --- | --- | --- |
| Empty BBO | no-quote invalid_market_data | Comportamento atteso |
| Crossed/locked BBO | no-quote invalid_top_of_book | Comportamento atteso |
| Prezzi 9.9e-8/1.01e-7 | Quote ordinate su tick 1e-10 | Supportato in fixture, non strumento HL qualificato |
| Flash crash book 1/101 | invalid_quote_geometry | Nessuna quote per ladder che raggiunge prezzo non positivo |
| Sigma 1e300 | Quote finite con widening capped a 10 | Nessuna protezione assoluta oltre cap; Q08 |
| Depth zero con sizing | nessun lato, no-quote | Riduzione target, non redistribuzione |
| Depth None con sizing | depth_unavailable | Rifiuto atteso |
| Base massima e quote zero | BID spento, ASK possibile | Segno e side limit corretti |
| Min notional 100 vs budget 150 su 3 livelli | Livelli sotto minimo scartati, no quote | Budget non riaggregato arbitrariamente |
| Stato stale passato al core | Quote possibili | Confine deliberato; freshness del caller/Risk |
| BBO 1e308/1.1e308 | ValueError reference_price | Q01 overflow intermedio |
| Decay 1e-200 / budget 5e-324 | ValueError notional | Q01 underflow |
| k=1e-20 | ValueError distance_bps | Q01 collasso al mid |
| Bool come prezzo / stringa mancante | Bool accettato / TypeError | Q02 |
| Snap prezzo e quantità near grid | Piccolo movimento verso grid anche aggressivo | Q03 documentato |
| Trend 100→110→121 | Sigma di popolazione zero | Q08 modello, non bug di formula |
| Fee sopra spread | -0.04 quote/base nel round-trip sintetico | Q09, nessuna tariffa reale assunta |

Ci sono 23 scenari nominati nel JSON; gli esiti RAISE attesi sono prove di boundary, non test della suite produttiva falliti o un batch di 23 proprietà tutte “verdi”. Gli assert delle proprietà e del determinismo sono distinti dal semplice recording dei casi.

## Mutation testing limitato

Cinque sostituzioni singole su copie **in memoria** del sorgente QE, mai sul repository: segno prezzo BID, floor BID→ceiling, metà spread rimossa, decay reso uniforme, incremento livelli invertito. Ogni mutante viene rilevato da un oracle aritmetico mirato. **5/5 rilevati**. Non è il mutation score del progetto, non esegue l'intera suite sui mutanti, non copre Risk/OMS/Accounting. Hypothesis, mutmut e coverage non sono installati; nessuna dipendenza installata per l'audit.

## Adapter installato e performance

[hyperliquid_probe.py](evidence/hyperliquid_probe.py) opera soltanto su serializer unsigned, parser e book handler con metadata sintetici. [Output](evidence/hyperliquid_probe.json): amount .0016→.002, price 12.34567→12.346, postOnly+Gtc→Gtc; differenza parser fee/token; L2 sostitutivo. Nessun create_order/send/sign chiamato. Campioni del clock sono solo campioni, non una prova di collisione nonce in transazioni. Sorgenti installati CCXT copiati `.py.txt` con licenza MIT e SHA; non si assume il comportamento della release upstream più recente.

Benchmark locale del QE con entrambi i lati, config fissa e nuovi livelli per invocazione, nessun adattamento opzionale. Microsecondi, mediana/P95; 3 warmup, 31 campioni sotto L=100, 9 oltre, GC attivo. Peak tracemalloc separato. Timer perf_counter_ns. [Script](evidence/benchmark.py), [raw](evidence/benchmark.json).

| Livelli per lato | Mediana µs | P95 µs | Peak traced byte |
| ---: | ---: | ---: | ---: |
| 1 | 37.3 | 45.2 | 1160 |
| 3 | 48.0 | 95.8 | 1685 |
| 10 | 142.2 | 150.1 | 4152 |
| 100 | 1339.5 | 1390.4 | 61784 |
| 1000 | 13487.4 | 13875.8 | 677408 |

Misure su singolo host, non latenza del ciclo né throughput sostenuto. La fase iniziale del benchmark OMS si è brevemente sovrapposta a un probe CCXT; nessun host esclusivo certificato. Nessun speedup candidato misurato e nessuna raccomandazione di mille livelli. Le prestazioni economiche non si deducono da queste latenze.

## Riproduzione e integrità

Dal repository, con runtime qualificato e output esterno:

```powershell
python -B -s -m tools.run_suite FULL --jobs 8 --output C:\audit-output\suite
python -B -s docs/QUOTE_ENGINE_DEEP_AUDIT_V1/evidence/run_diagnostics.py --repo . --out C:\audit-output\diagnostics
python -B -s docs/QUOTE_ENGINE_DEEP_AUDIT_V1/evidence/hyperliquid_probe.py C:\audit-output\hl.json
python -B -s docs/QUOTE_ENGINE_DEEP_AUDIT_V1/evidence/benchmark.py . C:\audit-output\benchmark.json
```

Il driver condiviso include anche il contratto OMS per verificare il boundary; i due branch e report rimangono indipendenti. La suite nativa ripetuta va isolata dalla rete: il comando da solo non imposta la guardia. Per il test baseline con report disponibili come file locali, il codice/test deve restare sullo SHA registrato. Manifest byte del codice, SHA evidenze e snapshot CCXT consentono verifica; gli output della suite sono quelli originali, non riscritti per nascondere path o skip.

Nella preparazione dei harness sono stati corretti errori di scaffolding (tipo dell'argomento diff e due verifiche/stampe del probe OMS), senza modificare codice o test del repository. Le versioni pubblicate sono quelle rieseguite con successo.

Non eseguiti: rete/ordini testnet o mainnet, fee del conto, firma EIP-712, real queue calibration, live latency/markout, backtest economico integrale su dataset rappresentativo o coverage esaustiva. Il fork di audit non contiene tali risultati e non è production-ready per evidenza di questi test.
