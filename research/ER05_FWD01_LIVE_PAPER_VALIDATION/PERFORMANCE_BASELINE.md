# Misure prima delle modifiche

La baseline è descritta in ENGINEERING_BASELINE.md. Le profilazioni sono distinte dalle misure senza cProfile.
Workload paired: PRIMARY, finestra di1.200s, ETH/USDT1.200 decisioni e APR/USDT1.201 decisioni, cadenza invariata, medesimo input e catalogo.
Due ripetizioni seriali, ordine baseline/candidato invertito nella seconda; processi nuovi e PYTHONHASHSEED=0 effettivo.
L'harness registra ignore_environment=0 e un hash testimone: usare -E ignorerebbe il seed.
Durante queste misure era attivo il test ingegneristico lungo su un altro processo. CPU e wall sono riportati entrambi;
le repliche misurano questo host condiviso e non costituiscono qualifica dei budget live. Nessuna significatività statistica è dichiarata.

Il catalogo originale mantiene SQLite, indici e dati invariati. Non è stato introdotto un cache globale dei frame né duplicato il catalogo.
Il benchmark di componenti misura 10.000 letture SQLite, JSON encode/decode, 100 blocchi SHA256, 5.000 eventi in coda e 10.000 slot.
Per ciascuno sono salvati tempi wall/CPU e witness. Sono componenti isolati, non stime additive del replay.

Riprodurre con historical_bench.py, paired_bench.py, microbench.py ed engineering_bench.py.
I risultati raw, inclusi i profili pstats, sono nel nuovo pacchetto di evidenza esterno.
