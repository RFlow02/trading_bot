# ER05-E3B — Revisione indipendente dell'architettura di replay

Indagine in sola lettura sul perché il dataset E2A sia stato giudicato non utilizzabile per un replay qualificato, e su
quale sia l'architettura più semplice e corretta per valutare la strategia su dati storici reali.

**Esito.** Il dato E2A contiene identità dei trade, L2 contigua e tempi completi. Il blocco viene dall'aver applicato
al replay offline il contratto temporale del Paper live, che introduce anche un ritardo di feedback di circa 2 s e una
latenza non identificata. Raccomandazione: un driver offline a tempo di venue con agente causale, che riusa gli owner
esistenti. Un diagnostico sui 4 mercati è possibile senza nuova acquisizione; l'evidenza qualificata richiede nuovi
dati e più sessioni.

| File | Contenuto |
|---|---|
| [REPORT.md](REPORT.md) | Sezioni A–G: architettura, cause, alternative, raccomandazione, piano, falsificazione, decisione |
| [probe.py](probe.py) | Misure in sola lettura (frame nativi E2A, journal REST, cattura D1.4B-6, RTT, traccia D3) |
| [results/EVIDENCE.json](results/EVIDENCE.json) | Uscita della sonda; byte-identica con PYTHONHASHSEED 0 e 12345 |

Riproduzione dalla root di `trading_bot`, con il runtime pinned:

```powershell
$env:PYTHONUTF8 = '1'; $env:PYTHONDONTWRITEBYTECODE = '1'
& 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe' -B -s -m research.ER05_E3B_REPLAY_ARCHITECTURE_REVIEW.probe <nuovo_file.json>
```

Nessun codice produttivo, test, dataset o dossier storico è stato modificato. Nessuna rete, nessun ordine.
