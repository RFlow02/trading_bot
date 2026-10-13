# ER05-B3 — Riproduzione offline

Nessun comando di acquisizione, trading o credenziali. Raw e native frames rimangono fuori dal commit. I percorsi locali nei risultati e negli script sono espliciti. Dipendenze: i quattro repo locali, il workspace di origine, runtime pinned e input ER04_INPUTS.json (solo manifest/tick, nessun outcome).

Usare una **nuova directory** sotto il workspace. Copiare dal dossier audit_data.py, coverage_audit.py, verify_data.py, check_determinism.py, run_validation.py e PROTOCOL.md. Copiare results/PROTOCOL_FREEZE.json nella stessa directory. Non eseguire gli script nella directory pubblicata: scrivono audit/log accanto al loro __file__. Non sovrascrivere risultati precedenti.

Con Python assoluto `C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe`, impostare PYTHONUTF8=1 e PYTHONDONTWRITEBYTECODE=1. Dal workspace, sostituire <nuova-directory> con il percorso creato:

```powershell
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/audit_data.py
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/coverage_audit.py
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/verify_data.py
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/check_determinism.py
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/run_validation.py focused 0 _local
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/run_validation.py focused 12345 _local
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/run_validation.py regressions 0 _local
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s <nuova-directory>/run_validation.py full 0 _local
```

run_validation usa cwd trading_bot e salva la lista esatta di argomenti nel JSON. Richiede accesso locale ai file temporanei/runtime come la baseline; un sandbox ristretto può bloccare i test e non rappresenta una run conclusa. Suite completa exit1 previsto finché restano gli8 problemi storici: confrontare nomi/traceback, non solo conteggi.

I timestamp di esecuzione/inventario cambiano; l'inventario può includere nuove catture aggiunte in seguito. La coverage degli stessi input/protocollo è byte-identica cross-seed; hash, session_id e manifest originali vengono controllati. Nessun test della riproduzione calcola un outcome multibanda sullo storico. Il protocollo economico rimane gated.
