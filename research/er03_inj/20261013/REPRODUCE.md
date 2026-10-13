# Riproduzione offline in una directory nuova

Runtime dedicato: `C:\Users\flavi\Documents\Python\Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe`, opzioni `-B -s -X utf8`. Tutti i percorsi input reali sono in source_integrity.json; niente rete o ricostruzione da statistiche. Le funzioni originali e i manifest devono restare presenti.

Creare una directory **sorella** nuova sotto `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs`, ad esempio con suffisso riproduzione/data, e copiarvi solo PROTOCOL.md e gli script *.py di questo studio. Non copiare risultati e non usare questa directory già completa come destinazione: le creazioni esclusive rifiutano sovrascritture. support.py risolve PROJECT dalla struttura outputs/<studio>/, poi importa le sorgenti congelate in sola lettura.

Eseguire con quel runtime, in ordine:

1. support.py — integrity/Q0/manifest e preservazione prima.
2. native_replay.py ER02E; native_replay.py ER03 — completi4 modelli INJ, ogni riga esatta.
3. native_replay.py statistics — confronto esatto statistiche/IC.
4. test_diagnostic.py; regressioni originali Audit04 `-m unittest -v test_snapshot_adapter test_native_class_identity`, da `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\economic_code_audit_04`. Conservare i log nella directory nuova.
5. seal.py freeze — definizioni diagnostiche, set finito2 modelli.
6. diagnostic.py ER02E; diagnostic.py ER03; diagnostic.py combine.
7. attribution.py ER02E; attribution.py ER03; test_replay_evidence.py.
8. Suite originale `C:\Users\flavi\Documents\Python\Progetti\trading_bot/run_tests.py` con le opzioni runtime sopra, da repository, output in production_suite.log della nuova directory. Il runner originale esclude i test live; non modificarlo. Sono necessari normali socket locali per asyncio; nessuna rete exchange. La suite restituisce1 per gli8 problemi storici: non chiamarla PASS. attribution.py suite confronta nomi e traceback, senza alterare o saltare test.
9. reports.py — esportazioni riviste, preservando copie initial dei primi risultati diagnostici.
10. Registrare Git locale prima/fine; seal.py final — verifica preservazione e manifest GENERATED.sha256.

Le riproduzioni cambiano soltanto percorsi di output e timestamp di attestazione. Nei JSON economici ci si attende parità esatta delle stime/IC/conteggi e razionali; runtime elapsed, percorsi dei dossier e data dei manifest non sono statistiche economiche. Nessun comando di capture, rete, commit o push. I14 test iniziali e i4 nuovi falsificatori sono stati eseguiti davvero; tutti gli stage sostanziali sopra sono completati nel pacchetto originale.
