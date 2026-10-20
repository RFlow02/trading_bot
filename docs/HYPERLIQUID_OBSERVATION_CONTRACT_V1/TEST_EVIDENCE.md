# Evidenze dei test

Baseline ufficiale: 4571 test, 4568 PASS, 3 SKIP, 280 moduli, 327.73 s. Finale: 4610 test: 4607 PASS, 3 SKIP; 284 moduli; 298.04 s. Entrambe usano `python -B -s -m tools.run_suite FULL --jobs 8 --output DIR`. [Confronto identità](EVIDENCE/TEST_IDENTITY_COMPARISON.json): tutte le 4571 precedenti, 39 nuove, zero rimosse, gli stessi tre skip ereditati. Nessun file di test precedente modificato o indebolito. [Audit della struttura](EVIDENCE/STRUCTURAL_AUDIT.json).

Le nuove prove coprono predicato minimo con totalità ignota, insufficienti exact/unknown distinti, equality e precisione oltre float, expiry e gap, 300 oracle di prefissi non negativi, 300 oracle temporali con liquidità nascosta, semantica min delle persistenze per lato, quote L2 realmente osservate, same-source conflittuale, rollback, duplicati, source/receive e entry/future ai limiti, snapshot identici senza bridging, source/profile differenti, sette gate intatti, V2 senza fallback V1 e Paper/OMS/Accounting/Journal con replay esatto. Le esecuzioni diagnostiche iniziali e quelle finali sono conservate, incluse le limitazioni dell'ambiente Windows.

La sonda RED minima è eseguita contro 220c9a0: fallisce BOOK_READY sul prefisso sufficiente; l'import del nuovo adapter manca perché non esiste ancora. Il test causale confronta anche direttamente l'output del vecchio replay e del nuovo nel medesimo processo: missing→valore esatto. Gli errori RED di import non vengono presentati come bug numerici indipendenti. La fixture è esclusivamente sintetica; le eventuali receipt nel test hanno scope SYNTHETIC_FIXTURE_ONLY.

Replay condiviso senza callback venue: output baseline e corretto identico byte per byte, SHA256 `1bb9d40745dce94f3f8b79d605a20b6b894dfcfb056943e124e4cb18357d97ba`. I pacchetti OMS, Risk, Accounting, Recovery, Quote Engine, Paper e Integration sono identici come testo Git alla baseline. Il source manifest normalizza CRLF/LF come il sistema nativo; la FULL verifica separatamente che i byte del checkout non cambino durante l'esecuzione.

## Dati pubblici

[Archivio](EVIDENCE/PUBLIC_OBSERVATIONS.zip): protocollo congelato, piano, raw wire con hash, SQLite e journal, checkpoint, seal, metriche di risorse, readout, confronto e tracce per ogni outcome. Tre finestre di 60 s, due coin, zero fallimenti di acquisizione o rebuild. RSS osservata massima 65.433.600 byte, queue massima 12, CPU totale circa 2,70 s nelle tre finestre. Nessuna connessione privata o Paper pubblico. I frame fuori fine finestra sono contati separatamente, non spostano il piano.

Baseline sullo stesso nuovo raw: 75 validi, 124 missing, 9 censurati. Profilo corretto: 85 validi, 114 missing, 9 censurati. Sei gate di profondità passano con persistenza inferiore 1 e soglia originale 0,8; coverage 97,31–98,06%. Shortlist vuota, correttamente. Le finestre di 60 s non soddisfano il gate durata 120 s del pilot; stesso regime UTC, classificazioni e assunzioni non qualificate, inferenza e promozione vietate.

I raw storici sono verificati e riproiettati, non riscritti: 38 righe coin/finestra, 434 outcome, 126→131 validi, 45 censurati. Proiezione forense non equivale a rimuovere i source pin del builder nativo. Gli archivi originali e le loro versioni sorgente restano nella documentazione precedente.

## Limiti delle prove

FULL offline con environment allowlist senza credenziali di trading; guard audit per socket esterni, con il limite noto che subprocess Python con -E ignora PYTHONPATH. Non è un firewall OS. Nessun test privato, firma, ordine venue, wallet o trasferimento eseguito. Nessuna campagna multi-hour, qualifica empirica di indipendenza/missingness, fill probability, queue position, rendimento o edge economico. Tre skip preesistenti, nessuno nuovo. CPU/RSS sono misure di questo host, non SLA o riserve OS.

La FULL intermedia da 4.599 test qualifica i sorgenti del primo smoke slow; non viene presentata come FULL dei sorgenti fast. Dopo la scoperta del feed alternativo e del metadata fast è stata eseguita una nuova FULL ufficiale finale, indicata sopra. Il nuovo smoke FAST_5 mantiene i source pin finali; i vecchi smoke si riproducono con il relativo checkout storico. Le fixture fast usano prezzi/tempi sintetici deliberatamente osservabili: non dimostrano la cadenza dell'exchange. Il gate su dati insufficienti rimane fail-closed.

Per riprodurre: usare un checkout al commit dei sorgenti riportato nel manifest, Python 3.14.7 e le dipendenze già installate; estrarre il raw in una cartella esterna; eseguire evaluate con piano e digest originali. Gli script in [reproduce](EVIDENCE/reproduce/) mostrano anche il confronto forense separato. Le harness conservano i percorsi di questa consegna; adattare soltanto le directory esterne, senza alterare i dataset o i source pin. Non rieseguire gli script public_* per una riproduzione offline: effettuerebbero una nuova acquisizione esplorativa.
