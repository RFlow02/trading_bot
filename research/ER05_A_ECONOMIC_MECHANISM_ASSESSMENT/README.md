# STARK — ER05-A: conservazione dei meccanismi economici

Assessment statico del 13 ottobre 2026, con obiettivo corretto dall'utente: verificare la policy attuale mid-price/spread, conservando KAMA come benchmark storico. **Nessuna reintegrazione KAMA proposta. Nessuna modifica produttiva o acquisizione live.**

Il ciclo mono-simbolo conserva multibanda dinamica, distribuzione del capitale e riciclo aggregato BUY → inventario → SELL → quote currency. Il Pair Selector conserva la responsabilità di eleggibilità e ranking; la composizione con un portafoglio attivo, il budget comune e il ritiro dei mercati con stock residuo rimangono incompleti. L'associazione speculare per banda non esiste e non è un prerequisito del riciclo aggregato.

La lettura dei contratti non certifica edge, fill reali o readiness live. Repricing e race degli ordini, maker all'arrivo e limiti proiettati del batch richiedono qualificazione offline. Il prossimo passo proposto è **`QUALIFY_EXISTING_POLICY_MECHANISMS_OFFLINE`**, mantenendo la policy attuale.

## Documenti

- [REPORT.md](REPORT.md): confronto economico, mappa dei nove layer, invarianti, gap e piano incrementale.
- [TEST_PLAN.md](TEST_PLAN.md): 24 scenari deterministici/avversariali proposti; nessun nuovo test di strategia eseguito.
- [HISTORICAL_KAMA_BENCHMARK.md](HISTORICAL_KAMA_BENCHMARK.md): analisi Pine, dati OHLCV e warmup conservati come riferimento opzionale.
- [INTERFACE_MAP.json](INTERFACE_MAP.json): firme, campi e linee delle interfacce centrali, estratti via AST senza importare codice del bot.
- [SOURCE_REFERENCES.json](SOURCE_REFERENCES.json): HEAD iniziale, hash dei sorgenti locali, Pine, documentazione ufficiale e limiti del perimetro.
- [ASSESSMENT_VALIDATION.json](ASSESSMENT_VALIDATION.json): controlli documentali e di preservazione; non è un risultato di simulazione o suite.
- [DOCUMENTATION.sha256](DOCUMENTATION.sha256): integrità dei file di questa consegna, escluso il manifest stesso; hash dei blob Git UTF-8/LF, prima di eventuali conversioni di newline in checkout.

I sorgenti locali preesistenti modificati dall'utente non sono inclusi nel commit. I report storici e i contratti frozen restano invariati. Gli hash descrivono il working tree effettivamente letto, non necessariamente il blob di HEAD per i file già modificati.
