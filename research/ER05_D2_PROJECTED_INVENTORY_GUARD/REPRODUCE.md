# ER05-D2 — Riproduzione offline

Usare il root trading_bot e il runtime pinned Python 3.14.7/SQLite 3.54.0. Non usare il launcher WindowsApps. Dati nativi e relativi source pins locali devono essere quelli qualificati da ER05-C; i riferimenti/hash vengono verificati dal runner C. Nessun download o acquisizione è previsto.

```powershell
$taskPython = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
Set-Location 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONHASHSEED = '0'

& $taskPython -B -s -m pytest -p no:cacheprovider -q research/ER05_D2_PROJECTED_INVENTORY_GUARD research/ER05_D1_ZERO_FEE_PROJECTED_RISK/test_projected_risk.py

& $taskPython -B -s -m pytest -p no:cacheprovider -q oms integration accounting risk paper_execution quote_engine research/ER05_B_MULTIBAND_QUALIFICATION research/ER05_C_ETH_STATEFUL_REPLAY research/ER05_D1_ZERO_FEE_PROJECTED_RISK/test_projected_risk.py research/ER05_D2_PROJECTED_INVENTORY_GUARD/test_integration.py

& $taskPython -B -s run_tests.py

& $taskPython -B -s -m research.ER05_D2_PROJECTED_INVENTORY_GUARD.qualify --maker-fee 0.001 --output "$env:TEMP/er05d2-fee001-seed0-new"
& $taskPython -B -s -m research.ER05_D2_PROJECTED_INVENTORY_GUARD.qualify --maker-fee 0 --output "$env:TEMP/er05d2-fee0-seed0-new"
```

Ogni output replay deve essere una directory nuova. Il comando riproduce prima la baseline originale con False e la confronta byte per byte dopo canonicalizzazione; poi esegue un altro runtime completo con True. Le proiezioni pubblicate sono calcolate sui PLACE realmente preparati, senza applicare una guardia fittizia alla vecchia traccia. TRACE.json è il programma protetto, TRACE.md l'esportazione C, COMPARISON.json le misure riusate C/D1 correttamente rinominate, PROJECTED_TRACE.json l'oracolo read-only e lo stato prima/dopo ogni ciclo.

Ripetere in processi distinti con PYTHONHASHSEED=12345 e nuovi percorsi. Confrontare l'intero TRACE.json, COMPARISON.json e PROJECTED_TRACE.json normalizzati LF: started_utc è escluso dalla canonical trace. Fee, configurazione, dati, mark, cadenza e latenze restano fissi. Qualify rifiuta baseline cambiata, stop del replay, proiezioni discordanti dalla diagnosi o batch prevenibile oltre cap. Non trasformare un exit nonzero dei test frozen in PASS.

Baseline archiviate: ER05_C_ETH_STATEFUL_REPLAY/results/TRACE.json e ER05_D1_ZERO_FEE_PROJECTED_RISK/results/TRACE_ZERO_FEE.json. Il CLI C preesistente continua a riprodurre la variante senza guardia. I manifest/hash storici non vanno rigenerati. Documentazione del formato/causalità nativa resta nel protocollo ER05-C.

I log della suite completa e quelli mirati richiedono execution locale ordinaria: il sandbox ristretto aveva già causato processi child incompleti nelle fasi precedenti. In questa fase i test sono stati eseguiti nel runtime locale, con output UTF-8 conservato e nessun test live opt-in abilitato. La pubblicazione non certifica i trial frozen il cui source pin non corrisponde al codice corrente.
