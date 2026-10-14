# STARK — ER05-E3B-3 Complete Causal Paper Integration

Pipeline deterministica offline, da byte nativi e L2 owned a Quote Engine,
OMS, Risk, Paper maker-only, feedback differito e Accounting. Un account per
mercato; universo derivato dai metadata verificati. Nessuna rete o ordine reale.

Leggere [CONTRACT.md](CONTRACT.md), [REPORT.md](REPORT.md) e
[REPRODUCE.md](REPRODUCE.md). Il clock corretto e le latenze sono scenari
condizionali: PASS software non qualifica esecuzioni fisiche, FIFO o redditività.
La sostituzione intenzionale della KAMA resta invariata.

| File | Funzione |
|---|---|
| `driver.py` | Composizione delle API owned, barriere feedback, binding, cap, traccia e oracle |
| `native.py` | NativeSource/OwnedL2, indice venue su disco e prefisso agente indipendente |
| `cli.py` | Gate sintetico obbligatorio, archivio verificato, finestre brevi poi estese |
| `PROTOCOL.json` | Ipotesi e parametri fissati prima degli esiti; nessuna stima o ottimizzazione |
| `fixtures.py` | Riciclo e stream sintetici con simboli fuori dal cohort |
| `test_driver.py`, `test_callback.py`, `test_native.py` | Causalità, capitale, owner regression e pipeline sigillata sintetica |
| `results/` | Esiti, comandi, confronto storico, preservazione e tracce canoniche compresse |

Gli indici SQLite e l'archivio di mercato restano fuori dal commit. I report e le
tracce in results sono prove dell'integrazione, non un ranking economico.
