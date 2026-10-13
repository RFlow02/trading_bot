# ER05-E2A — Verifica offline

Runtime pinned Python 3.14.7, CCXT 4.5.78, `-B -s`, pytest senza cache. Nessuna
acquisizione live, credenziale, esecuzione di strategia o ordine. Nessun test
esistente modificato, indebolito o saltato per ottenere un esito verde.

| Verifica | Esito | Evidenza |
|---|---|---|
| Primo gruppo di test nuovi | 37 PASS | results/tests_initial_seed0.log |
| Test finali, seed 0 | 42 PASS, 13.86 s | results/tests_release_seed0.log |
| Test finali, processo indipendente seed 12345 | 42 PASS, 14.15 s | results/tests_release_seed12345.log |
| Regressioni Market Data/recorder/capture | 433 PASS + 179 subtest PASS, 22.32 s | results/regressions_seed0.log |
| Suite generale | 3467 test, 2 FAIL e 6 ERROR, 0 skip, 383.556 s; **NON VERDE** | results/full_seed0.log |
| Confronto baseline E1 | Stessi otto negativi, traceback completi identici, zero nuove regressioni | results/SUITE_COMPARISON.json |
| Preservazione | Tutti i 26520 file preesistenti verificati; quattro repo preservati | results/PRESERVATION_VERIFICATION.json |

I 42 test qualificano: freeze iniziale e configurabilità; rifiuto input non validi
e superamento delle 30 sottoscrizioni; check offline senza factory; barriera REST
contro endpoint privati/futures, autenticazione e parametri fuori budget; parser
Spot nativo e sei richieste massime con metadati; API eligibility osservata senza
impedire la raccolta pubblica; tap sullo stesso client per le quattro coppie;
429 conservato senza retry; ciclo acquisizione con supervisor/recorder reali e
sole fixture pubbliche; raw byte/clock/sequence/hash; esatto seal; interruzione,
gap book, guasto condiviso e assenza di reconnect/reseed; cap, disk full e timeout;
output esclusivo; stale/clock regression senza osservazioni inventate; verifica
di file alterati, mancanti o aggiunti; clock fault sticky; timestamp exchange
mancante che rimane mancante; stop anche delle richieste già in attesa dopo un
errore REST; attesa del batch di scrittura in corso prima del seal sotto Ctrl+C.

Le fixture I/O sono dichiaratamente sintetiche; non dimostrano traffico live a
quattro coppie o completamento di due ore. Nei test del wrapper si riusa
OfflineManagedMexc, che sostituisce I/O pubblico e mantiene il book adapter,
supervisor, gate, recorder e cleanup qualificati. Separatamente il parser REST
CCXT e il tap sono esercitati con payload originali sintetici. Le regressioni
esistenti coprono integrità book, scope, buffer, decoder, invalidazioni, writer e
cleanup. Non si è eseguito un replay economico per dimostrare l'acquisizione.

| Invariante | Stato |
|---|---|
| Solo endpoint Spot pubblici e budget REST/subscription | PASS offline |
| Prezzi/quantità/clock osservati; raw invariati | PASS offline |
| Riuso del solo reducer e recorder esistenti | PASS, source review + integrazione offline |
| Gap/loss/interrupt senza riparazione dei dati | PASS offline |
| Stale diagnosticato senza inventare dati | PASS offline |
| Manifest/config/provenienza/hash e rifiuto overwrite | PASS offline |
| Moduli/contratti/test esistenti e modifiche utente preservati | PASS |
| Comando manuale, parser CLI e sintassi PowerShell | PASS offline |
| Disponibilità attuale delle quattro coppie | NOT_TESTED live; controllo all'avvio |
| Due ore/quattro coppie, throughput/memoria/disco live | NOT_TESTED |
| Completezza trade/L2 globale, FIFO venue, Clock/P/B causale | NOT_QUALIFIED / NOT_VALIDATED |

Gli otto negativi storici sono sei ERROR nella campagna book fidelity e due FAIL
(`test_source_pins_checked_before_exchange_factory`,
`test_config_rejects_changed_source_and_hidden_snapshot_retries`). Le tracce
riportano `environment differs from frozen pin`; i FAIL si aspettavano invece un
altro errore nella sequenza di validazione. Nomi e traceback completi coincidono
con E1. Non sono stati modificati i pin né i test. I comandi esatti, includendo gli
script live opt-in esclusi dalla regressione pytest, sono in REPRODUCE.md e nei
JSON adiacenti ai log. Le durate osservate comprendono l'overhead del runner.
