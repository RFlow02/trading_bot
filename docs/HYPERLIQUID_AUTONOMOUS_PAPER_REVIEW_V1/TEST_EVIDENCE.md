# Prove riproducibili e limiti

Runtime effettivo: Python3.14.7, SQLite3.54.0, CCXT4.5.78, aiohttp3.14.3.
Nessun download di dipendenze, private key, account o endpoint privato necessario.
Eseguire dalla root repo con questo runtime e output nuovi.

```powershell
python -B -s -m tools.run_suite FULL --jobs 8 --output <nuova-directory>
python -B -s -m unittest orchestration.orchestration_tests.test_hyperliquid_review -v
python -B -s -m unittest replay.replay_tests.test_hyperliquid_campaign_replay -v
python -B -s docs/HYPERLIQUID_AUTONOMOUS_PAPER_REVIEW_V1/EVIDENCE/component_probes.py
python -B -s docs/HYPERLIQUID_AUTONOMOUS_PAPER_REVIEW_V1/EVIDENCE/determinism_probe.py <nuovo-output>
```

| Run | Risultato |
| --- | --- |
| master07b461f FULL | 4462 /4459 ok /3 skip; 264 moduli |
| feature prima FULL | 4486 /2 FAIL firme pubbliche /3 skip; conservata nel report feature |
| feature dopo ripristino firme | 4486 /4483 ok /3 skip; nessuna identità master persa/cambiata |
| dieci sonde originali su feature8e2fa99 | 10 FAIL attesi; RED_FEATURE_FINAL.log |
| tre ulteriori sonde su feature8e2fa99 | 3 FAIL attesi; RED_ADDITIONAL.log |
| blocco mirato dopo correzioni | 48 PASS e 12 subtest; seguito da28 PASS comprendenti nuovo mark e replay |
| review FULL finale | 4512 /4509 ok /3 skip; 273 moduli; zero fixture/identity problems |
| seed0 /12345 | stesso SHA report e intera traiettoria, 417 record,4 fill sintetici |
| componente H1 | ownership clientID preservata dopo mutazione della geometria |
| componente Accounting | 1000 fill parziali, identità esatta residuo0, riconciliazione nativa PASS |

Le 13 sonde RED sono indipendenti dai test legacy; il codice è conservato in
EVIDENCE. Per rieseguirle usare clone separato al commit8e2fa99 con quella root
su PYTHONPATH e il file di sonda come modulo. Fallire sul vecchio codice è atteso.
La sonda originaria sul bucket confrontava il formato50/50.00; il test finale
confronta Decimal numerici: il vecchio risultato0 resta errato, non si indebolisce
l'invariante. Il confronto H1/U2 ha inizialmente mostrato il blocco Risk e poi
deriva contabile: corretti target HL e costo storico, non ridotte le aspettative.

Matrice 26 test di review: tick collassati +250 prezzi/precisioni deterministici;
saldi fee/rebate; invalidazione/gap; receipt scope/profilo; warmup; budget mancanti;
origine; futuro/stale; BBO duplicato; trade equivalenti/overflow; reader read-only;
cleanup con fault; mark recente/mancante; H1/U2; duplicate trades con stessi fill;
shortlist congelata; morte processo con WAL; replay con comando manomesso ma
report finale invariato. Nessun test legacy rimosso o riscritto.

Il runner è quello ufficiale. Harness esterno con ambiente allowlist senza
credenziali e audit hook che blocca socket esterni; loopback ammesso per test
offline. I subprocessi con -E ignorano PYTHONPATH: il hook non è una firewall OS.
Non si pretende una prova OS di assenza rete; i percorsi nuovi testati offline non
chiamano trasporti pubblici e gli smoke sono separati/esplicitamente autorizzati.

Limiti: non svolti multi-day, crash dell'host fisico, full-disk reale, saturazione
del feed pubblico, backfill loss-free, account/nonce/signature/testnet o ordini.
Rami di errore e budget verificati non sono SLA. Nessuna nuova percentuale di
coverage di codice misurata; non confondere conteggio test con copertura totale.
Sono conservati anche fallimenti intermedi e limiti del harness nel workspace.
