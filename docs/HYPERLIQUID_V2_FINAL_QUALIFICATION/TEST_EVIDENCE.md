# Verifica, riproducibilità e limiti

## Esecuzioni effettive

FULL baseline c017d1d:4536test,4533ok,3skip,275moduli,323.77s riportati dal runner
(324.36s harness), exit0, source_changed vuoto. Confronto con ogni identità e stato
della precedente FULL4536: identico. Rispetto alle4512 precedenti:0rimosse,
0cambi di stato,24identità già aggiunte nella migrazione.

Prima del feed:32test mirati,36.133s,PASS, includendo i24precedenti e8nuovi.
Il test sintetico positivo genera fill su due coppie, accounting RECONCILED,
capitale disgiunto e replay selezione/esecuzione EXACT_REPLAY. Non è un mercato
reale né una stima di probabilità di fill; V1 evaluate è reso non chiamabile.

FULL definitiva sui sorgenti3de75de: **4547test,4544PASS,3SKIP**, 276moduli,298.01s runner (298.46s harness), exit0. Tutte4536identità della review e4512precedenti preservate con lo stesso esito;11nuove,0rimosse,0cambi di stato,0identity problems. Nessun file tracciato cambiato durante la FULL. Le FULL4544 di9915031 e4545 di4e8d838 sono conservate come run intermedi.

Sorgenti e file tracciati hashati prima/dopo ogni FULL, nessuna modifica durante
il run. Harness, ambiente allowlist senza credenziali e socket audit hook sono
conservati. L'hook non è un firewall OS: subprocess Python -E ignora PYTHONPATH;
questi percorsi sono test offline, ma non si dichiara isolamento di rete assoluto.
Le sole raccolte intenzionali sono quelle pubbliche descritte e separate dalla FULL.

Gli skip sono i tre test recovery preesistenti riportati integralmente negli stream.
Nessun test legacy è stato cambiato, cancellato o saltato per ottenere PASS.

## Sonde e integrità

- Tutti66hash del manifest audit precedente e tre CRC ZIP verificati, nessun mismatch.
- Replay baseline pubblico ricostruito due volte, digest canonico identico all'archivio.
- Q01: stessa sonda su c017d1d e9915031, red COMPLETE/0frame, green fail-closed;
  log e sonda portabile conservati. La prima configurazione errata del mock non
  riproduceva il caso, non viene presentata come prova valida.
- R01–R07: source review e test di regressione/iniezione ripetuti; non si inventano
  nuove esecuzioni red storiche per R04–R06. Le riproduzioni storiche originali
  restano immutate nella documentazione precedente.
- Prime otto sonde nuove: deadline, post-window reale, universo metadata esplicito,
  formule/depth strict witness, source expiry e assenza di tail inventata,
  distribuzioni/correlazione ignota, missing recording, crash unsealed.
- I test nativi conservati provano gap/quarantena, duplicati senza fill extra,
  risorse, costi, receipt, shortlist congelata e morte di processo senza restart
  con saldo azzerato. Nessuna promessa di resume automatico o power-loss recovery.

## Evidenza pubblica effettiva

Tre45s, sei strumenti,2072frame,2112eventi; tutti COMPLETE, nessun errore builder.
Header/manifest/database, conteggi/byte, wire SHA, seal e checkpoint live/offline
verificati. CLOCK_RECONCILIATION verifica ogni frame, non solo campioni aggregati.
Ricezione e processing restano distinti; CPU/RSS non entrano nel digest decisione.
La ricostruzione nativa completa eseguita dopo la cattura è esattamente identica.

Stato CAMPAIGN_INVALID per tutti, ranking vuoto,0sessioni pubbliche/ordini venue.
I report mantengono0/UNKNOWN senza riempimenti. Le tre finestre nello stesso UTC_2
e45s non soddisfano il protocollo statistico. Il capture precedente UTC_1 resta
solo confronto esplorativo e non viene aggiunto alle finestre nuove.

REST aggregato:36rawHTTP200,12accettati dal parser originale e24rifiutati per
campo spread. Nessuna finestra/richiesta sostituita. Successiva proiezione offline
POSTHOC dichiarata separata; non cambia il risultato del test preregistrato.
Richieste dirette di archivio pagine403 conservate; consultazione fonti primaria
tramite web connector dichiarata nelle note. Non viene attestata autenticità issuer.

## Non eseguito / non dimostrato

Campagna lunga, due regimi reali completi,20blocchi/cella sufficienti reali,
ipotesi di indipendenza/missingness, Paper positivo pubblico, rendimento/edge,
giorni di uptime, fault WAN reali, saturazione OS/OOM e power loss fisico non
eseguiti o non dimostrati. La robustezza a interruzioni è evidenza offline delimitata.
Non esistono chiamate private, credenziali, firme, wallet o ordini reali.

Receipt rigenerata soltanto dopo FULL e controllo dei sorgenti identici al freeze;
scope codice/profilo offline per trial locale. Non certifica dataset o statistiche.
Raw, stream FULL, manifest e sonde sono in evidence; ARTIFACT_MANIFEST dichiara
normalizzazione CRLF→LF per testo e hash esatto per ZIP/binari.

## Smoke intermedio Q08 sui sorgenti4e8d838

Nuovo piano distinto,3finestre15s,sei strumenti: 675frame,686eventi, status acquisizione complete=True, errori builder=[]. Replay canonico esatto SHA `85d695613dffcef0ace5e407d927f4c4f8053a7bed5d6e3108d93e45e35db9f0`, piano byte SHA `95766b92562db97c1e1d7e1e03f5ce76a7c477e8dbc93014cd7df7002c04cebb`. Tutti i sei stati ['CAMPAIGN_INVALID'];ranking vuoto,0Paper pubblico/ordini. RELEASE_SMOKE.zip conserva tutti i raw e risultati. Lo studio45s precedente resta nel proprio ZIP e con il source pin9915031; non viene sostituito o ricalcolato con sorgenti estranei.

## Q09 — universo congelato e qualifica definitiva

Corretto il confine pubblico Paper: il runner non ricostruisce più un diverso cohort top-volume quando riceve observation_coins dal piano V2. Il campo resta nel header/replay; identità e ammissione correnti sono comunque ricontrollate. Default legacy invariato e nessun ranking V1 usato. Due prove red su c017d1d, green nella batteria61test/52.240s (35V2+26review Paper), inclusi E2E2coppie prima del nuovo micro-smoke.

Sorgenti definitivi `3de75deee723b44ad39a915c87d594c5c17b3fc9`. Micro-smoke distinto di10s su due strumenti, 101frame/99eventi, COMPLETE,0errori builder e replay identico SHA `4aed050f7498fd246c2d7c1fcb4bf6a2b424199a43816134e953a5d6d0861f78`; piano SHA `0849795afe6d5af055f1ae6ad77242e87cd3eb88a7c4e4aa6881ab92ea7dddbe`. FINAL_GATE_PROBE.zip è ricostruibile sul branch corrente. Gli studi9915031 e4e8d838 restano storici source-bound e non vengono promossi con questo nuovo codice. Nessuna campagna lunga o sessione Paper pubblica.
