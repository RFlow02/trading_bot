# Evidenze di verifica

Runtime effettivo Python3.14.7, SQLite3.54.0, CCXT4.5.78, aiohttp3.14.3.
La baseline `b5f2047` è stata eseguita in un clone separato e immutabile:
FULL4512 test,4509ok,3skip,273moduli,356.369s, exit0, nessun file cambiato.
Gli skip sono preesistenti nelle suite recovery V3/V4, non introdotti qui.

Test mirati dopo correzioni adapter:82test,65.776s, PASS. Comprendono V2 HL,
selector/evidence/readiness V2 MEXC e CLI legacy. Evidenza esterna locale:
`hl_v2_migration_20261020/targeted_round2.log`. I successivi test di limite risorse,
ID, costi e payload sono inclusi nella FULL finale e nei suoi stream per identità.

La fixture nuova non è un mercato reale: 3 finestre90s,2regimi sintetici,
due strumenti, full snapshots/BBO/trades con clock separati, candele15m chiuse,
depth variabile per non inventare replenishment su book costante. Produce >=20
blocchi per lato/orizzonte. Cattura SQLite sigillata e builder autentico, non
JSON shadow costruito manualmente. Il replay è identico byte per byte sullo
stesso input. Il test end-to-end vieta HyperliquidObserver.evaluate e verifica
due sessioni U1, capitale complessivo<=2000 e replay selection/execution esatto.

I test negativi verificano gap, book crossed, clock futuri/regressivi, wire hash,
ID duplicati/conflittuali, no freshness da duplicati/deadline, finestre assenti,
piano alterato, sorgenti/provenance, quote token, path escape, fee sottostimate,
min-notional e costi estremi, checkpoint manipolati e classi ignote/tokenizzate.
Le batterie native preservate coprono autocorrelazione, vacuità, overlap, regimi,
censura, median CI, strict entry, known_at e causalità delle tre griglie.

## Red/green durante lo sviluppo

- Primo test offline: sandbox Windows negava le sottocartelle temporanee.
  Rieseguito con ambiente di test appropriato; non è stato aggirato un test.
- Payload checkpoint con tuple: il journal JSON nativo lo rifiutava. Correzione
  nell'adapter a copie JSON; nessuna modifica del DurableJournal.
- Fixture costante: seven gates PASS ma replenishment UNKNOWN, quindi non
  rankable/candidate. Fixture variabile per provare il percorso positivo; il
  comportamento sui dati costanti rimane il rifiuto nativo corretto.
- Receipt sintetica legata al profilo precedente: Registry rifiutava. La fixture
  ora emette una receipt del proprio profilo preciso; nessun gate indebolito.
- Prima acquisizione pubblica esplorativa:0frame,tre finestre UNAVAILABLE, causa
  `ctypes.ArgumentError` nell'handle RSS64bit Windows. Corretto argtypes WinAPI,
  test sul processo reale e diagnostica delle eccezioni TaskGroup. Dati falliti
  conservati come studio distinto, mai aggregati per ottenere una qualifica.

## FULL e dati pubblici

FULL feature:4527test,4524ok,3skip,274moduli,354.978s, exit0. Sorgenti invariati
durante il run. Confronto per identità:4512legacy mantenute con lo stesso stato,
15nuove,0rimosse,0cambi di esito. Report e manifest in `evidence/feature_frozen/`.

La seconda prova pubblica ha registrato il prefix raw, ma tutte e tre le finestre
sono UNAVAILABLE per `HL_RESEARCH_SOURCE_CLOCK_INVALID`: il primo pacchetto trades
contiene storia di circa100s precedente alla finestra. Non è una qualifica live.
Output DATA_INVALID, shortlist vuota,0sessioni Paper/ordini venue. Piano byte SHA
`7369a384fa8ca2897c1f4d5b11de4d1722b61570de8e9a8ac0e1b7648757ab51`.
Il dataset fallito e il primo tentativo RSS sono conservati negli ZIP di evidenza.

Le sonde strutturali esterne hanno inoltre riprodotto: coverage8/90 invece di3/90
quando il dato arriva già vecchio5s con freshness8s; e idoneità economica nominale
senza ricontrollo sul budget effettivamente assegnato. Questi difetti restano
esplicitamente aperti su questa feature e vengono corretti nel branch di review,
con red/green separato. FULL verde da sola non li identifica.

I report finali, l'identità di ogni test e il confronto baseline/candidato sono
conservati in `evidence/`. Nessun test legacy viene modificato o rimosso.
La FULL viene eseguita dopo staging, su tutto il checkout congelato; manifest
prima/dopo confrontati. Solo dopo il termine vengono aggiunte le evidenze docs.

Le raccolte pubbliche sono esplicitamente EXPLORATORY, piano/hash prima dei feed,
non qualifiche statistiche né prove economiche. Tre finestre15s nello stesso
regime non soddisfano il protocollo V2. Nessuna coppia deve essere promossa.
I risultati e i digest effettivi vengono pubblicati separatamente; le finestre
fallite rimangono tali. Non si dichiara eseguita una campagna di ore/giorni.

Le suite offline sono avviate con ambiente allowlist senza credenziali e audit
hook che blocca socket esterni; subprocess `-E` ignora PYTHONPATH e non eredita
l'hook. Questi percorsi sono già test offline, ma l'hook non è un firewall OS.
I soli feed di rete intenzionali sono le prove pubbliche dichiarate, separate.
