# ER05-C — Primo replay tecnico stateful di Stark su dati reali MEXC (ETH/USDT)

**`STATEFUL_REPLAY_EXECUTED_CONDITIONAL`.** Su ~6 minuti di eventi pubblici reali (cattura nativa D1.4B-6), Stark ha
eseguito 348 decisioni con stato continuo:

- 212 PLACE e 205 CANCEL instradati con latenza;
- 93 fill nativi PaperExchange e saldi aggiornati da Accounting;
- 10 cicli BUY → SELL → BUY;
- Risk DEGRADE su eccesso di inventario;
- drain finale con manual kill.

Tutti gli invarianti di correttezza software passano e la traccia è deterministica. Una proprietà di modello non regge
in 6 casi: ordini arrivati in Paper già incrociati con il top (passività maker violata), marcati e non bloccanti. Nessun modulo produttivo modificato, nessun fill
artificiale. **Non è una validazione di redditività**: fill dominati dalla convenzione trade-through, una sola sessione
breve. FIFO, fill reali ed edge restano NOT_EVALUABLE.

- **Leggi il comportamento del bot:** [results/TRACE.md](results/TRACE.md) (cronologia ciclo per ciclo) e
  [results/TRACE.json](results/TRACE.json) (completa).
- [REPORT.md](REPORT.md): esito, composizione, episodi, numeri, osservazioni di meccanismo, prossimo passo.
- [PROTOCOL.md](PROTOCOL.md) + [PROTOCOL_ADDENDUM_1.md](PROTOCOL_ADDENDUM_1.md): congelati prima dell'esecuzione
  ([results/PROTOCOL_FREEZE.json](results/PROTOCOL_FREEZE.json)).
- [LIMITATIONS_MATRIX.md](LIMITATIONS_MATRIX.md): PASS/FAIL/NOT_EVALUABLE.
- [VALIDATION.md](VALIDATION.md): test, regressioni, suite completa, determinismo, preservazione.
- [DEVELOPMENT_NOTES.md](DEVELOPMENT_NOTES.md), [REPRODUCE.md](REPRODUCE.md).
- Codice: [replay.py](replay.py) (harness), [render.py](render.py), [summarize.py](summarize.py),
  [test_replay.py](test_replay.py).

Gli input originali restano in `stark_evidence/d1_4b6/` e non sono pubblicati qui. I run di lavoro e i log completi
sono in `stark_evidence/er05c/`.
